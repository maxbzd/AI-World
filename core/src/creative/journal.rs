//! Apply exactly one record to the primary R6 SQLite journal. Validate again
//! on replay before the projection changes. No secondary clock or payment.
use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

#[derive(Clone, Copy, Debug)]
pub enum Access<'a> {
    Off,
    Observer(&'a str),
    God { world_id: &'a str, actor: u32 },
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Invalid,
    Unavailable,
    Stale,
    Full,
    Conflict,
    Duplicate,
}
#[derive(Clone, Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub cost_minutes: i64,
    pub amount_minor: i64,
}
impl Outcome {
    fn at(reason: Reason, revision: i64, receipt: Option<i64>) -> Self {
        Self {
            accepted: receipt.is_some(),
            reason,
            revision,
            event_refs: receipt.into_iter().collect(),
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
}

fn current(db: &Connection, w: &World) -> Result<bool> {
    let (tip, high, clock, pending): (i64, i64, String, bool) = db.query_row(
        "SELECT (SELECT MAX(seq) FROM events), seq, value,
                EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')
         FROM meta,sqlite_sequence WHERE key='now' AND name='events'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
    )?;
    Ok(!pending
        && tip == high
        && tip == w.journal_revision
        && clock.parse::<i64>()? == w.now.0
        && w.creative.last_minute <= w.now.0)
}
impl Sim {
    pub fn creative_command(&mut self, access: Access<'_>, q: Request) -> Result<Outcome> {
        use Reason::*;
        let w = &self.world;
        let rev = w.journal_revision;
        let no = |reason| Ok(Outcome::at(reason, rev, None));
        let Access::God { world_id, actor } = access else {
            return no(if matches!(access, Access::Off) {
                Disabled
            } else {
                Unavailable
            });
        };
        if q.world_id != world_id
            || q.actor != actor
            || !w.creative.permits(world_id)
            || !active(w, actor, w.now)
        {
            return no(Unavailable);
        }
        let tx = Transaction::new_unchecked(
            self.store.creative_connection()?,
            TransactionBehavior::Immediate,
        )?;
        if !current(&tx, w)? {
            return no(Stale);
        }
        if let Some(&seq) = w.creative.requests.get(&q.request_id) {
            let raw: String = tx.query_row(
                "SELECT payload FROM events WHERE seq=? AND kind='creative_v1'",
                [seq],
                |row| row.get(0),
            )?;
            let Event::Creative { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("creative: corrupt receipt")
            };
            if q != record.request || record.payload_version != 1 {
                return no(Conflict);
            }
            // Only the historic sequence, never an old snapshot or a new grant.
            return Ok(Outcome::at(Replayed, rev, Some(seq)));
        }
        let t = w.now;
        if let Err(why) = q.validate(w, t) {
            return no(why);
        }
        let e = Event::Creative {
            record: Box::new(Record {
                payload_version: 1,
                request: q,
            }),
        };
        let seq = self.store.append(t, &e)?;
        ensure!(seq == rev + 1, "creative: changed journal");
        tx.commit()?;
        self.world.apply(t, &e);
        self.stats.events += 1;
        Ok(Outcome::at(Applied, seq, Some(seq)))
    }
    /// Public data and operator-only drafts always resolve at the same tip.
    pub fn creative_view(&self, access: Access<'_>, check_only: bool) -> Result<serde_json::Value> {
        let (world_id, actor) = match access {
            Access::Off => anyhow::bail!("creative disabled"),
            Access::Observer(id) => (id, None),
            Access::God { world_id, actor } => {
                ensure!(active(&self.world, actor, self.world.now), "unavailable");
                (world_id, Some(actor))
            }
        };
        let db = self.store.creative_connection()?;
        ensure!(
            self.world.creative.permits(world_id) && current(db, &self.world)?,
            "unavailable"
        );
        let value = view::snapshot(&self.world, world_id, actor, check_only);
        ensure!(current(db, &self.world)?, "stale creative view");
        Ok(value)
    }
}
