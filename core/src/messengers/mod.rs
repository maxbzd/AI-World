//! №117: explicit, local God-mode interactions and read-only resident projections.
//! Ordinary simulation runs never enrol a resident or enable an experimental service.
pub mod model;
use crate::events::Event;
use anyhow::{Context, Result, ensure};
use model::{Channel, Op, Person, Record, Request, Service};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap as Map, BTreeSet as Set},
    path::Path,
};
// Match the replay payload as well as its denormalized index tag. A damaged index tag
// must never silently skip a withdrawal. The optional index is created on explicit activation.
const PRIVATE_ROWS: &str = "kind IN ('born','died','messenger117') OR json_extract(payload,'$.type') IN ('born','died','messenger117')";
const MODE: &str = "messengers117.enabled";
const SCOPE: &str = "messengers117.world";
fn connect(db: &Path, write: bool) -> Result<Connection> {
    let flags = if write {
        OpenFlags::SQLITE_OPEN_READ_WRITE
    } else {
        OpenFlags::SQLITE_OPEN_READ_ONLY
    };
    let c = Connection::open_with_flags(db, flags)?;
    c.busy_timeout(std::time::Duration::from_secs(5))?;
    Ok(c)
}
fn key(c: &Connection, key: &str) -> Result<Option<String>> {
    Ok(
        c.query_row("SELECT value FROM meta WHERE key=?", [key], |r| r.get(0))
            .optional()?,
    )
}
fn set(c: &Connection, key: &str, value: &str) -> Result<()> {
    c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",params![key,value])?;
    Ok(())
}
fn clock(c: &Connection) -> Result<(i64, i64)> {
    let (last, hi, first, count): (i64, i64, String, i64) = c.query_row(
        "SELECT (SELECT max(seq) FROM events),seq,(SELECT kind FROM events WHERE seq=1),(SELECT count(*) FROM events) FROM sqlite_sequence WHERE name='events'", [],
        |row|Ok((row.get(0)?,row.get(1)?,row.get(2)?,row.get(3)?))
    )?;
    ensure!(
        first == "world_created" && hi == last && last == count && last > 0,
        "invalid world journal"
    );
    let now: i64 = key(c, "now")?.context("missing world clock")?.parse()?;
    ensure!(now >= 0, "invalid world clock");
    Ok((last, now))
}
fn stamp(c: &Connection) -> Result<Value> {
    let (rev, now) = clock(c)?;
    Ok(
        json!({"world_id":key(c,SCOPE)?,"enabled":key(c,MODE)?.as_deref()==Some("1"),"revision":rev,"now_minute":now}),
    )
}
pub fn status(db: &Path) -> Result<Value> {
    let mut c = connect(db, false)?;
    let tx = c.transaction()?;
    stamp(&tx)
}
/// Only explicit enable initializes the world scope. Read-only views and normal loads do not migrate a save.
pub fn switch(db: &Path, on: bool) -> Result<Value> {
    let mut c = connect(db, true)?;
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    clock(&tx)?;
    if on {
        tx.execute_batch(&format!(
            "CREATE INDEX IF NOT EXISTS messenger117_projection ON events(seq) WHERE {PRIVATE_ROWS}"
        ))?;
    }
    if on && key(&tx, SCOPE)?.is_none() {
        let id: String = tx.query_row("SELECT lower(hex(randomblob(16)))", [], |r| r.get(0))?;
        set(&tx, SCOPE, &id)?
    }
    if on || key(&tx, MODE)?.is_some() {
        set(&tx, MODE, if on { "1" } else { "0" })?
    }
    let v = stamp(&tx)?;
    tx.commit()?;
    Ok(v)
}
/// A game fork is a new command namespace; historical source events remain valid.
pub fn rotate_fork(db: &Path) -> Result<()> {
    let c = connect(db, true)?;
    c.execute(
        "UPDATE meta SET value=lower(hex(randomblob(16))) WHERE key=?",
        [SCOPE],
    )?;
    Ok(())
}
#[derive(Default)]
pub(crate) struct History {
    channels: Map<Service, Channel>,
    requests: Map<(String, Person, String), i64>,
}
impl History {
    pub(crate) fn verify(
        &mut self,
        seq: i64,
        at: i64,
        record: &Record,
        people: &Set<Person>,
    ) -> Result<()> {
        let r = &record.request;
        ensure!(
            record.version == 1 && r.expected_revision == seq - 1,
            "invalid messenger receipt #{seq}"
        );
        request_shape(r)?;
        let key = (r.world_id.clone(), r.actor, r.request_id.clone());
        ensure!(
            !self.requests.contains_key(&key),
            "duplicate request #{seq}"
        );
        let delivered = self
            .channels
            .entry(r.service)
            .or_default()
            .apply(seq, at, r, people)?;
        ensure!(
            record.delivered == delivered,
            "delivery does not match consent at #{seq}"
        );
        self.requests.insert(key, seq);
        Ok(())
    }
}
#[derive(Default)]
struct State {
    history: History,
    people: Set<Person>,
}
fn replay(c: &Connection, now: i64) -> Result<State> {
    let mut out = State::default();
    let query = format!("SELECT seq,t,kind,payload FROM events WHERE {PRIVATE_ROWS} ORDER BY seq");
    let mut sel = c.prepare(&query)?;
    let rows = sel.query_map([], |r| {
        Ok((
            r.get::<_, i64>(0)?,
            r.get::<_, i64>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, String>(3)?,
        ))
    })?;
    for row in rows {
        let (seq, t, kind, payload) = row?;
        match serde_json::from_str::<Event>(&payload)
            .with_context(|| format!("corrupt event #{seq}"))?
        {
            Event::Born { id, real, .. } if kind == "born" => {
                if !real {
                    out.people.insert(id);
                }
            }
            Event::Died { id, .. } if kind == "died" => {
                out.people.remove(&id);
            }
            Event::Messenger117 { record } if kind == "messenger117" => {
                ensure!(t >= 0 && t <= now, "invalid receipt timestamp #{seq}");
                out.history.verify(seq, t, &record, &out.people)?;
            }
            _ => anyhow::bail!("invalid world projection #{seq}"),
        }
    }
    Ok(out)
}
fn enabled(c: &Connection, world: &str) -> Result<()> {
    ensure!(key(c, MODE)?.as_deref() == Some("1"), "messengers disabled");
    ensure!(key(c, SCOPE)?.as_deref() == Some(world), "world changed");
    Ok(())
}
fn request_shape(r: &Request) -> Result<()> {
    ensure!(
        r.world_id.len() == 32
            && r.world_id.bytes().all(|b| b.is_ascii_hexdigit())
            && (1..=96).contains(&r.request_id.len())
            && r.request_id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.')),
        "invalid command identifier"
    );
    Ok(())
}
pub fn view(db: &Path, world: &str, actor: Person, service: Service) -> Result<Value> {
    let mut c = connect(db, false)?;
    let tx = c.transaction()?;
    enabled(&tx, world)?;
    let (revision, now) = clock(&tx)?;
    let mut s = replay(&tx, now)?;
    ensure!(s.people.contains(&actor), "resident unavailable");
    Ok(
        json!({"world_id":world,"revision":revision,"now_minute":now,"actor":actor,"service":service,"view":s.history.channels.entry(service).or_default().view(actor,now)}),
    )
}
pub fn act(db: &Path, r: Request) -> Result<Value> {
    request_shape(&r)?;
    ensure!(
        !r.request_id.starts_with("sim."),
        "reserved simulation request ID"
    );
    let mut c = connect(db, true)?;
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    enabled(&tx, &r.world_id)?;
    let (rev, now) = clock(&tx)?;
    let mut s = replay(&tx, now)?;
    if let Some(id) = s
        .history
        .requests
        .get(&(r.world_id.clone(), r.actor, r.request_id.clone()))
    {
        let payload: String =
            tx.query_row("SELECT payload FROM events WHERE seq=?", [id], |row| {
                row.get(0)
            })?;
        ensure!(
            matches!(serde_json::from_str::<Event>(&payload)?, Event::Messenger117 {record} if record.request == r),
            "request ID reused with different content"
        );
        return Ok(
            json!({"accepted":true,"repeated":true,"event_id":id,"revision":rev,"amount_minor":0,"cost_minutes":0}),
        );
    }
    ensure!(r.expected_revision == rev, "stale revision; refresh");
    let seq = rev.checked_add(1).context("journal exhausted")?;
    let recipients = s
        .history
        .channels
        .entry(r.service)
        .or_default()
        .apply(seq, now, &r, &s.people)?;
    let ev = Event::Messenger117 {
        record: Box::new(Record {
            version: 1,
            request: r,
            delivered: recipients,
        }),
    };
    tx.execute(
        "INSERT INTO events(t,kind,subject,payload) VALUES(?,'messenger117',NULL,?)",
        params![now, serde_json::to_string(&ev)?],
    )?;
    ensure!(tx.last_insert_rowid() == seq, "wrong revision");
    tx.commit()?;
    Ok(
        json!({"accepted":true,"repeated":false,"event_id":seq,"revision":seq,"amount_minor":0,"cost_minutes":0}),
    )
}
/// Advance R6's existing communication counters without copying private text into residents' public diaries.
pub(crate) fn fold(world: &mut crate::world::World, record: &Record) {
    if matches!(record.request.op, Op::Send { .. }) {
        if let Some(p) = world.residents.get_mut(&record.request.actor) {
            p.life.messages_sent = p.life.messages_sent.saturating_add(1)
        }
        for id in &record.delivered {
            if let Some(p) = world.residents.get_mut(id) {
                p.life.messages_received = p.life.messages_received.saturating_add(1)
            }
        }
    }
}

