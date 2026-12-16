use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};
use serde_json::{Value, json};

/// Trusted local host chooses a copy and an optional explicit God-mode actor.
/// Neither identity nor permission comes from the serialized command.
#[derive(Debug, Clone, Copy)]
pub enum Access<'a> {
    Disabled,
    Observe(&'a str),
    Player { world_id: &'a str, actor: Rid },
}

pub(super) fn current(c: &Connection, w: &World) -> Result<()> {
    let (rev, high, now, draft): (i64, i64, String, bool) = c.query_row(
        "SELECT (SELECT MAX(seq) FROM events), seq, value,
          EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')
          FROM sqlite_sequence, meta WHERE name='events' AND key='now'",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?)),
    )?;
    ensure!(
        !draft && high == rev && rev == w.journal_revision && now.parse::<i64>()? == w.now.0,
        "stale_session"
    );
    Ok(())
}

impl Sim {
    /// Identical retries return the original receipt with zero *additional*
    /// spend. The result of a trial is not disclosed by a preview.
    pub fn game_command(&mut self, access: Access<'_>, q: Request) -> Result<Value> {
        let w = &self.world;
        let no = |why: &str| {
            Ok(
                json!({"accepted":false,"reason":why,"revision":w.journal_revision,
            "event_refs":[],"cost_minutes":0,"amount_minor":0}),
            )
        };
        let Access::Player { world_id, actor } = access else {
            return no("disabled_or_observer");
        };
        if q.world_id != world_id
            || q.actor != actor
            || !token(world_id)
            || eligible(w, actor, w.now).is_none()
        {
            return no("unavailable");
        }
        let tx = Transaction::new_unchecked(
            self.store.games_connection()?,
            TransactionBehavior::Immediate,
        )?;
        current(&tx, w)?;
        if let Some(seq) = w.games.receipt(&q) {
            let body: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |r| {
                    r.get(0)
                })?;
            let Event::GameV1 { record } = serde_json::from_str(&body)? else {
                anyhow::bail!("invalid game receipt")
            };
            if record.request != q {
                return no("request_conflict");
            }
            return Ok(
                json!({"accepted":true,"reason":"replayed","revision":w.journal_revision,
                "event_refs":[seq],"cost_minutes":0,"amount_minor":0,"original":record.result}),
            );
        }
        let result = match q.plan(w, w.now) {
            Ok(v) => v,
            Err(e) => return no(e),
        };
        let seq = w.journal_revision + 1;
        let answer = json!({"accepted":true,"reason":"applied","revision":seq,"event_refs":[seq],
            "amount_minor":result.amount_minor,"cost_minutes":result.cost_minutes,
            "verdict":result.verdict,"source_seq":result.source_seq});
        let ev = Event::GameV1 {
            record: Box::new(Record {
                payload_version: 1,
                request: q,
                result,
            }),
        };
        let at = w.now;
        ensure!(self.store.append(at, &ev)? == seq, "changed journal");
        tx.commit()?;
        self.world.apply(at, &ev);
        self.stats.events += 1;
        Ok(answer)
    }
}
