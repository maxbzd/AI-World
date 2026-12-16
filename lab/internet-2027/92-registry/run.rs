//! Assigned actions on generated residents, not a model of natural demand.
//! The harness never opens the caller's original SQLite file for writing.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    registry::*,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use std::{fs, path::Path, time::Instant};

const WORLD: &str = "registry-92";
const PRICE: i64 = 12_345;

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn open(file: &Path) -> Result<Sim> {
    Sim::open_saved(file, pack()?, brain())
}
fn access(actor: Option<u32>) -> Access<'static> {
    Access::Enabled {
        world_id: WORLD,
        actor,
    }
}
fn request(s: &Sim, actor: u32, target: Option<&ObjectRef>, action: Action) -> Request {
    Request {
        request_id: format!("r:{}", s.world.journal_revision),
        world_id: WORLD.into(),
        actor,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target: target.cloned(),
        action,
    }
}
fn apply(s: &mut Sim, actor: u32, target: Option<&ObjectRef>, action: Action) -> Result<ObjectRef> {
    let r = request(s, actor, target, action);
    let seq = r.expected_revision + 1;
    let out = s.registry_command(access(Some(actor)), r)?;
    ensure!(
        out.reason == Reason::Applied
            && out.accepted
            && out.event_ids == vec![seq]
            && out.cost_minutes == 0
            && out.revision == seq
            && s.world.journal_revision == seq,
        "{out:?}"
    );
    out.result.context("missing target")
}
fn deny(
    s: &mut Sim,
    actor: u32,
    target: Option<&ObjectRef>,
    action: Action,
    reason: Reason,
) -> Result<()> {
    let before = (s.world.digest(), s.world.journal_revision);
    let r = request(s, actor, target, action);
    let out = s.registry_command(access(Some(actor)), r)?;
    ensure!(
        !out.accepted
            && out.reason == reason
            && out.event_ids.is_empty()
            && out.amount_minor == 0
            && before == (s.world.digest(), s.world.journal_revision),
        "{out:?}"
    );
    Ok(())
}
fn read<T>(s: &Sim, f: impl FnOnce(&Directory<'_>) -> T) -> Result<T> {
    s.read_registry(access(None), f)
}
fn lookup(s: &Sim, key: &ObjectRef) -> Result<Resolution> {
    read(s, |d| d.resolve(key))
}
fn latest(s: &Sim, key: &ObjectRef) -> Result<Card> {
    let Resolution::Open { card } = lookup(s, &key.latest())? else {
        anyhow::bail!("missing {key:?}")
    };
    Ok(card)
}
fn site(name: &str, app: Option<&ObjectRef>) -> Action {
    Action::CreateSite {
        name: name.into(),
        app: app.cloned(),
        business_id: None,
        visibility: Visibility::PublicWithOwner,
    }
}
fn publish() -> Action {
    Action::PublishWork {
        work_id: 1,
        business_id: None,
        visibility: Visibility::PublicWithOwner,
    }
}
fn buy() -> Action {
    Action::Buy {
        amount_minor: PRICE,
        visibility: Visibility::PublicWithOwner,
    }
}
fn journal(file: &Path) -> Result<(u64, usize)> {
    let db =
        rusqlite::Connection::open_with_flags(file, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut q =
        db.prepare("SELECT json_array(seq,t,kind,subject,payload) FROM events ORDER BY seq")?;
    let mut rows = q.query([])?;
    let mut hash = 0xcbf29ce484222325_u64;
    let mut count = 0;
    while let Some(row) = rows.next()? {
        for byte in row.get_ref(0)?.as_str()?.bytes() {
            hash = (hash ^ byte as u64).wrapping_mul(0x100000001b3);
        }
        count += 1;
    }
    Ok((hash, count))
}

pub fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let input = args
        .next()
        .context("baseline directory (a.db and repeat.db)")?;
    let base = Path::new(&input);
    let output = args.next().context("new working directory")?;
    let dir = Path::new(&output);
    fs::create_dir(dir)?;
    for label in ["a.db", "repeat.db"] {
        ensure!(
            !base.join(format!("{label}-wal")).exists(),
            "close the source first"
        );
        fs::copy(base.join(label), dir.join(label))?;
    }
    let a = dir.join("a.db");
    let repeated = dir.join("repeat.db");
    let b = dir.join("b.db");
    let original = journal(&a)?;
    ensure!(original == journal(&repeated)?);
    let mut control = open(&a)?;
    let mut repeated_sim = open(&repeated)?;
    let seed = control.world.seed;
    let before = control.world.digest();
    ensure!(before == repeated_sim.world.digest());
    let off = request(&control, 1, None, publish());
    ensure!(control.registry_command(Access::Disabled, off)?.reason == Reason::Disabled);
    ensure!(journal(&a)? == original && before == control.world.digest());
    control.fork(&b, None)?;
    let mut s = open(&b)?;
    let since = s.world.now;
    let firms = s.world.businesses.len();
    let mut authors = s
        .world
        .residents
        .values()
        .filter(|r| {
            r.works
                .first()
                .is_some_and(|x| x.title == "Мастерская" && x.kind == "app" && x.id == 1)
        })
        .map(|r| r.id);
    let owner = authors.next().context("first founder")?;
    let editor = authors.next().context("second founder")?;
    let buyer = s
        .world
        .residents
        .values()
        .filter(|r| {
            r.alive
                && r.age(since) >= 18
                && r.id != owner
                && r.id != editor
                && r.cash_minor >= PRICE
        })
        .max_by_key(|r| r.cash_minor)
        .context("buyer")?
        .id;
    let cash = |s: &Sim| {
        [
            s.world.residents[&owner].cash_minor,
            s.world.residents[&buyer].cash_minor,
        ]
    };
    let funds = cash(&s);
    let t = Instant::now();
    let app = apply(&mut s, owner, None, publish())?;
    let second = apply(&mut s, editor, None, publish())?;
    ensure!(app.id != second.id && read(&s, |d| d.by_name("мастерская"))?.len() == 2);
    deny(&mut s, owner, None, publish(), Reason::Conflict)?;
    deny(
        &mut s,
        editor,
        None,
        site("Чужой", Some(&app)),
        Reason::Unavailable,
    )?;
    let original_site = apply(&mut s, owner, None, site("Кружок", Some(&app)))?;
    let second_site = apply(&mut s, owner, None, site("Архив", Some(&app)))?;
    ensure!(read(&s, |d| d.by_owner(Owner::Resident(owner)))?.len() == 3);
    let domain = apply(
        &mut s,
        owner,
        Some(&original_site),
        Action::BindDomain {
            name: "Maker.sim".into(),
        },
    )?;
    deny(
        &mut s,
        owner,
        Some(&second_site),
        Action::BindDomain {
            name: "maker.SIM".into(),
        },
        Reason::Conflict,
    )?;
    let linked = latest(&s, &domain)?.target;
    ensure!(linked.id == original_site.id);
    let joint = apply(
        &mut s,
        owner,
        Some(&linked),
        Action::Editor {
            resident_id: Some(editor),
        },
    )?;
    deny(
        &mut s,
        editor,
        Some(&joint),
        Action::Close,
        Reason::Unavailable,
    )?;
    let renamed = apply(
        &mut s,
        editor,
        Some(&joint),
        Action::Rename {
            name: "Новая мастерская".into(),
        },
    )?;
    ensure!(
        latest(&s, &domain)?.name == "Новая мастерская"
            && lookup(&s, &joint)? == Resolution::Archived
    );
    let offer = apply(
        &mut s,
        owner,
        Some(&renamed),
        Action::Offer {
            buyer,
            amount_minor: PRICE,
        },
    )?;
    ensure!(
        read(&s, |d| d.offer(&offer))?.is_none()
            && s.read_registry(access(Some(buyer)), |d| d.offer(&offer))? == Some(PRICE)
    );
    let cancelled = apply(&mut s, owner, Some(&offer), Action::Withdraw)?;
    deny(&mut s, buyer, Some(&offer), buy(), Reason::Unavailable)?;
    let offer = apply(
        &mut s,
        owner,
        Some(&cancelled),
        Action::Offer {
            buyer,
            amount_minor: PRICE,
        },
    )?;
    ensure!(cash(&s) == funds);
    let payment = request(&s, buyer, Some(&offer), buy());
    let paid = s.registry_command(access(Some(buyer)), payment.clone())?;
    ensure!(paid.accepted && paid.amount_minor == PRICE && paid.reason == Reason::Applied);
    let sold = paid.result.as_ref().context("sale")?;
    let elapsed = t.elapsed().as_micros();
    let snapshot = s.world.digest();
    drop(s); // response lost at the durable boundary
    let mut s = open(&b)?;
    ensure!(
        s.world.digest() == snapshot && s.world.now == since && s.world.businesses.len() == firms
    );
    let again = s.registry_command(access(Some(buyer)), payment)?;
    ensure!(
        again.reason == Reason::Replayed
            && again.event_ids == paid.event_ids
            && s.world.digest() == snapshot
            && cash(&s) == [funds[0] + PRICE, funds[1] - PRICE]
    );
    let sold_card = latest(&s, &domain)?;
    ensure!(
        sold_card.target == *sold
            && sold_card.owner == Some(Owner::Resident(buyer))
            && matches!(sold_card.details, Details::Site { app_id: None, .. })
    );
    ensure!(latest(&s, &app)?.owner == Some(Owner::Resident(owner)));
    deny(
        &mut s,
        owner,
        Some(sold),
        Action::Close,
        Reason::Unavailable,
    )?;
    deny(
        &mut s,
        editor,
        Some(sold),
        Action::Rename {
            name: "Чужой".into(),
        },
        Reason::Unavailable,
    )?;
    let closed = apply(&mut s, buyer, Some(sold), Action::Close)?;
    ensure!(
        lookup(&s, &closed.latest())? == Resolution::Archived
            && read(&s, |d| d.domain("maker.sim"))? == Resolution::Archived
    );
    ensure!(latest(&s, &second_site)?.target == second_site);
    let added = s.world.journal_revision - original.1 as i64;
    let bytes = rusqlite::Connection::open(&b)?.query_row(
        "SELECT SUM(length(CAST(payload AS BLOB))) FROM events WHERE kind='registry'",
        [],
        |r| r.get::<_, i64>(0),
    )?;
    let end = since.plus_days(7);
    let t = Instant::now();
    control.run_until(end)?;
    let a_us = t.elapsed().as_micros();
    repeated_sim.run_until(end)?;
    let t = Instant::now();
    s.run_until(end)?;
    let b_us = t.elapsed().as_micros();
    let digest = s.world.digest();
    drop(s);
    let s = open(&b)?;
    ensure!(
        s.world.digest() == digest
            && s.world.now == end
            && control.world.digest() == repeated_sim.world.digest()
    );
    ensure!(read(&s, |d| d.domain("maker.sim"))? == Resolution::Archived);
    let same = journal(&a)?;
    ensure!(same == journal(&repeated)?);
    let hwm = fs::read_to_string("/proc/self/status").ok().and_then(|x| {
        x.lines()
            .find(|l| l.starts_with("VmHWM:"))
            .and_then(|l| l.split_whitespace().nth(1))
            .map(String::from)
    });
    println!(
        "{}",
        serde_json::json!({
            "seed":seed,"world_id":WORLD,"source_seq":original.1,"baseline_journal":format!("{:016x}",original.0),
            "control_after_7d":format!("{:016x}",same.0),"before":format!("{before:016x}"),"after_7d":format!("{digest:016x}"),
            "actors":[owner,editor,buyer],"apps":[app.id,second.id],"site":sold.id,"domain":domain.id,
            "before_cash":funds,"after_cash":[funds[0]+PRICE,funds[1]-PRICE],"time":since.0,
            "sale_seq":paid.event_ids[0],"archive_seq":original.1 as i64 + added,
            "added":added,"bytes":bytes,"firms":firms,"operation_us":elapsed,
            "a_week_us":a_us,"b_week_us":b_us,"hwm_kib":hwm
        })
    );
    Ok(())
}

#[cfg(test)]
#[path = "tests.rs"]
mod tests;
