//! Local concert box office. Private reservations stay in this world; only actual
//! effects and a content-bound checkpoint enter its existing append-only journal.
mod model;
use crate::{
    events::Event, replay::SavedReplay, rng::fnv1a, sim::Sim, time::SimTime, world::World,
};
use anyhow::{Context, Result, ensure};
use model::{Board, Receipt, Seat};
pub use model::{Op, Service};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::path::Path;
const KEY: &str = "internet_160_v1";
const PREFIX: &str = "Афиша №160 v1:";
#[derive(Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Input {
    View {
        actor: u32,
    },
    Act {
        actor: u32,
        world_id: String,
        expected_revision: i64,
        expected_now: i64,
        request_id: String,
        op: Op,
    },
}
pub fn writable(i: &Input) -> bool {
    matches!(i, Input::Act { .. })
}
fn load(c: &Connection) -> Result<Board> {
    let raw: Option<String> = c
        .query_row("SELECT value FROM meta WHERE key=?", [KEY], |r| r.get(0))
        .optional()?;
    let last:Option<String>=c.query_row("SELECT json_extract(payload,'$.note') FROM events WHERE kind='god' AND substr(json_extract(payload,'$.note'),1,length(?1))=?1 ORDER BY seq DESC LIMIT 1",[PREFIX],|r|r.get(0)).optional()?;
    match (raw, last) {
        (None, None) => Ok(Board::default()),
        (Some(s), Some(mark)) => {
            ensure!(
                mark == format!("{PREFIX}{:016x}", fnv1a(s.as_bytes())),
                "Состояние афиши не совпадает с журналом"
            );
            let state: Board = serde_json::from_str(&s)?;
            verify_cash(c, &state)?;
            Ok(state)
        }
        _ => anyhow::bail!("Утеряно состояние или подтверждение афиши"),
    }
}
// Before charging or showing a balance, reconcile each wallet with independently
// folded box-office terms. Ordinary purchases and unrelated paydays are excluded.
fn verify_cash(c: &Connection, state: &Board) -> Result<()> {
    use std::collections::BTreeMap;
    let mut expected = BTreeMap::<u32, i128>::new();
    for event in state.concerts.values() {
        let mut net = 0_i128;
        for (&owner, ticket) in &event.tickets {
            ensure!(
                (0..=event.price).contains(&ticket.refund),
                "Некорректный возврат билета"
            );
            let paid = i128::from(event.price) - i128::from(ticket.refund);
            net += paid;
            *expected.entry(owner).or_default() -= paid;
        }
        ensure!(
            net == i128::from(event.reserve)
                + i128::from(event.artist_income)
                + i128::from(event.host_income),
            "Нарушен резерв афиши"
        );
        *expected.entry(event.host).or_default() += i128::from(event.host_income);
        *expected.entry(event.artist).or_default() += i128::from(event.artist_income);
    }
    let mut actual = BTreeMap::<u32, i128>::new();
    let mut q=c.prepare("SELECT payload FROM events WHERE kind='effects' AND json_extract(payload,'$.cause') IN ('Операция афиши','Концерт отменён','Расчёт концерта') ORDER BY seq")?;
    let mut rows = q.query([])?;
    while let Some(r) = rows.next()? {
        let Event::Effects { effects, .. } = serde_json::from_str(r.get_ref(0)?.as_str()?)? else {
            anyhow::bail!("Неверная квитанция афиши")
        };
        for (owner, delta) in effects {
            if let crate::model::Delta::Cash { amount } = delta {
                *actual.entry(owner).or_default() += i128::from(amount);
            }
        }
    }
    expected.retain(|_, x| *x != 0);
    actual.retain(|_, x| *x != 0);
    ensure!(
        expected == actual,
        "Денежные проводки не совпадают с билетами и выплатами"
    );
    Ok(())
}
fn append(c: &Connection, t: i64, e: &Event) -> Result<i64> {
    c.execute(
        "INSERT INTO events(t,kind,subject,payload) VALUES(?1,?2,?3,?4)",
        params![t, e.kind(), e.subject(), serde_json::to_string(e)?],
    )?;
    Ok(c.last_insert_rowid())
}
fn save(c: &Connection, t: i64, b: &Board) -> Result<i64> {
    let raw = serde_json::to_string(b)?;
    let note = format!("{PREFIX}{:016x}", fnv1a(raw.as_bytes()));
    c.execute("INSERT INTO meta(key,value) VALUES(?1,?2) ON CONFLICT(key) DO UPDATE SET value=excluded.value",params![KEY,raw])?;
    append(
        c,
        t,
        &Event::God {
            targets: vec![],
            ops: vec![],
            note,
        },
    )
}
fn replay(c: &Connection) -> Result<World> {
    let mut r = SavedReplay::read(c)?;
    let mut w = World::default();
    let mut st = c.prepare("SELECT seq,t,payload FROM events ORDER BY seq")?;
    let mut rows = st.query([])?;
    while let Some(row) = rows.next()? {
        r.apply(
            &mut w,
            row.get(0)?,
            SimTime(row.get(1)?),
            &serde_json::from_str(row.get_ref(2)?.as_str()?)?,
        )?
    }
    r.finish(&mut w)?;
    Ok(w)
}
fn view(b: &Board, w: &World, actor: u32, scope: &str, rev: i64) -> Value {
    let people: Vec<_> = w
        .residents
        .values()
        .filter(|r| r.alive)
        .map(|r| json!({"id":r.id,"name":r.name,"city":r.city,"district":r.district}))
        .collect();
    let concerts:Vec<_>=b.concerts.iter().filter(|_|b.enabled).map(|(id,c)|{
        let own=c.tickets.get(&actor);let mut row=json!({"id":id,"title":c.title,"service":c.service,"host":c.host,"artist":c.artist,"work":c.work,"city":c.city,"district":c.district,"venue":c.venue,"start":c.start,"minutes":c.minutes,"capacity":c.capacity,"price_minor":c.price,"sold":c.sold(),"revision":c.version,"confirmed":c.confirmed,"phase":c.phase,"own":own,"invited_by":c.invites.get(&actor),"attended":c.tickets.values().filter(|t|t.seat==Seat::Attended).count()});
        if actor==c.host {row["reserve_minor"]=json!(c.reserve);row["income_minor"]=json!(c.host_income)}
        if actor==c.artist {row["income_minor"]=json!(c.artist_income)}
        row
    }).collect();
    json!({"enabled":b.enabled,"world_id":scope,"revision":rev,"now":w.now.0,"actor":actor,"cash_minor":w.residents.get(&actor).map(|r|r.cash_minor),"people":people,"concerts":concerts})
}
pub fn execute(path: &Path, input: Input) -> Result<Value> {
    let write = writable(&input);
    let mut c = Connection::open_with_flags(
        path,
        if write {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        },
    )?;
    c.busy_timeout(std::time::Duration::from_secs(3))?;
    let tx = c.transaction_with_behavior(if write {
        TransactionBehavior::Immediate
    } else {
        TransactionBehavior::Deferred
    })?;
    let mut b = load(&tx)?;
    let w = replay(&tx)?;
    let rev: i64 = tx.query_row("SELECT max(seq) FROM events", [], |r| r.get(0))?;
    let first: String = tx.query_row("SELECT payload FROM events WHERE seq=1", [], |r| r.get(0))?;
    let scope = format!(
        "events160:{:016x}:{:016x}",
        fnv1a(path.canonicalize()?.to_string_lossy().as_bytes()),
        fnv1a(first.as_bytes())
    );
    let output = match input {
        Input::View { actor } => view(&b, &w, actor, &scope, rev),
        Input::Act {
            actor,
            world_id,
            expected_revision,
            expected_now,
            request_id,
            op,
        } => {
            ensure!(scope == world_id, "Другой мир. Обновите афишу");
            ensure!(
                (1..=96).contains(&request_id.len())
                    && request_id
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"-_:.".contains(&b)),
                "Недопустимый номер команды"
            );
            ensure!(
                !tx.query_row(
                    "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
                    [],
                    |r| r.get::<_, bool>(0)
                )?,
                "Сначала подтвердите состав мира"
            );
            let key = format!("{scope}/{request_id}");
            let body = serde_json::to_string(&op)?;
            if let Some(old) = b.receipts.get(&key) {
                ensure!(
                    old.actor == actor && old.body == body,
                    "Повтор номера с другими условиями"
                );
                json!({"accepted":true,"repeated":true,"event_ref":old.seq,"revision":rev})
            } else {
                ensure!(
                    expected_now == w.now.0 && expected_revision == rev,
                    "Мир изменился. Обновите афишу"
                );
                ensure!(
                    b.receipts.len() < 65536,
                    "Достигнут предел команд эксперимента"
                );
                let effects = b.apply(&w, actor, &op)?;
                let mut delta_cash = std::collections::BTreeMap::new();
                for (id, fx) in &effects {
                    if let crate::model::Delta::Cash { amount } = fx {
                        *delta_cash.entry(*id).or_insert(0_i64) += *amount;
                    }
                }
                for (id, a) in delta_cash {
                    w.residents
                        .get(&id)
                        .context("Неизвестный кошелёк")?
                        .cash_minor
                        .checked_add(a)
                        .context("Переполнение кошелька")?;
                }
                let seq = append(
                    &tx,
                    w.now.0,
                    &Event::Effects {
                        id: actor,
                        cause: "Операция афиши".into(),
                        effects,
                    },
                )?;
                b.receipts.insert(key, Receipt { actor, body, seq });
                let head = save(&tx, w.now.0, &b)?;
                json!({"accepted":true,"repeated":false,"event_ref":seq,"revision":head})
            }
        }
    };
    tx.commit()?;
    Ok(output)
}
/// No module time loop when OFF. When enabled, start/end are ordered against the
/// native simulation queue; completion and payouts commit in its own transaction.
fn occupied(
    c: &Connection,
    from: i64,
    to: i64,
) -> Result<std::collections::BTreeMap<u32, Vec<(i64, i64)>>> {
    let mut st=c.prepare("SELECT subject,t,payload FROM events WHERE kind='action_resolved' AND t<?1 AND t+(SELECT coalesce(sum(json_extract(value,'$.minutes')),0) FROM json_each(events.payload,'$.actions') WHERE json_extract(value,'$.ok')=1)>?2")?;
    let mut rows = st.query(params![to, from])?;
    let mut result = std::collections::BTreeMap::<u32, Vec<(i64, i64)>>::new();
    while let Some(row) = rows.next()? {
        let id: u32 = row.get(0)?;
        let t: i64 = row.get(1)?;
        let Event::ActionResolved {
            id: owner, actions, ..
        } = serde_json::from_str(row.get_ref(2)?.as_str()?)?
        else {
            anyhow::bail!("Некорректная запись занятости")
        };
        ensure!(owner == id, "Некорректный владелец действия");
        let end = actions
            .iter()
            .filter(|a| a.ok)
            .try_fold(t, |v, a| v.checked_add(a.minutes.max(0)))
            .context("Некорректный интервал")?;
        result.entry(id).or_default().push((t, end));
    }
    Ok(result)
}
pub(crate) struct Runtime(Board);
impl Runtime {
    pub(crate) fn read(sim: &Sim) -> Result<Self> {
        Ok(Self(load(sim.store.concert_connection())?))
    }
    pub(crate) fn until(&mut self, sim: &mut Sim, end: SimTime) -> Result<()> {
        while let Some(at) = self.0.next().filter(|&n| n <= end.0) {
            ensure!(
                at >= sim.world.now.0,
                "Просроченная граница концерта; не начисляем задним числом"
            );
            sim.world.now = SimTime(at);
            let end = self
                .0
                .concerts
                .values()
                .filter(|c| c.phase == model::Phase::Sale && c.start == at)
                .map(|c| at + c.minutes)
                .max();
            let busy = if let Some(end) = end {
                occupied(sim.store.concert_connection(), at, end)?
            } else {
                Default::default()
            };
            for (t, e) in self.0.tick(&sim.world, at, &busy)? {
                if let Event::Effects { effects, .. } = &e {
                    for (id, fx) in effects {
                        if let crate::model::Delta::Cash { amount } = fx {
                            sim.world
                                .residents
                                .get(id)
                                .context("Неизвестный кошелёк")?
                                .cash_minor
                                .checked_add(*amount)
                                .context("Переполнение кошелька")?;
                        }
                    }
                }
                sim.emit(SimTime(t), e)?;
            }
            save(sim.store.concert_connection(), at, &self.0)?;
        }
        Ok(())
    }
    pub(crate) fn busy_until(&self, id: u32, at: SimTime) -> Option<SimTime> {
        self.0.busy_until(id, at.0).map(SimTime)
    }
}
