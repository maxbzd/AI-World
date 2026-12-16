use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// Assigned by the local host, not by a page or model payload.
#[derive(Clone, Copy)]
pub enum Access<'a> {
    Disabled,
    Observe {
        world_id: &'a str,
    },
    God {
        world_id: &'a str,
        actor: ResidentId,
    },
}

#[derive(Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub lot_id: Option<i64>,
    pub amount_minor: i64,
    pub cost_minutes: u16,
}
impl Outcome {
    fn reply(r: &Request, reason: Reason, revision: i64) -> Self {
        let accepted = matches!(reason, Reason::Applied | Reason::Replayed);
        let seq = r.expected_revision.saturating_add(1);
        Outcome {
            accepted,
            reason,
            revision,
            cost_minutes: 0,
            event_refs: if accepted { vec![seq] } else { vec![] },
            lot_id: accepted.then_some(r.target.unwrap_or(seq)),
            amount_minor: match r.action {
                Action::Buy { price_minor, .. } if accepted => price_minor,
                _ => 0,
            },
        }
    }
}

fn tip(db: &Connection) -> Result<(i64, i64)> {
    let (seq, last, now): (i64, i64, String) = db.query_row(
        "SELECT seq,(SELECT MAX(seq) FROM events),value FROM sqlite_sequence,meta
         WHERE name='events' AND key='now'",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
    )?;
    ensure!(seq == last, "incomplete world");
    Ok((seq, now.parse()?))
}

impl Sim {
    pub fn stores_catalog(&self, access: Access<'_>) -> Result<Catalog> {
        let (world_id, actor) = match access {
            Access::Disabled => anyhow::bail!("stores disabled"),
            Access::Observe { world_id } => (world_id, None),
            Access::God { world_id, actor } => (world_id, Some(actor)),
        };
        let w = &self.world;
        ensure!(
            self.pack.world.currency == "UAH"
                && w.stores.belongs(world_id)
                && w.stores.last_minute <= w.now.0
                && actor.is_none_or(|id| available(w, id, w.now))
                && self.store.meta_get("studio")?.as_deref() != Some("pending")
                && tip(self.store.stores_connection()?)? == (w.journal_revision, w.now.0),
            "wrong world, unavailable actor or stale simulation"
        );
        Ok(view::catalog(w, &self.pack, world_id, actor))
    }

    /// All writers serialize on the world database, including separate Sim handles.
    /// A full retry returns the immutable receipt, never fresh shopping authority.
    pub fn stores_command(&mut self, access: Access<'_>, r: Request) -> Result<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let (world_id, actor) = match access {
            Access::Disabled => return Ok(Outcome::reply(&r, Reason::Disabled, rev)),
            Access::Observe { .. } => return Ok(Outcome::reply(&r, Reason::Unavailable, rev)),
            Access::God { world_id, actor } => (world_id, actor),
        };
        if r.actor != actor
            || r.world_id != world_id
            || !w.stores.belongs(world_id)
            || self.pack.world.currency != "UAH"
        {
            return Ok(Outcome::reply(&r, Reason::Unavailable, rev));
        }
        let tx = Transaction::new_unchecked(
            self.store.stores_connection()?,
            TransactionBehavior::Immediate,
        )?;
        let (seq, minute) = tip(&tx)?;
        if (seq, minute) != (rev, w.now.0) {
            return Ok(Outcome::reply(&r, Reason::Stale, seq));
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return Ok(Outcome::reply(&r, Reason::Unavailable, rev));
        }
        if let Some(&seq) = w.stores.requests.get(&r.request_id) {
            let raw: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |row| {
                    row.get(0)
                })?;
            let Event::Stores { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("wrong shop receipt")
            };
            let reason = if record.payload_version == 1 && record.request == r {
                Reason::Replayed
            } else {
                Reason::Conflict
            };
            return Ok(Outcome::reply(&r, reason, rev));
        }
        let record = Record {
            payload_version: 1,
            request: r,
        };
        if let Err(reason) = record.validate(w, w.now) {
            return Ok(Outcome::reply(&record.request, reason, rev));
        }
        if let Action::Publish { edition } = &record.request.action
            && !edition
                .source(w, actor, w.now)
                .is_some_and(|(_, p)| view::tangible(&self.pack, p))
        {
            return Ok(Outcome::reply(&record.request, Reason::Unavailable, rev));
        }
        let out = Outcome::reply(&record.request, Reason::Applied, rev + 1);
        let ev = Event::Stores {
            record: Box::new(record),
        };
        let now = w.now;
        ensure!(
            self.store.append(now, &ev)? == rev + 1,
            "unexpected receipt number"
        );
        tx.commit()?;
        self.world.apply(now, &ev);
        self.stats.events += 1;
        Ok(out)
    }
}
