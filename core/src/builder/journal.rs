//! A single write path for host-authorized resident actions and the local
//! intervention panel. Actor/world are independent of the submitted JSON.
use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result as EngineResult, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

#[derive(Copy, Clone)]
pub enum Access<'a> {
    Disabled,
    Enabled {
        world_id: &'a str,
        actor: Option<u32>,
    },
}

#[derive(Debug, Copy, Clone, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Stale,
    Invalid,
    Conflict,
    Unavailable,
    Limit,
}

#[derive(Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub page_id: Option<u64>,
    pub cost_minutes: u16,
    pub amount_minor: i64,
}
impl Outcome {
    fn reply(why: Reason, rev: i64, r: &Request) -> Self {
        let accepted = matches!(why, Reason::Applied | Reason::Replayed);
        Self {
            accepted,
            reason: why,
            revision: rev,
            event_refs: if accepted {
                vec![r.expected_revision + 1]
            } else {
                vec![]
            },
            page_id: accepted.then(|| r.target.unwrap_or((r.expected_revision + 1) as u64)),
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
}

fn tip(c: &Connection) -> EngineResult<(i64, i64)> {
    let (head, tail, now): (i64, i64, String) = c.query_row(
        "SELECT seq,(SELECT MAX(seq) FROM events),value FROM sqlite_sequence,meta
         WHERE name='events' AND key='now'",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
    )?;
    ensure!(head == tail, "incomplete world");
    Ok((head, now.parse()?))
}
impl Sim {
    /// Apply on an idle Sim. Acknowledgement means committed, not queued.
    /// Reusing an ID with any other parameter is never a new operation.
    pub fn builder_command(&mut self, access: Access<'_>, r: Request) -> EngineResult<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let Access::Enabled { actor, world_id } = access else {
            return Ok(Outcome::reply(Reason::Disabled, rev, &r));
        };
        if actor != Some(r.actor) || r.world_id != world_id || !w.builder.belongs(world_id) {
            return Ok(Outcome::reply(Reason::Unavailable, rev, &r));
        }
        let tx = Transaction::new_unchecked(
            self.store.builder_connection()?,
            TransactionBehavior::Immediate,
        )?;
        let (tip, minute) = tip(&tx)?;
        if (tip, minute) != (rev, w.now.0) {
            return Ok(Outcome::reply(Reason::Stale, tip, &r));
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return Ok(Outcome::reply(Reason::Unavailable, rev, &r));
        }
        if let Some(seq) = w.builder.requests.get(&r.request_id) {
            let raw: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |row| {
                    row.get(0)
                })?;
            let Event::Builder { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("wrong page receipt")
            };
            ensure!(record.payload_version == 1, "unknown page receipt");
            let reason = if record.request == r {
                Reason::Replayed
            } else {
                Reason::Conflict
            };
            return Ok(Outcome::reply(reason, rev, &r));
        }
        let record = Record {
            request: r,
            payload_version: 1,
        };
        let at = w.now;
        if let Err(reason) = record.validate(w, at) {
            return Ok(Outcome::reply(reason, rev, &record.request));
        }
        let out = Outcome::reply(Reason::Applied, rev + 1, &record.request);
        let event = Event::Builder {
            record: Box::new(record),
        };
        ensure!(
            self.store.append(at, &event)? == rev + 1,
            "page journal moved"
        );
        tx.commit()?;
        self.world.apply(at, &event);
        self.stats.events += 1;
        Ok(out)
    }

    /// A renderer never gets a reusable authorization token or the world.
    pub fn read_builder<T>(
        &self,
        access: Access<'_>,
        f: impl FnOnce(&Directory<'_>) -> T,
    ) -> EngineResult<T> {
        let Access::Enabled { actor, world_id } = access else {
            anyhow::bail!("editor disabled")
        };
        let w = &self.world;
        ensure!(
            valid_id(world_id, false) && w.builder.belongs(world_id),
            "wrong save"
        );
        ensure!(
            tip(self.store.builder_connection()?)? == (w.journal_revision, w.now.0)
                && w.builder.last_minute <= w.now.0,
            "stale world"
        );
        ensure!(
            actor.is_none_or(|id| active(w, id, w.now)),
            "actor unavailable"
        );
        Ok(f(&Directory { w, world_id, actor }))
    }
}
