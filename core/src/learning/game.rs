//! A BEGIN IMMEDIATE spans the complete, freshly replayed snapshot, judgment and both journal
//! records. A crash never leaves an applied attempt without its receipt. The receipt cannot be
//! submitted by the owner; its claims are checked against the preceding native action on read.
use super::*;
use crate::{
    events::Event,
    judge::Judge,
    life::Choice,
    mind::{Brain, CacheMode, DecisionContext},
    mock::MockMind,
    model::{Delta, Primitive, ResolvedAction},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Context, bail};
use rusqlite::{Connection, OpenFlags, OptionalExtension, params};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};
const KEY: &str = "learning173.instance";
fn existing(db: &Path) -> Result<Connection> {
    Ok(Connection::open_with_flags(
        db,
        OpenFlags::SQLITE_OPEN_READ_WRITE,
    )?)
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn id(c: &Connection, db: &Path) -> Result<String> {
    let uuid: String = c
        .query_row("SELECT value FROM meta WHERE key=?1", [KEY], |r| r.get(0))
        .context("experiment off or not initialized")?;
    ensure!(
        uuid.len() == 32 && uuid.bytes().all(|b| b.is_ascii_hexdigit()),
        "bad world stamp"
    );
    Ok(format!(
        "{uuid}:{:016x}",
        crate::rng::fnv1a(db.canonicalize()?.as_os_str().as_encoded_bytes())
    ))
}
fn tip(c: &Connection) -> Result<i64> {
    Ok(c.query_row("SELECT coalesce(max(seq),0) FROM events", [], |r| r.get(0))?)
}
/// Explicit owner action only. A normal run or a view of an old save never creates metadata.
pub fn enable(db: &Path, pack: &Path) -> Result<(String, i64)> {
    let mut c = existing(db)?;
    let tx = c.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let _ = Sim::open_saved(db, Pack::load(pack)?, brain())?;
    tx.execute(
        "INSERT OR IGNORE INTO meta(key,value) VALUES (?1,lower(hex(randomblob(16))))",
        [KEY],
    )?;
    let ret = (id(&tx, db)?, tip(&tx)?);
    tx.commit()?;
    Ok(ret)
}
fn leisure(activity: &str, subject: &str) -> Primitive {
    Choice {
        activity: activity.into(),
        subject: subject.into(),
        ..Default::default()
    }
    .primitive()
}
fn report_text(a: &Attempt) -> String {
    format!(
        "Сверка: {}.",
        if a.accepts {
            "совпало"
        } else {
            "расхождение"
        }
    )
}
fn next(a: &Attempt) -> String {
    format!(
        "Сверка: {}.",
        match a.method {
            Method::FirstAndLength => "первая строка и длина",
            Method::Vocabulary => "набор слов",
            Method::Order => "порядок и повторы",
        }
    )
}
fn primitives(op: &Op, peer: u32, plan: u32, a: Option<&Attempt>) -> Result<Vec<Primitive>> {
    Ok(match op {
        Op::Introduce { learner } => vec![Primitive::Message {
            to: *learner,
            text: "Познакомимся в редакционной мастерской?".into(),
        }],
        Op::Enroll { sourced, .. } => vec![
            leisure("course", if *sourced { "editing" } else { "writing" }),
            Primitive::Plan {
                goal: "Проверять копию перед печатью".into(),
                next: "Попробовать сверку на незнакомой копии".into(),
                days: 365,
                to: Some(peer),
            },
        ],
        Op::Counter { case, .. } => {
            let (l, r) = pair(*case)?;
            ensure!(
                Method::Vocabulary.accepts(l, r) && !Method::Order.accepts(l, r),
                "not a counterexample"
            );
            vec![Primitive::Message {
                to: peer,
                text: "В разборе нашлось расхождение. Сверьте порядок и повторы.".into(),
            }]
        }
        Op::Try { .. } => {
            let a = a.context("attempt missing")?;
            vec![
                leisure("practice", "editing"),
                Primitive::Review {
                    id: plan,
                    update: report_text(a),
                    next: Some(next(a)),
                    days: 365,
                },
            ]
        }
    })
}
type Ledger = BTreeMap<i64, Row>;
fn derive(rows: &Ledger, actor: u32, at: i64, op: &Op) -> Result<(u32, u32, Option<Attempt>)> {
    match op {
        Op::Introduce { learner } => Ok((*learner, 0, None)),
        Op::Enroll { peer, .. } => Ok((*peer, 0, None)),
        Op::Counter { lesson, .. } | Op::Try { lesson, .. } => {
            let l = rows.get(lesson).context("unknown or inaccessible lesson")?;
            let Op::Enroll { peer, sourced } = l.op else {
                bail!("not a lesson")
            };
            ensure!(l.out.at <= at, "future lesson");
            if matches!(op, Op::Counter { .. }) {
                ensure!(
                    sourced && peer == actor,
                    "not a participant with this source"
                );
                return Ok((l.out.actor, l.out.plan, None));
            }
            ensure!(actor == l.out.actor, "not this learner");
            let Op::Try { seen, case, .. } = op else {
                unreachable!()
            };
            let mut last = l.out.at;
            let mut method = if sourced {
                Method::Vocabulary
            } else {
                Method::FirstAndLength
            };
            for row in rows
                .range((
                    std::ops::Bound::Excluded(*lesson),
                    std::ops::Bound::Unbounded,
                ))
                .map(|(_, r)| r)
            {
                if let Op::Try { lesson: x, .. } = row.op
                    && x == *lesson
                    && row.out.actor == actor
                    && row.out.at <= at
                {
                    method = row
                        .out
                        .attempt
                        .as_ref()
                        .context("missing personal attempt")?
                        .method;
                    last = row.out.at;
                }
            }
            if let Some(s) = seen {
                let r = rows.get(s).context("unknown or inaccessible correction")?;
                ensure!(
                    matches!(r.op,Op::Counter{lesson:x,..} if x==*lesson)
                        && r.out.peer == actor
                        && r.out.actor == peer
                        && r.out.at <= at,
                    "wrong correction, addressee or date"
                );
                ensure!(
                    rows.values()
                        .any(|r| matches!(r.op,Op::Try{lesson:x,..} if x==*lesson)
                            && r.out.actor == actor
                            && r.out.seq < *s),
                    "test the initial method before its correction"
                );
            }
            Ok((
                peer,
                l.out.plan,
                Some(decide((at - last) / 1440, method, seen.is_some(), *case)?),
            ))
        }
    }
}
fn checked(
    rows: &mut Ledger,
    seq: i64,
    at: i64,
    who: u32,
    encoded: &str,
    act: (i64, i64, Event),
) -> Result<()> {
    let row: Row = serde_json::from_str(encoded)?;
    let o = &row.out;
    ensure!(
        o.seq == seq
            && o.action == seq - 1
            && o.actor == who
            && o.at == at
            && act.0 == o.action
            && act.1 == at,
        "receipt position"
    );
    let Event::ActionResolved {
        id,
        intent,
        actions,
    } = act.2
    else {
        bail!("no preceding action")
    };
    let (peer, plan, attempt) = derive(rows, who, at, &row.op)?;
    ensure!(
        id == who
            && intent == INTENT
            && o.peer == peer
            && o.attempt == attempt
            && who != peer
            && (o.plan == plan || matches!(row.op, Op::Enroll { .. }) && o.plan > 0),
        "receipt parties, plan or decision"
    );
    let expected = primitives(&row.op, peer, o.plan, attempt.as_ref())?;
    ensure!(
        expected.len() == actions.len()
            && expected
                .iter()
                .zip(&actions)
                .all(|(p, a)| *p == a.primitive && a.ok && a.minutes > 0)
            && actions.iter().map(|a| a.minutes).sum::<i64>() == o.minutes,
        "operation did not occur"
    );
    for a in &actions {
        if let Primitive::Leisure { choice } = &a.primitive {
            ensure!(a.effects.iter().any(|(id,d)|*id==who && matches!(d,Delta::Life{record} if matches!(record.as_ref(),crate::life::Change::Session{entry,skill:Some(_),..} if entry.activity==choice.activity && entry.subject==choice.subject && entry.at.0==at && entry.minutes==a.minutes))),"missing native learning session")
        }
        if matches!(
            a.primitive,
            Primitive::Plan { .. } | Primitive::Review { .. } | Primitive::Message { .. }
        ) {
            ensure!(
                a.effects
                    .iter()
                    .any(|(id, d)| *id == who && matches!(d,Delta::Message{to,..} if *to==peer)),
                "shared step without recipient"
            );
        }
    }
    rows.insert(seq, row);
    Ok(())
}
fn ledger(c: &Connection) -> Result<Ledger> {
    let mut rows = Ledger::new();
    let mut ids = BTreeSet::new();
    let mut st=c.prepare("SELECT r.seq,r.t,r.subject,r.payload,a.seq,a.t,a.payload FROM events r LEFT JOIN events a ON a.seq=r.seq-1 WHERE r.kind='effects' AND substr(json_extract(r.payload,'$.cause'),1,15)='learning173/v1:' ORDER BY r.seq")?;
    let mut q = st.query([])?;
    while let Some(r) = q.next()? {
        let event: Event = serde_json::from_str(&r.get::<_, String>(3)?)?;
        let Event::Effects { id, cause, effects } = event else {
            bail!("malformed receipt")
        };
        let seq = r.get(0)?;
        ensure!(
            id == r.get::<_, u32>(2)? && effects.is_empty(),
            "extra effects or header"
        );
        checked(
            &mut rows,
            seq,
            r.get(1)?,
            id,
            cause.strip_prefix(TAG).context("bad label")?,
            (
                r.get(4)?,
                r.get(5)?,
                serde_json::from_str(&r.get::<_, String>(6)?)?,
            ),
        )?;
        let item = &rows[&seq];
        ensure!(
            ids.insert((item.out.actor, item.request.clone())),
            "duplicate request"
        );
    }
    Ok(rows)
}
pub fn status(db: &Path) -> Result<(Option<String>, i64)> {
    let mut c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let tx = c.transaction()?;
    let exists: Option<u8> = tx
        .query_row("SELECT 1 FROM meta WHERE key=?1", [KEY], |r| r.get(0))
        .optional()?;
    Ok((exists.map(|_| id(&tx, db)).transpose()?, tip(&tx)?))
}
/// Owner-only. A peer sees their shared lesson/correction, never the learner's private evaluation.
pub fn view(db: &Path, world: &str, viewer: u32) -> Result<Vec<serde_json::Value>> {
    let mut c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let tx = c.transaction()?;
    ensure!(id(&tx, db)? == world, "wrong world");
    let now: i64 = tx.query_row(
        "SELECT CAST(value AS INTEGER) FROM meta WHERE key='now'",
        [],
        |r| r.get(0),
    )?;
    Ok(ledger(&tx)?.into_values().filter(|r|r.out.at<=now && (r.out.actor==viewer || r.out.peer==viewer)).map(|r|{
        if r.out.actor==viewer{serde_json::json!({"receipt":r.out,"operation":r.op})}
        else if matches!(r.op,Op::Counter{..}){serde_json::json!({"shared":r.out.seq,"from":r.out.actor,"at":r.out.at,"message":r.op})}
        else{serde_json::json!({"shared":r.out.seq,"from":r.out.actor,"at":r.out.at})}
    }).collect())
}
pub fn execute(
    db: &Path,
    pack: &Path,
    world: &str,
    revision: i64,
    actor: u32,
    request: &str,
    op: Op,
) -> Result<Receipt> {
    ensure!(
        !request.is_empty()
            && request.len() <= 64
            && request
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || c == b'-'),
        "request id"
    );
    let mut c = existing(db)?;
    let tx = c.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    ensure!(id(&tx, db)? == world, "wrong world");
    let rows = ledger(&tx)?;
    if let Some(r) = rows
        .values()
        .find(|r| r.out.actor == actor && r.request == request)
    {
        ensure!(r.op == op, "request conflict");
        return Ok(r.out.clone());
    }
    let rev = tip(&tx)?;
    ensure!(revision == rev, "stale revision");
    let mut sim = Sim::open_saved(db, Pack::load(pack)?, brain())?;
    let now = sim.world.now;
    let (peer, mut plan, attempt) = derive(&rows, actor, now.0, &op)?;
    ensure!(
        actor != peer
            && [actor, peer].iter().all(|i| sim
                .world
                .residents
                .get(i)
                .is_some_and(|r| r.alive && !r.real && r.age(now) >= 18)),
        "unavailable fictional participants"
    );
    if plan > 0 {
        let (learner, other) = if matches!(op, Op::Counter { .. }) {
            (peer, actor)
        } else {
            (actor, peer)
        };
        ensure!(
            sim.world
                .agendas
                .get(&learner)
                .is_some_and(|a| a.active.iter().any(|p| p.id == plan
                    && p.to == Some(other)
                    && p.goal == "Проверять копию перед печатью")),
            "promise no longer active"
        );
    }
    let prim = primitives(&op, peer, plan, attempt.as_ref())?;
    let b = brain();
    let judge = Judge {
        brain: &b,
        pack: &sim.pack,
        store: &sim.store,
    };
    let acts = judge.resolve(
        &sim.world,
        actor,
        INTENT,
        &prim,
        now,
        &DecisionContext::default(),
    )?;
    ensure!(
        acts.len() == prim.len()
            && acts
                .iter()
                .zip(&prim)
                .all(|(a, p)| a.ok && a.primitive == *p),
        "action declined: {}",
        acts.iter()
            .filter(|a| !a.ok)
            .map(|a| a.note.as_str())
            .collect::<Vec<_>>()
            .join("; ")
    );
    let minutes = acts.iter().map(|a| a.minutes).sum();
    let event = Event::ActionResolved {
        id: actor,
        intent: INTENT.into(),
        actions: acts,
    };
    sim.world.apply(now, &event);
    if matches!(op, Op::Enroll { .. }) {
        plan = sim.world.agendas[&actor]
            .active
            .iter()
            .find(|p| p.goal == "Проверять копию перед печатью" && p.to == Some(peer))
            .context("no active lesson promise")?
            .id
    }
    let insert = |ev: &Event| -> Result<i64> {
        tx.execute(
            "INSERT INTO events(t,kind,subject,payload) VALUES (?1,?2,?3,?4)",
            params![now.0, ev.kind(), ev.subject(), serde_json::to_string(ev)?],
        )?;
        Ok(tx.last_insert_rowid())
    };
    let act = insert(&event)?;
    let out = Receipt {
        seq: act.checked_add(1).context("seq exhausted")?,
        action: act,
        at: now.0,
        actor,
        peer,
        plan,
        minutes,
        attempt,
    };
    let row = Row {
        request: request.to_owned(),
        op,
        out: out.clone(),
    };
    let encoded = serde_json::to_string(&row)?;
    let mut verify = rows;
    checked(
        &mut verify,
        out.seq,
        now.0,
        actor,
        &encoded,
        (act, now.0, event),
    )?;
    let receipt = Event::Effects {
        id: actor,
        cause: format!("{TAG}{encoded}"),
        effects: vec![],
    };
    ensure!(insert(&receipt)? == out.seq, "revision moved");
    tx.commit()?;
    Ok(out)
}
