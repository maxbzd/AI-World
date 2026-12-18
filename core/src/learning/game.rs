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
    model::{Delta, Primitive},
    pack::Pack,
    replay::SavedReplay,
    store::Store,
    time::SimTime,
    world::World,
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
// Optimistic concurrency for offline restores: path, stamp, tip and clock can all be
// identical for two valid continuations. Bind the command to its exact journal prefix.
// This fingerprint is NOT a bearer credential; the API remains owner-local.
fn ticket(c: &Connection, db: &Path, revision: i64) -> Result<String> {
    use aws_lc_rs::digest::{Context as Hash, SHA256};
    use std::fmt::Write;
    ensure!((0..=tip(c)?).contains(&revision), "unknown revision");
    let mut h = Hash::new(&SHA256);
    h.update(b"learning173-prefix-v1");
    let mut q =
        c.prepare("SELECT seq,t,kind,subject,payload FROM events WHERE seq<=?1 ORDER BY seq")?;
    let mut rows = q.query([revision])?;
    while let Some(r) = rows.next()? {
        h.update(&r.get::<_, i64>(0)?.to_be_bytes());
        h.update(&r.get::<_, i64>(1)?.to_be_bytes());
        match r.get::<_, Option<i64>>(3)? {
            None => h.update(&[0]),
            Some(n) => {
                h.update(&[1]);
                h.update(&n.to_be_bytes())
            }
        }
        for i in [2, 4] {
            let bytes = r.get_ref(i)?.as_str()?.as_bytes();
            h.update(&(bytes.len() as u64).to_be_bytes());
            h.update(bytes);
        }
    }
    let mut result = format!("{}:{revision}:", id(c, db)?);
    for b in h.finish().as_ref() {
        write!(result, "{b:02x}")?;
    }
    Ok(result)
}
// Earlier views of *this* line remain useful after a live update. A ticket carrying a
// divergent practice at the same revision must never silently display the replacement history.
fn valid_ancestor(c: &Connection, db: &Path, token: &str) -> Result<bool> {
    let Some((prefix, hash)) = token.rsplit_once(':') else {
        return Ok(false);
    };
    let Some((scope, rev)) = prefix.rsplit_once(':') else {
        return Ok(false);
    };
    let Ok(rev) = rev.parse::<i64>() else {
        return Ok(false);
    };
    if hash.len() != 64
        || !hash.bytes().all(|b| b.is_ascii_hexdigit())
        || !(0..=tip(c)?).contains(&rev)
        || scope != id(c, db)?
    {
        return Ok(false);
    }
    Ok(ticket(c, db, rev)? == token)
}
fn tip(c: &Connection) -> Result<i64> {
    Ok(c.query_row("SELECT coalesce(max(seq),0) FROM events", [], |r| r.get(0))?)
}
/// Explicit owner action only. A normal run or a view of an old save never creates metadata.
pub fn enable(db: &Path, pack: &Path) -> Result<(String, i64, i64)> {
    let mut c = existing(db)?;
    let tx = c.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let _ = verified(&tx, db, &Pack::load(pack)?)?;
    tx.execute(
        "INSERT OR IGNORE INTO meta(key,value) VALUES (?1,lower(hex(randomblob(16))))",
        [KEY],
    )?;
    if !enabled(&tx)? {
        tx.execute(
            "UPDATE meta SET value=lower(hex(randomblob(16))) WHERE key=?1",
            [KEY],
        )?;
        tx.execute(
            "INSERT OR REPLACE INTO meta(key,value) VALUES('learning173.enabled','1')",
            [],
        )?;
    }
    let rev = tip(&tx)?;
    let ret = (ticket(&tx, db, rev)?, rev, clock(&tx)?);
    tx.commit()?;
    Ok(ret)
}
fn leisure(activity: &str, subject: &str, text: String) -> Primitive {
    Choice {
        activity: activity.into(),
        subject: subject.into(),
        text,
        ..Default::default()
    }
    .primitive()
}
fn report_text(a: &Attempt) -> String {
    format!(
        "Копия: {}.",
        if a.accepts {
            "принять"
        } else {
            "править"
        }
    )
}
fn next(a: &Attempt) -> String {
    format!(
        "Следом {}: А — начало и длина, Б — словарь, В — порядок.",
        match a.method {
            Method::FirstAndLength => "А",
            Method::Vocabulary => "Б",
            Method::Order => "В",
        }
    )
}
fn primitives(op: &Op, peer: u32, plan: u32, a: Option<&Attempt>) -> Result<Vec<Primitive>> {
    Ok(match op {
        Op::Introduce { learner, sourced } => vec![Primitive::Message {
            to: *learner,
            text: if *sourced {
                "Курс редактуры: сравните наборы слов оригинала и копии."
            } else {
                "Мастерская открыта: приносите новые черновики на разбор."
            }
            .into(),
        }],
        Op::Enroll {
            sourced, origin, ..
        } => vec![
            leisure(
                "course",
                if *sourced { "editing" } else { "writing" },
                format!("Из личного письма №{origin}"),
            ),
            Primitive::Plan {
                goal: "Проверять копию перед печатью".into(),
                next: if *sourced {
                    "Сверить набор слов на новом тексте"
                } else {
                    "Сверить длину строк на новом тексте"
                }
                .into(),
                days: 365,
                to: Some(peer),
            },
        ],
        Op::CheckIn { .. } => vec![Primitive::Message {
            to: peer,
            text: "В редакционной мастерской на сегодня закончили. Пришлите итоги после практики; обсудим на очередном занятии."
                .into(),
        }],
        Op::Counter { case, .. } => {
            let (l, r) = pair(*case)?;
            ensure!(
                Method::Vocabulary.accepts(&l, &r) && !Method::Order.accepts(&l, &r),
                "not a counterexample"
            );
            vec![Primitive::Message {
                to: peer,
                text: format!(
                    "Разбор №{case}: «{l}» → «{r}». Слова прежние, порядок или повторы иные."
                ),
            }]
        }
        Op::Apply { lesson, case, .. } => {
            let (left, right) = pair(*case)?;
            let a = a.context("attempt missing")?;
            vec![leisure("practice","editing",format!("Урок #{lesson}: «{left}» → «{right}». {} {}",report_text(a),next(a)))]
        }
        Op::Report {attempt} => {
            let a = a.context("previous practice missing")?;
            vec![Primitive::Review{id:plan,update:format!("Практика #{attempt}. {}",report_text(a)),next:Some(next(a)),days:365}]
        }
        Op::Try { lesson, case, seen } => {
            let (left, right) = pair(*case)?;
            let a = a.context("attempt missing")?;
            vec![
                leisure(
                    "practice",
                    "editing",
                    format!(
                        "Урок #{lesson}, пример #{case}, поправка {:?}: «{left}» → «{right}»",
                        seen
                    ),
                ),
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
        Op::Introduce { learner, .. } => Ok((*learner, 0, None)),
        Op::Enroll {
            origin,
            peer,
            sourced,
        } => {
            let r = rows.get(origin).context("unknown or inaccessible source")?;
            ensure!(
                r.out.at <= at
                    && r.out.actor == *peer
                    && r.out.peer == actor
                    && matches!(r.op,Op::Introduce{learner,sourced:s} if learner==actor && s==*sourced),
                "wrong source edition, recipient or date"
            );
            Ok((*peer, 0, None))
        }
        Op::Report { attempt } => {
            let r = rows.get(attempt).context("unknown private practice")?;
            ensure!(
                matches!(r.op, Op::Apply { .. })
                    && r.out.actor == actor
                    && at
                        >= r.out
                            .at
                            .checked_add(r.out.minutes)
                            .context("clock overflow")?,
                "practice unavailable or not finished"
            );
            ensure!(
                !rows
                    .values()
                    .any(|r| matches!(r.op,Op::Report{attempt:x} if x==*attempt)),
                "already reported"
            );
            Ok((
                r.out.peer,
                r.out.plan,
                Some(r.out.attempt.clone().context("no exercise")?),
            ))
        }
        Op::Counter { lesson, .. }
        | Op::CheckIn { lesson }
        | Op::Try { lesson, .. }
        | Op::Apply { lesson, .. } => {
            let l = rows.get(lesson).context("unknown or inaccessible lesson")?;
            let Op::Enroll { peer, sourced, .. } = l.op else {
                bail!("not a lesson")
            };
            ensure!(l.out.at <= at, "future lesson");
            if matches!(op, Op::Counter { .. } | Op::CheckIn { .. }) {
                ensure!(
                    sourced == matches!(op, Op::Counter { .. }) && peer == actor,
                    "not a participant with this source"
                );
                return Ok((l.out.actor, l.out.plan, None));
            }
            ensure!(actor == l.out.actor, "not this learner");
            let (seen, case) = match op {
                Op::Try { seen, case, .. } | Op::Apply { seen, case, .. } => (seen, case),
                _ => unreachable!(),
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
                if let Op::Try { lesson: x, .. } | Op::Apply { lesson: x, .. } = row.op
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
                    rows.values().any(
                        |r| matches!(r.op,Op::Try{lesson:x,..}|Op::Apply{lesson:x,..} if x==*lesson)
                            && r.out.actor == actor
                            && r.out.seq < *s
                    ),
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
            && o.attempt.as_ref()
                == if matches!(row.op, Op::Report { .. }) {
                    None
                } else {
                    attempt.as_ref()
                }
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
// Refuse orphan actions, edited receipt headers, extra charges, altered native plan IDs or a
// different method represented as a successful exercise. Re-judge only practically invoked
// actions at their original journal prefix and R6 clock; all other rows use ordinary SavedReplay.
fn verified(c: &Connection, db: &Path, pack: &Pack) -> Result<(Ledger, World)> {
    let store = Store::read_only(db)?;
    let brain = brain();
    let mut rows = Ledger::new();
    let mut ids = BTreeSet::new();
    let mut world = World::default();
    let mut replay = SavedReplay::read(c)?;
    let mut pending: Option<(i64, SimTime, Event)> = None;
    let mut st = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut q = st.query([])?;
    while let Some(r) = q.next()? {
        let seq: i64 = r.get(0)?;
        let at = SimTime(r.get(1)?);
        let ev: Event = serde_json::from_str(&r.get::<_, String>(4)?)?;
        ensure!(
            ev.kind() == r.get::<_, String>(2)? && ev.subject() == r.get::<_, Option<u32>>(3)?,
            "journal header mismatch"
        );
        if let Event::WorldCreated { pack_hash, .. } = &ev {
            ensure!(*pack_hash == pack.hash, "wrong pack")
        }
        if let Some((native_seq, native_time, native)) = pending.take() {
            let Event::Effects { id, cause, effects } = &ev else {
                bail!("missing practicum receipt")
            };
            ensure!(effects.is_empty(), "unexpected receipt effects");
            let encoded = cause
                .strip_prefix(TAG)
                .context("missing practicum receipt")?;
            checked(
                &mut rows,
                seq,
                at.0,
                *id,
                encoded,
                (native_seq, native_time.0, native.clone()),
            )?;
            let row = &rows[&seq];
            let o = &row.out;
            ensure!(
                ids.insert((*id, row.request.clone()))
                    && !row.request.is_empty()
                    && row.request.len() <= 64
                    && row
                        .request
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || c == b'-'),
                "invalid or duplicate request"
            );
            ensure!(
                [*id, o.peer].iter().all(|n| world
                    .residents
                    .get(n)
                    .is_some_and(|r| r.alive && !r.real && r.age(at) >= 18)),
                "participant unavailable"
            );
            if let Op::Apply { .. }
            | Op::Report { .. }
            | Op::Try { .. }
            | Op::Counter { .. }
            | Op::CheckIn { .. } = row.op
            {
                let (learner, other) = if matches!(row.op, Op::Counter { .. } | Op::CheckIn { .. })
                {
                    (o.peer, *id)
                } else {
                    (*id, o.peer)
                };
                ensure!(
                    active(&world, learner, other, o.plan),
                    "wrong historical plan"
                );
            }
            world.now = at;
            world.price_level = pack.inflation_at(at);
            let judge = Judge {
                pack,
                brain: &brain,
                store: &store,
            };
            let historical = if let Op::Report { attempt } = row.op {
                rows.get(&attempt).and_then(|r| r.out.attempt.as_ref())
            } else {
                o.attempt.as_ref()
            };
            let prim = primitives(&row.op, o.peer, o.plan, historical)?;
            let expected =
                judge.resolve(&world, *id, INTENT, &prim, at, &DecisionContext::default())?;
            ensure!(
                native
                    == Event::ActionResolved {
                        id: *id,
                        intent: INTENT.to_owned(),
                        actions: expected
                    },
                "native consequence differs from historical judgment"
            );
            replay.apply(&mut world, native_seq, native_time, &native)?;
            if matches!(row.op, Op::Enroll { .. }) {
                ensure!(
                    active(&world, *id, o.peer, o.plan),
                    "wrong native plan number"
                )
            }
        } else if matches!(&ev,Event::ActionResolved{intent,..} if intent==INTENT) {
            pending = Some((seq, at, ev));
            continue;
        } else if matches!(&ev,Event::Effects{cause,..} if cause.starts_with(TAG)) {
            bail!("orphan practicum receipt")
        }
        replay.apply(&mut world, seq, at, &ev)?;
    }
    ensure!(pending.is_none(), "incomplete practicum transaction");
    replay.finish(&mut world)?;
    Ok((rows, world))
}
fn active(w: &World, learner: u32, other: u32, plan: u32) -> bool {
    w.agendas.get(&learner).is_some_and(|a| {
        a.active.iter().any(|p| {
            p.id == plan && p.to == Some(other) && p.goal == "Проверять копию перед печатью"
        })
    })
}
fn enabled(c: &Connection) -> Result<bool> {
    Ok(c.query_row(
        "SELECT value FROM meta WHERE key='learning173.enabled'",
        [],
        |r| r.get::<_, String>(0),
    )
    .optional()?
    .as_deref()
        == Some("1"))
}
fn clock(c: &Connection) -> Result<i64> {
    Ok(
        c.query_row("SELECT value FROM meta WHERE key='now'", [], |r| {
            r.get::<_, String>(0)
        })?
        .parse()?,
    )
}
pub fn disable(db: &Path, world: &str) -> Result<()> {
    let mut c = existing(db)?;
    let tx = c.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    ensure!(
        enabled(&tx)? && world == ticket(&tx, db, tip(&tx)?)?,
        "off or wrong world"
    );
    tx.execute(
        "UPDATE meta SET value='0' WHERE key='learning173.enabled'",
        [],
    )?;
    tx.commit()?;
    Ok(())
}
pub fn status(db: &Path) -> Result<(Option<String>, i64, i64)> {
    let mut c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let tx = c.transaction()?;
    let exists: Option<u8> = tx
        .query_row("SELECT 1 FROM meta WHERE key=?1", [KEY], |r| r.get(0))
        .optional()?;
    let is_enabled = enabled(&tx)?;
    Ok((
        exists
            .filter(|_| is_enabled)
            .map(|_| ticket(&tx, db, tip(&tx)?))
            .transpose()?,
        tip(&tx)?,
        clock(&tx)?,
    ))
}
/// Owner-only. A peer sees their shared lesson/correction, never the learner's private evaluation.
pub fn view(db: &Path, pack: &Path, world: &str, viewer: u32) -> Result<Vec<serde_json::Value>> {
    let mut c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let tx = c.transaction()?;
    ensure!(
        enabled(&tx)? && valid_ancestor(&tx, db, world)?,
        "experiment off or wrong world"
    );
    let (records, w) = verified(&tx, db, &Pack::load(pack)?)?;
    records.into_values().filter(|r|r.out.at<=w.now.0&&(r.out.actor==viewer||r.out.peer==viewer&&!matches!(r.op,Op::Apply{..}))).map(|r|{
        Ok(if r.out.actor==viewer {
            serde_json::json!({"receipt":r.out,"operation":r.op})
        } else if matches!(r.op,Op::Counter{..}|Op::Introduce{..}|Op::CheckIn{..}){
            let p=primitives(&r.op,r.out.peer,r.out.plan,None)?;
            let Some(Primitive::Message{text,..})=p.first() else{bail!("missing shared message")};
            serde_json::json!({"shared":r.out.seq,"from":r.out.actor,"at":r.out.at,"message":r.op,"text":text})
        } else {serde_json::json!({"shared":r.out.seq,"from":r.out.actor,"at":r.out.at})}
        )
    }).collect()
}
pub fn execute(
    db: &Path,
    pack: &Path,
    world: &str,
    revision: i64,
    expected_minute: i64,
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
    ensure!(enabled(&tx)?, "experiment off or wrong world");
    ensure!(
        world == ticket(&tx, db, revision)?,
        "different journal continuation"
    );
    let pack = Pack::load(pack)?;
    let (rows, mut w) = verified(&tx, db, &pack)?;
    if let Some(r) = rows
        .values()
        .find(|r| r.out.actor == actor && r.request == request)
    {
        ensure!(r.op == op, "request conflict");
        return Ok(r.out.clone());
    }
    let rev = tip(&tx)?;
    ensure!(
        revision == rev && expected_minute == w.now.0,
        "stale revision or clock"
    );
    let now = w.now;
    w.price_level = pack.inflation_at(now);
    let (peer, mut plan, attempt) = derive(&rows, actor, now.0, &op)?;
    ensure!(
        actor != peer
            && [actor, peer].iter().all(|i| w
                .residents
                .get(i)
                .is_some_and(|r| r.alive && !r.real && r.age(now) >= 18)),
        "unavailable fictional participants"
    );
    if plan > 0 {
        let (learner, other) = if matches!(op, Op::Counter { .. } | Op::CheckIn { .. }) {
            (peer, actor)
        } else {
            (actor, peer)
        };
        ensure!(
            w.agendas
                .get(&learner)
                .is_some_and(|a| a.active.iter().any(|p| p.id == plan
                    && p.to == Some(other)
                    && p.goal == "Проверять копию перед печатью")),
            "promise no longer active"
        );
    }
    let prim = primitives(&op, peer, plan, attempt.as_ref())?;
    let store = Store::read_only(db)?;
    let b = brain();
    let judge = Judge {
        brain: &b,
        pack: &pack,
        store: &store,
    };
    let acts = judge.resolve(&w, actor, INTENT, &prim, now, &DecisionContext::default())?;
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
    w.apply(now, &event);
    if matches!(op, Op::Enroll { .. }) {
        plan = w.agendas[&actor]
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
        attempt: if matches!(op, Op::Report { .. }) {
            None
        } else {
            attempt
        },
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
