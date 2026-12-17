//! Local owner access to a *closed copy*. Each successful command appends one
//! standard event inside the same IMMEDIATE transaction as its snapshot check.
use super::*;
use crate::{
    events::Event,
    replay::SavedReplay,
    rng::{fnv1a, mix},
};
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use serde_json::{Value, json};
use std::{path::Path, time::Duration};

impl Record {
    fn make(command: Command, d: &Decision) -> Result<Self> {
        let version = 1;
        let seal = format!(
            "{:016x}",
            fnv1a(&serde_json::to_vec(&(
                version,
                &command,
                d.cost,
                &d.transfer
            ))?)
        );
        Ok(Self {
            command,
            version,
            seal,
            cost_minutes: d.cost,
            transfer: d.transfer.clone(),
        })
    }
}

fn verify(w: &World, seq: i64, t: SimTime, r: &Record) -> Result<Decision> {
    let d = decide(w, t, seq, &r.command)?;
    ensure!(
        Record::make(r.command.clone(), &d)? == *r,
        "inconsistent_freelance_receipt"
    );
    Ok(d)
}

pub(crate) fn check(w: &World, seq: i64, t: SimTime, r: &Record) -> Result<()> {
    verify(w, seq, t, r).map(drop)
}

// World::apply also serves low-level projections without a SavedReplay.
// Never apply caller-supplied amounts or an invalid command to those either.
pub(crate) fn apply(w: &mut World, t: SimTime, r: &Record) {
    let c = &r.command;
    let Some(seq) = c.expected_revision.checked_add(1) else {
        return;
    };
    let Ok(d) = verify(w, seq, t, r) else { return };
    let b = &mut w.freelance;
    match d.update {
        Update::Card(x) => {
            b.orders.insert(x.id, x);
        }
        Update::Listing(x) => {
            b.packages.insert(x.id, x);
        }
    }
    b.last_at = Some(t);
    b.receipts
        .insert((c.world_id.clone(), c.actor, c.request_id.clone()), seq);
    if let Some(p) = d.transfer {
        for (id, delta) in [
            (p.buyer, -p.gross_minor),
            (p.worker, p.gross_minor - p.fee_minor),
            (p.service, p.fee_minor),
        ] {
            let person = w.residents.get_mut(&id).expect("verified parties");
            person.cash_minor += delta;
            person.life.peak_cash = person.life.peak_cash.max(person.cash_minor);
        }
    }
    if d.cost != 0 {
        w.paths.entry(c.actor).or_default().apply(
            t,
            &life::Change::Session {
                entry: life::Entry {
                    at: t,
                    activity: "freelance".into(),
                    subject: "finance".into(),
                    note: "Работа по заказу".into(),
                    change: 0.,
                    minutes: i64::from(d.cost),
                },
                skill: None,
                strain: 1.,
                social: 0.,
            },
        );
    }
}

// Rebind after copying/moving a file, including two copies with the same
// seed. This opaque local guard is not a login or a portable world UUID.
fn binding(path: &Path) -> Result<String> {
    let p = path.canonicalize()?;
    let m = p.metadata()?;
    let h = fnv1a(p.as_os_str().as_encoded_bytes());
    #[cfg(unix)]
    let h = {
        use std::os::unix::fs::MetadataExt;
        mix(h, mix(m.dev(), m.ino()))
    };
    let birth = m
        .created()?
        .duration_since(std::time::UNIX_EPOCH)?
        .as_nanos();
    Ok(format!(
        "local-{:016x}",
        mix(h, fnv1a(&birth.to_le_bytes()))
    ))
}

fn connect(path: &Path, write: bool) -> Result<Connection> {
    let c = Connection::open_with_flags(
        path,
        if write {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        },
    )?;
    c.busy_timeout(Duration::from_secs(5))?;
    Ok(c)
}

struct Snapshot {
    world: World,
    revision: i64,
    state: String,
}
fn snapshot(conn: &Connection) -> Result<Snapshot> {
    ensure!(
        !conn.query_row(
            "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
            [],
            |r| r.get::<_, bool>(0)
        )?,
        "unfinished_world"
    );
    let mut world = World::default();
    let mut replay = SavedReplay::read(conn)?;
    let mut stmt = conn.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = stmt.query([])?;
    let (mut revision, mut hash) = (0, 0);
    while let Some(row) = rows.next()? {
        let seq = row.get(0)?;
        let t = SimTime(row.get(1)?);
        let kind = row.get_ref(2)?.as_str()?;
        let subject: Option<i64> = row.get(3)?;
        let bytes = row.get_ref(4)?.as_str()?;
        let ev: Event = serde_json::from_str(bytes)?;
        if kind == "freelance_v1" || matches!(ev, Event::FreelanceV1 { .. }) {
            ensure!(
                kind == ev.kind() && subject.is_none(),
                "corrupt_freelance_header"
            );
        }
        replay.apply(&mut world, seq, t, &ev)?;
        revision = seq;
        hash = mix(hash, mix(t.0 as u64, fnv1a(bytes.as_bytes())));
    }
    replay.finish(&mut world)?;
    Ok(Snapshot {
        world,
        revision,
        state: format!("{hash:016x}"),
    })
}

