use super::*;
use crate::{sim::Sim, store::Store};
use rusqlite::params;

impl Store {
    fn current_product(&self, w: &World) -> Result<()> {
        let c = self.product_connection()?;
        let (seq, now): (i64, String) = c.query_row(
            "SELECT coalesce(max(seq),0),(SELECT value FROM meta WHERE key='now') FROM events",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )?;
        ensure!(
            seq as Id == w.founders.revision && now == w.now.0.to_string(),
            "reopen stale world"
        );
        Ok(())
    }
    fn same_product(&self, seq: Id, me: Rid, q: &Request) -> Result<Option<Receipt>> {
        let json: String = self.product_connection()?.query_row(
            "SELECT payload FROM events WHERE seq=?1",
            [seq as i64],
            |r| r.get(0),
        )?;
        if let Event::Product85 { record } = serde_json::from_str(&json)? {
            if record.actor == me && record.request == *q {
                return Ok(Some(record.receipt()));
            }
        }
        Ok(None)
    }
    fn insert_product(&self, t: SimTime, rev: Id, ev: &Event) -> Result<()> {
        let c = self.product_connection()?;
        let rev = i64::try_from(rev)?;
        let n=c.execute("INSERT INTO events(seq,t,kind,subject,payload)
 SELECT ?1,?2,?3,NULL,?4 WHERE ?5=(SELECT coalesce(max(seq),0) FROM events)
 AND ?6=(SELECT value FROM meta WHERE key='now') AND ?5=(SELECT seq FROM sqlite_sequence WHERE name='events')",
 params![rev+1,t.0,ev.kind(),serde_json::to_string(ev)?,rev,t.0.to_string()])?;
        ensure!(n == 1, "changed since validation");
        Ok(())
    }
}
impl Sim {
    pub fn configure_founders(&mut self, s: Option<(&str, Policy)>) -> Result<()> {
        if let Some((world, _)) = s {
            self.store.current_product(&self.world)?;
            ensure!(
                super::engine::valid_key(world)
                    && self
                        .world
                        .founders
                        .world_id
                        .as_deref()
                        .is_none_or(|id| world == id),
                "different world"
            );
        }
        self.product_mode = s.map(|(id, p)| (id.to_owned(), p));
        Ok(())
    }
    fn check_snapshot(&self, world_id: &str) -> Result<()> {
        ensure!(
            self.product_mode
                .as_ref()
                .is_some_and(|(id, _)| id == world_id),
            "off or wrong world"
        );
        self.store.current_product(&self.world)
    }
    pub fn checked_product(
        &self,
        world_id: &str,
        viewer: Option<Rid>,
        app: Id,
    ) -> Result<Option<View>> {
        self.check_snapshot(world_id)?;
        Ok(self.world.product_view(app, viewer))
    }
    /// Quote a fresh intent. Neither the journal nor the resident's activity
    /// changes. The actor must still submit the request to obtain an event ID.
    pub fn preview_product(&self, principal: Rid, q: &Request) -> Result<Receipt> {
        self.check_snapshot(&q.world_id)?;
        let p = self.world.prepare_product(self.world.now, principal, q)?;
        Ok(Receipt {
            accepted: true,
            reason: None,
            revision: self.world.founders.revision,
            event_ids: vec![],
            cost_minutes: p.record.cost_minutes,
            amount_minor: p.record.amount_minor,
        })
    }
    /// Trusted host supplies the resident independently of the body; never let
    /// a request carry its own authority. Errors indicate a stale session or I/O.
    pub fn product_change(&mut self, principal: Rid, request: Request) -> Result<Receipt> {
        self.check_snapshot(&request.world_id)?;
        let w = &self.world;
        let deny = |reason: String| Receipt {
            accepted: false,
            reason: Some(reason),
            revision: w.founders.revision,
            event_ids: vec![],
            cost_minutes: 0,
            amount_minor: 0,
        };
        if let Some(&seq) = w.founders.used.get(&request.request_id) {
            return Ok(self
                .store
                .same_product(seq, principal, &request)?
                .unwrap_or_else(|| deny("request_id conflict".into())));
        }
        let p = match w.prepare_product(w.now, principal, &request) {
            Ok(v) => v,
            Err(e) => return Ok(deny(e.to_string())),
        };
        let receipt = p.record.receipt();
        let event = Event::Product85 {
            record: Box::new(p.record),
        };
        self.store
            .insert_product(w.now, w.founders.revision, &event)?;
        self.world.apply(self.world.now, &event);
        if let Some(b) = p.appointment {
            self.schedule_product(&b)
        }
        Ok(receipt)
    }
    /// Only in the scheduler transaction. Development replaces a routine,
    /// small operations consume slack before it. Never a direct instruction.
    pub(crate) fn product_week(&mut self, actor: Rid, t: SimTime) -> Result<i64> {
        let Some((world, policy)) = &self.product_mode else {
            return Ok(0);
        };
        if *policy == Policy::Manual || !available(&self.world, actor, t) {
            return Ok(0);
        }
        let Some((id, command)) = self.world.product_choice(actor, t, *policy) else {
            return Ok(0);
        };
        let q = Request {
            world_id: world.clone(),
            request_id: format!("auto85:{actor}:{}", t.0),
            target_kind: if matches!(command, Command::Defer { .. }) {
                "resident"
            } else {
                "app"
            }
            .into(),
            target_id: id,
            expected_revision: self.world.founders.revision,
            actor_account_id: None,
            command,
        };
        let p = self.world.prepare_product(t, actor, &q)?;
        let cost = i64::from(p.record.cost_minutes);
        // A routine at t is a forecast; actual plans can still change it.
        // Never displace a forecast rest or date with a development task.
        if cost > 10
            && matches!(
                life::habit(&self.world, &self.world.residents[&actor], t)
                    .activity
                    .as_str(),
                "sleep" | "invite"
            )
        {
            return Ok(0);
        }
        let event = Event::Product85 {
            record: Box::new(p.record),
        };
        let seq = self.store.append(t, &event)?;
        ensure!(
            seq as u64 == self.world.founders.revision + 1,
            "stale scheduler"
        );
        self.world.apply(t, &event);
        if let Some(b) = p.appointment {
            self.schedule_product(&b)
        }
        self.stats.events += 1;
        self.stats.actions_ok += 1;
        Ok(cost)
    }
}