/// Decide at most one invitation per natural weekly reflection. A cancelled invitation is not
/// queued work and cannot be revived. The local draw is independent of the R6 decision RNG.
impl History {
    pub(crate) fn proposal(
        &self,
        w: &crate::world::World,
        actor: Person,
    ) -> Option<(Service, i64, bool)> {
        let person = w.residents.get(&actor)?;
        if person.real || !person.alive || person.attention == Some(0) {
            return None;
        }
        let sober = |id| w.residents.get(&id).is_some_and(|r| r.alive && !r.real);
        let (service, (invite, sender)) = self
            .channels
            .iter()
            .filter_map(|(s, c)| Some((*s, c.pending_for(actor, sober)?)))
            .min_by_key(|(_, i)| i.0)?;
        // Native relationship and two existing traits; more sociable residents accept more
        // often. No identity, text or individual decision is added to the public newsfeed.
        let relation = person
            .relations
            .get(&sender)
            .copied()
            .unwrap_or(0.)
            .clamp(-1., 1.);
        let probability = (0.08
            + 0.50 * person.traits.agreeableness
            + 0.30 * person.traits.extraversion
            + 0.25 * relation)
            .clamp(0.05, 0.95);
        let draw = crate::rng::mix(w.seed, crate::rng::mix(invite as u64, actor as u64)) % 10000;
        Some((service, invite, draw < (probability * 10000.) as u64))
    }
}

#[cfg(test)]
mod tests;