/// A narrow page for the actor explicitly selected by the offline owner.
/// An offer is visible only to its author and the client. Content in
/// progress does not appear in the other party's projection.
pub fn view(path: &Path, actor: Id, before: Option<i64>) -> Result<Value> {
    let world_id = binding(path)?;
    let mut conn = connect(path, false)?;
    let tx = conn.transaction()?;
    let Snapshot {
        world: w,
        revision,
        state,
    } = snapshot(&tx)?;
    ensure!(binding(path)? == world_id, "world_changed");
    let t = w.now;
    let me = candidate(&w, actor, t, 0)?;
    let until = before.unwrap_or(i64::MAX);
    let mut cards = vec![];
    for (_, o) in w.freelance.orders.range(..until).rev() {
        let buyer = actor == o.buyer;
        let worker = Some(actor) == o.worker;
        if !buyer && !worker && (o.stage != Stage::Open || t >= o.due) {
            continue;
        }
        let mut card = o.clone();
        if !buyer {
            card.offers.retain(|&id, _| id == actor);
        }
        if !worker && t < o.ready_at {
            card.weekly_uah = None;
            card.verdict = None;
            card.outline = None;
        }
        let mut value = serde_json::to_value(card)?;
        let price = o.terms.price_minor;
        value["settlement"] = json!({
            "advance_option_minor":price/4,
            "full_minor":price,"full_fee_minor":price*345/12345,
            "approved_outline_minor":price/2,"outline_fee_minor":price/2*345/12345,
            "cost_minutes":{"outline":30,"submit":45,"correction":30}
        });
        if buyer && o.stage == Stage::Open {
            let mut bids: Vec<_> = o
                .offers
                .iter()
                .filter_map(|(&id, &p)| candidate(&w, id, t, p).ok())
                .collect();
            bids.sort_by_key(|c| {
                (
                    c.skill < o.terms.brief.min_skill,
                    !c.free_now,
                    std::cmp::Reverse(c.score),
                    c.price_minor,
                    c.worker,
                )
            });
            value["candidates"] = json!(bids);
        }
        cards.push(value);
        if cards.len() == 32 {
            break;
        }
    }
    let packages: Vec<_> = w
        .freelance
        .packages
        .range(..until)
        .rev()
        .filter_map(|(_, p)| {
            if !p.listed && actor != p.worker {
                return None;
            }
            let mut item = serde_json::to_value(p).ok()?;
            item["seller"] = json!(candidate(&w, p.worker, t, p.terms.price_minor).ok());
            Some(item)
        })
        .take(32)
        .collect();
    Ok(
        json!({"simulation":true,"world_id":world_id,"revision":revision,"now_minute":t,
        "state":state,"actor":actor,"cash_minor":w.residents[&actor].cash_minor,
        "currency":"UAH","skill":me.skill,"free_now":me.free_now,"reviews":me.reviews,
        "free_for_submission":free(&w,actor,t,45),
        "score":me.score,"orders":cards,"packages":packages}),
    )
}

#[derive(Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: &'static str,
    pub event_refs: [i64; 1],
    pub revision: i64,
    pub cost_minutes: u16,
    pub transfer: Option<Transfer>,
}

pub fn command(path: &Path, actor: Id, c: Command) -> Result<Outcome> {
    ensure!(
        actor == c.actor && binding(path)? == c.world_id,
        "wrong_session"
    );
    let mut conn = connect(path, true)?;
    let tx = conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
    let Snapshot {
        world: w,
        revision,
        state,
    } = snapshot(&tx)?;
    ensure!(binding(path)? == c.world_id, "world_changed");
    if let Some(seq) = w.freelance.previous(&c) {
        let raw: String = tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |r| {
            r.get(0)
        })?;
        ensure!(
            matches!(serde_json::from_str::<Event>(&raw)?,Event::FreelanceV1{record} if record.command==c),
            "request_reused"
        );
        return Ok(Outcome {
            accepted: true,
            reason: "already_recorded",
            event_refs: [seq],
            revision,
            cost_minutes: 0,
            transfer: None,
        });
    }
    ensure!(c.expected_state == state, "stale");
    let seq = revision
        .checked_add(1)
        .ok_or_else(|| anyhow::anyhow!("overflow"))?;
    let d = decide(&w, w.now, seq, &c)?;
    let ev = Event::FreelanceV1 {
        record: Box::new(Record::make(c, &d)?),
    };
    let bytes = serde_json::to_string(&ev)?;
    let n = tx.execute(
        "INSERT INTO events(t,kind,subject,payload) VALUES (?1,?2,?3,?4)",
        params![w.now.0, ev.kind(), ev.subject(), &bytes],
    )?;
    ensure!(n == 1 && tx.last_insert_rowid() == seq, "conflict");
    // RAISE(IGNORE), AFTER DELETE/UPDATE, and an extra row must not be
    // mistaken for a durable acknowledgement, even on a modified lab DB.
    let exact: bool = tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM events
        WHERE seq=?1 AND t=?2 AND kind=?3 AND subject IS NULL AND payload=?4
        AND seq=(SELECT seq FROM sqlite_sequence WHERE name='events'))",
        params![seq, w.now.0, ev.kind(), bytes],
        |r| r.get(0),
    )?;
    ensure!(exact, "write_mismatch");
    tx.commit()?;
    Ok(Outcome {
        accepted: true,
        reason: "recorded",
        event_refs: [seq],
        revision: seq,
        cost_minutes: d.cost,
        transfer: d.transfer,
    })
}
