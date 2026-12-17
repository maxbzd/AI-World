use super::*;
use crate::sim::Sim;
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// World identity and actor come from the host, not the incoming request.
#[derive(Copy, Clone)]
pub enum Access<'a> {
    Disabled,
    Enabled {
        world_id: &'a str,
        actor: Option<u32>,
    },
}
#[derive(Debug, Serialize, PartialEq)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: &'static str,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
}

fn tip(c: &Connection) -> Result<(i64, i64)> {
    let (head, tail, clock): (i64, i64, String) = c.query_row(
        "SELECT seq,(SELECT MAX(seq) FROM events),value FROM sqlite_sequence,meta
        WHERE name='events' AND key='now'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
    )?;
    ensure!(head == tail, "incomplete journal");
    Ok((head, clock.parse()?))
}

impl Sim {
    pub fn press_snapshot(&self, access: Access<'_>, days: Option<u8>) -> Result<Snapshot> {
        let Access::Enabled { world_id, actor } = access else {
            anyhow::bail!("disabled")
        };
        let w = &self.world;
        ensure!(
            key(world_id) && actor.is_none_or(|a| participant(w, a, w.now)),
            "unavailable"
        );
        ensure!(
            tip(self.store.press_connection()?)? == (w.press.revision, w.now.0),
            "stale world"
        );
        self.store.press_unchanged()?;
        read::snapshot(w, world_id, actor, days)
    }
    /// A successful receipt names the single existing or newly committed event.
    /// Business refusals and persistence errors both return Err; neither is an ACK.
    pub fn press_command(&mut self, access: Access<'_>, request: Request) -> Result<Receipt> {
        let Access::Enabled { world_id, actor } = access else {
            anyhow::bail!("disabled")
        };
        ensure!(
            world_id == request.world_id && actor == Some(request.actor),
            "unavailable"
        );
        let w = &self.world;
        let tx = Transaction::new_unchecked(
            self.store.press_connection()?,
            TransactionBehavior::Immediate,
        )?;
        let (head, now) = tip(&tx)?;
        self.store.press_unchanged()?;
        ensure!((head, now) == (w.press.revision, w.now.0), "stale world");
        ensure!(
            self.store.meta_get("studio")?.as_deref() != Some("pending"),
            "pending roster"
        );
        if let Some(seq) = w.press.receipts.get(&request.request_id) {
            let raw: String = tx.query_row(
                "SELECT payload FROM events WHERE seq=? AND kind='press_v1'",
                [seq],
                |row| row.get(0),
            )?;
            let Event::PressV1 { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("invalid receipt")
            };
            ensure!(
                record.payload_version == 1 && record.request == request,
                "request conflict"
            );
            return Ok(Receipt {
                accepted: true,
                reason: "replayed",
                event_refs: vec![*seq],
                revision: head,
                cost_minutes: 0,
                amount_minor: 0,
            });
        }
        let seq = head
            .checked_add(1)
            .ok_or_else(|| anyhow::anyhow!("journal full"))?;
        let record = Record {
            payload_version: 1,
            request,
        };
        let t = w.now;
        record.validate(w, seq, t)?;
        let minutes = if matches!(record.request.action, Action::Publish { .. }) {
            EDIT_MINUTES
        } else {
            0
        };
        let ev = Event::PressV1 {
            record: Box::new(record),
        };
        ensure!(self.store.append(t, &ev)? == seq, "journal moved");
        tx.commit()?;
        self.world.apply(t, &ev);
        self.stats.events += 1;
        Ok(Receipt {
            accepted: true,
            reason: "applied",
            event_refs: vec![seq],
            revision: seq,
            cost_minutes: minutes,
            amount_minor: 0,
        })
    }
}
