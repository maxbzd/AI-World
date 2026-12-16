//! Child of Store, so the SQLite connection never becomes a public API.
use crate::{
    events::Event,
    live::{Intent, Reason, Record, Reply, Scope},
    sim::Sim,
};
use anyhow::{Result, ensure};

impl Sim {
    /// Explicit opt-in for a trusted controller. Scope is bound by the host;
    /// rendering a page or resolving a model response cannot call this.
    /// On an I/O error reopen and retry with the identical envelope.
    pub fn live_submit(&mut self, scope: &Scope, intent: Intent) -> Result<Reply> {
        ensure!(!self.store.in_tx.get(), "live requires an idle world");
        self.store.begin()?;
        let result = self.stage_live(scope, intent).and_then(|pair| {
            self.store.commit()?;
            Ok(pair)
        });
        let (reply, event) = match result {
            Ok(v) => v,
            Err(err) => {
                self.store.rollback()?;
                return Err(err);
            }
        };
        if let Some(event) = event {
            self.world.apply(self.world.now, &event);
            self.stats.events += 1;
        }
        Ok(reply)
    }
    fn stage_live(&self, scope: &Scope, req: Intent) -> Result<(Reply, Option<Event>)> {
        let a = &self.world.live;
        let now = self.world.now;
        let (last, mark): (i64, i64) = self.store.conn.query_row(
            "SELECT MAX(seq),(SELECT seq FROM sqlite_sequence WHERE name='events') FROM events",
            [],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )?;
        ensure!(last == mark, "live: incomplete journal");
        let denied = |why| Ok((Reply::denied(last, why), None));
        if scope.world_id != req.world_id || scope.app_id != req.app_id || !a.permits(scope) {
            return denied(Reason::WrongWorld);
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return denied(Reason::NoAccess);
        }
        if a.revision() != last
            || self.store.meta_get("now")?.as_deref() != Some(&now.0.to_string())
        {
            return denied(Reason::Stale);
        }
        if let Some(seq) = a.prior(&req.request_id) {
            let data: String = self.store.conn.query_row(
                "SELECT payload FROM events WHERE seq=?1 AND kind='live'",
                [seq],
                |r| r.get(0),
            )?;
            let Event::Live { record } = serde_json::from_str(&data)? else {
                anyhow::bail!("live: invalid reference")
            };
            if record.intent != req {
                return denied(Reason::RequestConflict);
            }
            let mut reply = Reply::denied(last, Reason::Duplicate);
            reply.accepted = true;
            reply.event_refs.push(seq);
            return Ok((reply, None));
        }
        let (reason, cost_minutes) = match self.world.check_live(scope, now, &req) {
            Ok(x) => x,
            Err(why) => return denied(why),
        };
        let ev = Event::Live {
            record: Box::new(Record {
                payload_version: 1,
                intent: req,
            }),
        };
        let seq = self.store.append(now, &ev)?;
        ensure!(seq == last + 1, "live: revision mismatch");
        let reply = Reply {
            accepted: true,
            reason,
            revision: seq,
            event_refs: vec![seq],
            cost_minutes,
            amount_minor: 0,
        };
        Ok((reply, Some(ev)))
    }
}
