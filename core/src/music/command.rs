use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// Only the trusted host can opt in, identify its world and choose a player.
/// The in-world request does not grant these permissions.
#[derive(Clone, Copy)]
pub enum Access<'a> {
    Disabled,
    Observer(&'a str),
    Player {
        world_id: &'a str,
        actor: ResidentId,
    },
}

#[derive(Debug, Clone, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub result: Option<Effect>,
}

impl Outcome {
    fn no(reason: Reason, revision: i64) -> Self {
        Self {
            accepted: false,
            reason,
            event_refs: vec![],
            revision,
            cost_minutes: 0,
            amount_minor: 0,
            result: None,
        }
    }
    fn received(seq: i64, revision: i64, reason: Reason, effect: Effect) -> Self {
        let (cost_minutes, amount_minor) = match &effect {
            Effect::Closed { result } => (result.cost_minutes, result.amount_minor),
            _ => (0, 0),
        };
        Self {
            accepted: true,
            reason,
            event_refs: vec![seq],
            revision,
            cost_minutes,
            amount_minor,
            result: Some(effect),
        }
    }
}

fn current(c: &Connection, w: &World) -> Result<bool> {
    let (rev, high, clock, pending): (i64, i64, String, bool) = c.query_row(
        "SELECT (SELECT MAX(seq) FROM events),seq,value,
         EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')
         FROM sqlite_sequence,meta WHERE name='events' AND key='now'",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?)),
    )?;
    Ok(!pending && rev == high && rev == w.journal_revision && clock.parse::<i64>()? == w.now.0)
}

impl Sim {
    pub fn music_command(&mut self, access: Access<'_>, request: Request) -> Result<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let no = |r| Ok(Outcome::no(r, rev));
        let Access::Player { world_id, actor } = access else {
            return no(if matches!(access, Access::Disabled) {
                Reason::Disabled
            } else {
                Reason::Unavailable
            });
        };
        if world_id != request.world_id || request.actor != actor || !active(w, actor, w.now) {
            return no(Reason::Unavailable);
        }
        let tx = Transaction::new_unchecked(
            self.store.music_connection()?,
            TransactionBehavior::Immediate,
        )?;
        if !current(&tx, w)? {
            return no(Reason::Stale);
        }
        if let Some(seq) = w
            .music
            .receipts
            .get(&actor)
            .and_then(|r| r.get(&request.request_id))
            .copied()
        {
            let data: String = tx.query_row(
                "SELECT payload FROM events WHERE seq=?1 AND kind='music'",
                [seq],
                |row| row.get(0),
            )?;
            let Event::Music { record } = serde_json::from_str(&data)? else {
                anyhow::bail!("music: missing receipt")
            };
            if record.request != request {
                return no(Reason::Conflict);
            }
            // The receipt always describes the original cost, not a new debit.
            return Ok(Outcome::received(seq, rev, Reason::Replayed, record.effect));
        }
        let now = w.now;
        let effect = match request.plan(w, now) {
            Ok(e) => e,
            Err(reason) => return no(reason),
        };
        let result = Outcome::received(rev + 1, rev + 1, Reason::Applied, effect.clone());
        let event = Event::Music {
            record: Box::new(Record {
                payload_version: 1,
                request,
                effect,
            }),
        };
        ensure!(
            self.store.append(now, &event)? == rev + 1,
            "music: changed sequence"
        );
        tx.commit()?;
        self.world.apply(now, &event);
        self.stats.events += 1;
        Ok(result)
    }

    /// Point-in-time safe projection. No activity, account, model call or
    /// cached grant is created by looking at a card or navigating to an artist.
    pub fn music_catalog(
        &self,
        access: Access<'_>,
        service: Service,
        artist: Option<ResidentId>,
        page: usize,
    ) -> Result<serde_json::Value> {
        let w = &self.world;
        let (world_id, actor) = match access {
            Access::Disabled => anyhow::bail!("music disabled"),
            Access::Observer(id) => (id, None),
            Access::Player { world_id, actor } => {
                ensure!(active(w, actor, w.now), "music unavailable");
                (world_id, Some(actor))
            }
        };
        ensure!(
            token(world_id) && current(self.store.music_connection()?, w)?,
            "music unavailable"
        );
        let data = catalog::project(w, world_id, actor, service, artist, page);
        ensure!(
            current(self.store.music_connection()?, w)?,
            "stale music projection"
        );
        Ok(data)
    }
}
