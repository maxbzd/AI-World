//! Child of store.rs: the connection stays private to Store. Do not commit
//! someone else's transaction, and never update the live fold before COMMIT.
use crate::{
    attention::{Command, Intent, Reason, Record, Reply, Use},
    events::Event,
    sim::Sim,
};
use anyhow::{Result, ensure};

impl Sim {
    /// Explicit opt-in, for a trusted world host on an owned Sim, never a
    /// viewer or a model tool. No clock advance and no external side effects.
    /// On any SQLite error reopen before retrying the exact same request.
    pub fn attend(&mut self, active_world: &str, req: Intent) -> Result<Reply> {
        let revision = self.world.attention.revision();
        if req.world_id != active_world {
            return Ok(Reply::zero(revision, Reason::WrongWorld));
        }
        ensure!(!self.store.in_tx.get(), "attention requires an idle Sim");
        self.store.begin()?;
        let result = self.stage_attention(active_world, req).and_then(|pair| {
            self.store.commit()?;
            Ok(pair)
        });
        let (reply, ev) = match result {
            Ok(value) => value,
            Err(err) => {
                self.store.rollback()?;
                return Err(err);
            }
        };
        if let Some(ev) = ev {
            self.world.apply(self.world.now, &ev);
            self.stats.events += 1;
        }
        Ok(reply)
    }

    fn stage_attention(&self, active_world: &str, req: Intent) -> Result<(Reply, Option<Event>)> {
        let now = self.world.now;
        let a = &self.world.attention;
        let (rev, mark): (i64, i64) = self.store.conn.query_row(
            "SELECT MAX(seq), (SELECT seq FROM sqlite_sequence WHERE name='events') FROM events",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )?;
        ensure!(rev == mark, "broken journal; reopen a verified copy");
        // The studio rewrites draft rows at confirmation; never insert a
        // request into them (doing so would also prevent launching).
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return Ok((Reply::zero(rev, Reason::Unavailable), None));
        }
        if rev != a.revision() || self.store.meta_get("now")?.as_deref() != Some(&now.0.to_string())
        {
            return Ok((Reply::zero(rev, Reason::Stale), None));
        }
        if let Some(seq) = a.prior(&req) {
            let raw: String = self.store.conn.query_row(
                "SELECT payload FROM events WHERE seq = ?1",
                [seq],
                |r| r.get(0),
            )?;
            let Event::Attention { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("attention: bad event reference");
            };
            if record.intent != req {
                return Ok((Reply::zero(rev, Reason::RequestConflict), None));
            }
            let mut reply = Reply::zero(rev, Reason::Replayed);
            reply.accepted = true;
            reply.event_refs.push(seq);
            return Ok((reply, None));
        }
        if let Err(reason) = self.world.attention_check(active_world, &req) {
            return Ok((Reply::zero(rev, reason), None));
        }
        let mut reply = Reply::zero(rev + 1, Reason::Updated);
        // Do not expose another resident's usage through a Share/Link receipt.
        if let Some(slot) = a
            .interrupted(now, &req)
            .filter(|s| s.resident_id == req.actor)
        {
            reply.released_minutes = slot.duration_minutes - (now.0 - slot.start_minute) as u16;
        }
        match req.command {
            Command::Use {
                activity: Use::Delivery,
                ..
            } => reply.reason = Reason::Delivered,
            Command::Use {
                duration_minutes, ..
            } => {
                reply.reason = Reason::Reserved;
                reply.cost_minutes = duration_minutes;
            }
            Command::Cancel { .. } => reply.reason = Reason::Released,
            _ => {}
        }
        let ev = Event::Attention {
            record: Box::new(Record::new(req)),
        };
        let seq = self.store.append(now, &ev)?;
        ensure!(seq == reply.revision, "attention: stale revision");
        reply.accepted = true;
        reply.event_refs.push(seq);
        Ok((reply, Some(ev)))
    }
}
