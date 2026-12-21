//! Local counterfactuals. Only open() in the parent module sees the user's database.
//! Sim::open enables WAL, so it may *only* be called on our private scratch files.
use super::{App, Event, SimTime, World, check_id, open};
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    rng::{fnv1a, mix},
    sim::Sim,
    store::Store,
};
use anyhow::{Context, Result, ensure};
use rusqlite::{Connection, OpenFlags, OptionalExtension, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::{Path, PathBuf},
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
};

#[path = "measures.rs"]
mod measures;
use measures::{Cohorts, Outcome, outcomes};

type Stop = AtomicBool;
fn checkpoint(stop: &Stop) -> Result<()> {
    ensure!(!stop.load(Ordering::Relaxed), "Эксперимент отменён");
    Ok(())
}

struct Cancel(Arc<Stop>);
impl Drop for Cancel {
    fn drop(&mut self) {
        self.0.store(true, Ordering::Relaxed);
    }
}

pub async fn experiment(app: Arc<App>, id: String, body: Value) -> Result<Value> {
    // Keep the permit inside the worker, even if the request has been dropped.
    static ONE: tokio::sync::Semaphore = tokio::sync::Semaphore::const_new(1);
    let permit = ONE
        .try_acquire()
        .context("Идёт другой опыт. Повторите через несколько секунд")?;
    let stop = Arc::new(Stop::new(false));
    let _cancel_on_disconnect = Cancel(stop.clone());
    tokio::task::spawn_blocking(move || {
        let _permit = permit;
        check_id(&id)?;
        let pack = app.world_dir(&id).join("pack");
        let pack = if pack.is_dir() { pack } else { app.pack_src() };
        let (c, now) = open(&app, &id)?;
        run(c, now, &pack, body, &stop)
    })
    .await?
}

struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Result<Self> {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let path = std::env::temp_dir().join(format!(
            "aiworld-fork-{}-{}-{}",
            std::process::id(),
            crate::app::now_unix(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        let mut builder = fs::DirBuilder::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        // No create_dir_all and no reuse: never clean an existing directory.
        builder
            .create(&path)
            .context("Не удалось создать временную папку")?;
        Ok(Self(path))
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        if let Err(e) = fs::remove_dir_all(&self.0) {
            eprintln!("Fork Lab: cleanup failed: {e}");
        }
    }
}

#[derive(Deserialize, Serialize, Clone, Copy)]
#[serde(rename_all = "snake_case")]
enum Action {
    Grant,
    Shock,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Recipe {
    source: Value,
    hero: u32,
    days: i64,
    action: Action,
    #[serde(default)]
    verify: Option<Value>,
}

// FNV-1a is the engine's reproducibility checksum, not a signature.
fn stamp(seq: i64, at: i64, raw: &str, previous: u64) -> u64 {
    mix(
        mix(previous, seq as u64),
        mix(at as u64, fnv1a(raw.as_bytes())),
    )
}

struct Source {
    world: World,
    last: i64,
    identity: Value,
}

// Stream only the authoritative log and clock. Do not copy paid answers,
// arbitrary SQL, triggers, or credentials; preserve seq and exact JSON bytes.
fn snapshot(
    c: &Connection,
    now: SimTime,
    dest: Option<&Connection>,
    stop: &Stop,
) -> Result<Source> {
    // Allowlist one validated non-personal setting. Do not clone arbitrary
    // metadata, credentials, provider answers, or stale session limits.
    use aiworld_core::identity::{KEY, Mode};
    let saved = c.query_row("SELECT value FROM meta WHERE key=?1", [KEY], |row| {
        row.get::<_, String>(0)
    }).optional()?;
    let identity_mode = Mode::resolve(saved).label();
    if let Some(db) = dest {
        db.execute("INSERT INTO meta(key,value) VALUES (?1,?2)", [KEY, identity_mode])?;
    }
    let mut world = World::default();
    let mut check = aiworld_core::replay::SavedReplay::read(c)?;
    let mut statement = c.prepare("SELECT seq,t,payload,kind FROM events ORDER BY seq")?;
    let mut rows = statement.query([])?;
    let mut insert = dest
        .map(|db| {
            db.prepare("INSERT INTO events(seq,t,kind,subject,payload) VALUES (?1,?2,?3,?4,?5)")
        })
        .transpose()?;
    let mut last = 0;
    let mut log = 0;
    let mut pack = None;
    let mut max_at = 0;
    while let Some(row) = rows.next()? {
        checkpoint(stop)?;
        let (seq, at, raw): (i64, i64, String) = (row.get(0)?, row.get(1)?, row.get(2)?);
        let event: Event = serde_json::from_str(&raw).context("Повреждён журнал")?;
        event.check_alias_row(row.get_ref(3)?.as_str()?)?;
        ensure!(
            seq == last + 1
                && (0..=SimTime::from_ymd(9999, 12, 31).0).contains(&at)
                && (at <= now.0 || matches!(event, Event::ActionResolved { .. })),
            "Разрыв журнала или неверная дата"
        );
        ensure!(
            matches!(event, Event::WorldCreated { .. }) == (last == 0),
            "Неверное начало мира"
        );
        if let Event::WorldCreated { pack_hash, .. } = &event {
            pack = Some(format!("{pack_hash:016x}"));
        }
        if let Event::Born { id, .. } = &event {
            ensure!(!world.residents.contains_key(id), "Повторный номер жителя");
        }
        if let Some(q) = insert.as_mut() {
            q.execute(params![seq, at, event.kind(), event.subject(), &raw])?;
        }
        // Sim::reflect resolves a sequence of actions in one scheduler turn;
        // later actions may be timestamped past meta.now, already applied.
        max_at = max_at.max(at);
        check.apply(&mut world, seq, SimTime(at), &event)?;
        log = stamp(seq, at, &raw, log);
        last = seq;
    }
    ensure!(
        last > 0 && !world.alive_ids().is_empty(),
        "Нет живых жителей"
    );
    check.finish(&mut world)?;
    ensure!(world.now == now, "Дата изменилась во время чтения");
    let model = format!(
        "MockMind/{:016x}",
        fnv1a(include_bytes!("../../core/src/mock.rs"))
    );
    let identity = json!({
        "protocol":2,
        "modes": {
            "identity": identity_mode,
            "inventions": aiworld_core::initiatives::workshop::enabled(),
            "evenings": aiworld_core::society::evenings_enabled(),
        },
        "version":crate::app::version(), "model":model, "pack":pack,
        "seed":world.seed.to_string(), "start":now.0, "last":last, "max_at":max_at,
        "log":format!("{log:016x}"), "state":format!("{:016x}", world.digest()),
    });
    Ok(Source {
        world,
        last,
        identity,
    })
}

fn local(path: &Path, pack: &Path) -> Result<Sim> {
    Sim::open_saved(
        path,
        Pack::load(pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}

fn run(c: Connection, now: SimTime, pack: &Path, body: Value, stop: &Stop) -> Result<Value> {
    ensure!(
        now.0 >= 0 && now.0 <= SimTime::from_ymd(9999, 1, 1).0,
        "Некорректное время"
    );
    if body == json!({}) {
        let s = snapshot(&c, now, None, stop)?;
        let heroes: Vec<_> = s
            .world
            .residents
            .values()
            .filter(|r| r.alive)
            .map(|r| json!({"id":r.id,"name":r.name,"cash":r.cash_minor}))
            .collect();
        return Ok(json!({"source":s.identity, "date":now.to_string(), "heroes":heroes}));
    }
    let mut req: Recipe = serde_json::from_value(body).context("Некорректный рецепт")?;
    ensure!((1..=90).contains(&req.days), "Срок: от 1 до 90 дней");
    let tmp = Scratch::new()?;
    let base = tmp.0.join("base.db");
    let original = {
        drop(Store::create(&base)?);
        let mut db = Connection::open(&base)?;
        let tx = db.transaction()?;
        let s = snapshot(&c, now, Some(&tx), stop)
            .context("Не удалось скопировать журнал. Проверьте место на диске")?;
        tx.execute(
            "INSERT INTO meta(key,value) VALUES ('now',?1)",
            [now.0.to_string()],
        )?;
        tx.commit()?;
        s
    };
    drop(c); // release the read transaction before the first simulation step
    ensure!(
        req.source == original.identity,
        "Другой мир, дата, журнал или версия модели. Сравнение неоднозначно: обновите источник"
    );
    ensure!(
        original
            .world
            .residents
            .get(&req.hero)
            .is_some_and(|r| r.alive),
        "Выберите живого жителя"
    );
    let cohorts = Cohorts::new(&original.world, req.hero);
    let last = original.last;
    let a = tmp.0.join("a.db");
    let aa = tmp.0.join("aa.db");
    let b = tmp.0.join("b.db");
    let origin = local(&base, pack)?;
    ensure!(
        origin.world.digest() == original.world.digest(),
        "Повреждена исходная копия"
    );
    let branch = |db: &Path, treatment: Option<Action>| {
        checkpoint(stop)?;
        origin.fork(db, None)?;
        simulate(db, pack, &original, &cohorts, treatment, req.days, stop)
    };
    let control = branch(&a, None)?;
    let placebo = branch(&aa, None)?;
    ensure!(
        control == placebo && same_log(&a, &aa, stop)?,
        "A/A не совпало. Опыт недействителен"
    );
    let aa_hash = placebo.hash.clone();
    drop(placebo);
    fs::remove_file(&aa)?;
    let variant = branch(&b, Some(req.action))?;
    let (event, later) = divergence(&a, &b, last, req.hero, now, req.action, stop)?;
    let verify = json!({"event":event, "seq":last+1, "at":now.0, "end":now.plus_days(req.days).0,
        "a":control.hash, "aa":aa_hash, "b":variant.hash});
    ensure!(
        req.verify.as_ref().is_none_or(|v| *v == verify),
        "Повтор не совпал с рецептом: проверьте протокол и версию"
    );
    req.verify = Some(verify);
    Ok(
        json!({"recipe":req,"from":now.to_string(),"to":now.plus_days(req.days).to_string(),
        "later":later,"summary":outcomes(&original.world,&cohorts,&control,&variant),
        "timeline":control.points.iter().zip(&variant.points).map(|(a,b)|[a,b]).collect::<Vec<_>>() }),
    )
}

fn operation(action: Action) -> GodOp {
    match action {
        Action::Grant => GodOp::AddCash { uah: 5_000.0 },
        Action::Shock => GodOp::Shock { percent: 25 },
    }
}

fn simulate(
    db: &Path,
    pack: &Path,
    original: &Source,
    group: &Cohorts,
    treatment: Option<Action>,
    days: i64,
    stop: &Stop,
) -> Result<Outcome> {
    let mut sim = local(db, pack)?;
    let start = original.world.now;
    ensure!(
        sim.world.now == start && sim.world.digest() == original.world.digest(),
        "Копии различаются до начала"
    );
    if let Some(action) = treatment {
        let cash = sim.world.residents[&group.hero].cash_minor;
        if matches!(action, Action::Grant) {
            ensure!(cash.checked_add(500_000).is_some(), "Сумма вне диапазона");
        }
        sim.god(vec![group.hero], vec![operation(action)], "Fork Lab")?;
    }
    let mut day = 0;
    let mut points = vec![];
    loop {
        checkpoint(stop)?;
        sim.run_until(start.plus_days(day))?;
        points.push(group.point(&sim.world, day));
        if day == days {
            break;
        }
        day = (day + 7).min(days);
    }
    let digest = sim.world.digest();
    drop(sim);
    checkpoint(stop)?;
    let reopened = local(db, pack)?;
    let w = &reopened.world;
    ensure!(
        w.digest() == digest && w.now == start.plus_days(days),
        "Копия изменилась после открытия"
    );
    Outcome::read(
        db,
        w,
        original,
        points,
        stop,
        group.hero,
        treatment.is_some(),
    )
}

fn reader(db: &Path) -> Result<Connection> {
    Ok(Connection::open_with_flags(
        db,
        OpenFlags::SQLITE_OPEN_READ_ONLY,
    )?)
}

fn same_log(a: &Path, b: &Path, stop: &Stop) -> Result<bool> {
    let (a, b) = (reader(a)?, reader(b)?);
    let sql = "SELECT seq,t,payload FROM events ORDER BY seq";
    let (mut qa, mut qb) = (a.prepare(sql)?, b.prepare(sql)?);
    let (mut ra, mut rb) = (qa.query([])?, qb.query([])?);
    loop {
        checkpoint(stop)?;
        match (ra.next()?, rb.next()?) {
            (None, None) => return Ok(true),
            (Some(x), Some(y))
                if x.get_ref(0)? == y.get_ref(0)?
                    && x.get_ref(1)? == y.get_ref(1)?
                    && x.get_ref(2)? == y.get_ref(2)? => {}
            _ => return Ok(false),
        }
    }
}

fn divergence(
    a: &Path,
    b: &Path,
    last: i64,
    hero: u32,
    now: SimTime,
    action: Action,
    stop: &Stop,
) -> Result<(Value, Value)> {
    let (a, b) = (reader(a)?, reader(b)?);
    let sql = "SELECT seq,t,kind,subject,payload FROM events WHERE seq>?1 ORDER BY seq";
    let (mut qa, mut qb) = (a.prepare(sql)?, b.prepare(sql)?);
    let (mut ra, mut rb) = (qa.query([last])?, qb.query([last])?);
    let first = rb.next()?.context("Нет вмешательства")?;
    let mut event: Value = serde_json::from_str(&first.get::<_, String>(4)?)?;
    let expected = Event::God {
        targets: vec![hero],
        ops: vec![operation(action)],
        note: "Fork Lab".into(),
    };
    ensure!(
        first.get::<_, i64>(0)? == last + 1
            && first.get::<_, i64>(1)? == now.0
            && event == serde_json::to_value(expected)?,
        "Не совпало вмешательство"
    );
    // JSON.stringify in the desktop returns 5000, not 5000.0. Canonicalise
    // this single field *after* checking it against the real journal event.
    if matches!(action, Action::Grant) {
        event["ops"][0]["uah"] = json!(5000);
    }
    // Align by the common prefix, skip exactly the one extra B event. Do not
    // claim that later unequal records refer to the same action or resident.
    let describe = |row: Option<&rusqlite::Row>| -> Result<Value> {
        let Some(r) = row else { return Ok(Value::Null) };
        let raw = r.get_ref(4)?.as_str()?;
        // Show what changed, not just an opaque hash. Never include these
        // details (which may mention residents) in the portable recipe.
        let parsed: Event = serde_json::from_str(raw)?;
        parsed.check_alias_row(r.get_ref(2)?.as_str()?)?;
        if matches!(parsed, Event::PrivateAlias { .. }) {
            // No checksum, actor or timestamp derived from private role actions in a UI response.
            return Ok(Value::Null);
        }
        let detail = match parsed {
            Event::Reflected { intents, .. } => intents.join(" · "),
            Event::ActionResolved {
                intent, actions, ..
            } => format!(
                "{} · выполнено {}/{}",
                intent,
                actions.iter().filter(|a| a.ok).count(),
                actions.len()
            ),
            Event::Payday { amount_minor, .. } | Event::CreatorIncome { amount_minor, .. } => {
                format!("{:.2} ₴", amount_minor as f64 / 100.)
            }
            Event::Effects { cause, .. } | Event::Died { cause, .. } => cause,
            _ => String::new(),
        };
        Ok(
            json!({"seq":r.get::<_,i64>(0)?, "date":SimTime(r.get(1)?).to_string(),
            "kind":r.get::<_,String>(2)?, "subject":r.get::<_,Option<u32>>(3)?,
            "detail":detail.chars().take(240).collect::<String>(), "checksum":format!("{:016x}",fnv1a(raw.as_bytes()))}),
        )
    };
    loop {
        checkpoint(stop)?;
        let (x, y) = (ra.next()?, rb.next()?);
        match (x, y) {
            (None, None) => return Ok((event, Value::Null)),
            (Some(l), Some(r))
                if l.get_ref(1)? == r.get_ref(1)? && l.get_ref(4)? == r.get_ref(4)? => {}
            _ => return Ok((event, json!([describe(x)?, describe(y)?]))),
        }
    }
}

#[cfg(test)]
#[path = "tests.rs"]
mod tests;
