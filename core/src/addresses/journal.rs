use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result as EngineResult, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// Supplied by the trusted host, never deserialized from a request.
#[derive(Clone, Copy, Debug, Default)]
pub enum Access<'a> {
    #[default]
    Disabled,
    Enabled {
        world_id: &'a str,
        actor: Option<u32>,
    },
}

#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Invalid,
    Unavailable,
    Conflict,
    Stale,
    InsufficientFunds,
    Cycle,
    TooDeep,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_ids: Vec<i64>,
    pub cost_minutes: i64,
    /// A duplicate reports the original cost, not a new debit.
    pub amount_minor: i64,
}

impl Outcome {
    fn rejected(reason: Reason, revision: i64) -> Self {
        Self {
            accepted: false,
            reason,
            revision,
            event_ids: vec![],
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
    fn accepted(r: &Request, reason: Reason, revision: i64) -> Self {
        let amount_minor = match r.action {
            Action::Register { amount_minor, .. } | Action::Renew { amount_minor, .. } => {
                amount_minor
            }
            _ => 0,
        };
        Self {
            accepted: true,
            reason,
            revision,
            event_ids: vec![r.expected_revision + 1],
            cost_minutes: 0,
            amount_minor,
        }
    }
}

fn snapshot(c: &Connection) -> EngineResult<(i64, i64)> {
    let (last, high, minute): (i64, i64, String) = c.query_row(
        "SELECT (SELECT MAX(seq) FROM events), seq, value FROM sqlite_sequence,meta
         WHERE name='events' AND key='now'",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
    )?;
    ensure!(last == high, "incomplete address journal");
    Ok((last, minute.parse()?))
}

impl Sim {
    /// Execute on an idle simulation, after verifying a trusted session.
    /// Persist before mutating memory. Replaying a lost response returns
    /// only the old receipt; a new reservation needs a new request ID.
    pub fn address_command(
        &mut self,
        access: Access<'_>,
        request: Request,
    ) -> EngineResult<Outcome> {
        let rev = self.world.journal_revision;
        let Access::Enabled { world_id, actor } = access else {
            return Ok(Outcome::rejected(Reason::Disabled, rev));
        };
        let book = &self.world.addresses;
        if actor != Some(request.actor)
            || world_id != request.world_id
            || !book.same_world(world_id)
        {
            return Ok(Outcome::rejected(Reason::Unavailable, rev));
        }
        let c = self.store.address_connection()?;
        let tx = Transaction::new_unchecked(c, TransactionBehavior::Immediate)?;
        let (last, minute) = snapshot(&tx)?;
        let refuse = |reason| Ok(Outcome::rejected(reason, last));
        let now = self.world.now;
        if last != rev || minute != now.0 || now < book.last_at {
            return refuse(Reason::Stale);
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return refuse(Reason::Unavailable);
        }
        if let Some(old) = book.requests.get(&request.request_id) {
            let raw: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [old], |row| {
                    row.get(0)
                })?;
            let Event::Address { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("broken address index")
            };
            ensure!(record.payload_version == 1, "unknown receipt version");
            return if record.request == request {
                Ok(Outcome::accepted(&request, Reason::Replayed, last))
            } else {
                refuse(Reason::Conflict)
            };
        }
        let record = Record {
            payload_version: 1,
            request,
        };
        if let Err(why) = record.plan(&self.world, now) {
            return refuse(why);
        }
        let response = Outcome::accepted(&record.request, Reason::Applied, last + 1);
        let event = Event::Address {
            record: Box::new(record),
        };
        ensure!(
            self.store.append(now, &event)? == last + 1,
            "address seq changed"
        );
        tx.commit()?;
        self.world.apply(now, &event);
        self.stats.events += 1;
        Ok(response)
    }

    /// Never reuse the view for another render. It holds no authority over
    /// private objects and cannot escape the current read.
    pub fn read_addresses<T>(
        &self,
        access: Access<'_>,
        query: impl FnOnce(&Directory<'_>) -> T,
    ) -> EngineResult<T> {
        let Access::Enabled { world_id, actor } = access else {
            anyhow::bail!("addresses disabled")
        };
        ensure!(
            token(world_id, false) && self.world.addresses.same_world(world_id),
            "different address scope"
        );
        let c = self.store.address_connection()?;
        ensure!(
            snapshot(c)? == (self.world.journal_revision, self.world.now.0)
                && self.world.now >= self.world.addresses.last_at,
            "stale addresses"
        );
        Ok(query(&Directory {
            world: &self.world,
            scope: world_id,
            actor,
        }))
    }
}
