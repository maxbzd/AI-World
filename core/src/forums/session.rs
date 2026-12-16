//! Explicit trusted-host interface. Pass a fresh save identity for forks,
//! even when the seed and complete copied history are identical.
use super::*;
use crate::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    store::Store,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::path::Path;

#[derive(Debug, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: Option<&'static str>,
    pub event_ids: Vec<Id>,
    pub revision: Id,
    pub cost_minutes: u32,
    pub amount_minor: i64,
    pub replayed: bool,
}
impl Receipt {
    fn confirmed(record: &Record, revision: Id, replayed: bool) -> Self {
        Self {
            accepted: true,
            reason: None,
            event_ids: vec![record.seq()],
            revision,
            cost_minutes: record.cost_minutes,
            amount_minor: 0,
            replayed,
        }
    }
    fn denied(revision: Id, reason: &'static str) -> Self {
        Self {
            accepted: false,
            reason: Some(reason),
            event_ids: vec![],
            revision,
            cost_minutes: 0,
            amount_minor: 0,
            replayed: false,
        }
    }
}

pub struct Session {
    sim: Sim,
    world_id: String,
    revision: Id,
}
impl Session {
    /// The caller has to explicitly opt in. Normal Sim runs do not create
    /// forums. File selection, identity and mode never come from model data.
    pub fn open(path: &Path, pack: Pack, host_world_id: &str, enabled: bool) -> Result<Self> {
        ensure!(enabled, "forums_disabled");
        ensure!(token(host_world_id), "invalid_scope");
        let before = Store::open(path)?.forum_head()?;
        let sim = Sim::open_saved(
            path,
            pack,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        let session = Self {
            sim,
            world_id: host_world_id.into(),
            revision: before.0,
        };
        ensure!(before.1 == session.sim.world.now, "stale_revision");
        session.current()?;
        Ok(session)
    }
    pub fn revision(&self) -> Id {
        self.revision
    }
    pub fn now(&self) -> SimTime {
        self.sim.world.now
    }
    fn current(&self) -> Result<()> {
        ensure!(
            self.sim.store.forum_head()? == (self.revision, self.now()),
            "stale_revision"
        );
        Ok(())
    }
    pub(super) fn record(&self, seq: Id) -> Result<Box<Record>> {
        let Event::Forum { record } = self.sim.store.forum_event(seq)? else {
            anyhow::bail!("invalid_receipt")
        };
        ensure!(
            record.request.expected_revision.checked_add(1) == Some(seq),
            "invalid_receipt"
        );
        Ok(record)
    }
    pub fn view(&self, world_id: &str, viewer: Option<ResidentId>, query: Query) -> Result<Value> {
        self.current()?;
        let w = &self.sim.world;
        ensure!(
            world_id == self.world_id && viewer.is_none_or(|v| available(w, v, self.now())),
            UNAVAILABLE
        );
        let data = w.forums.view(self, viewer, query)?;
        self.current()?;
        Ok(
            json!({"world_id":world_id,"revision":self.revision,"at_minute":self.now().0,"data":data}),
        )
    }
    pub fn execute(&mut self, principal: ResidentId, r: Request) -> Result<Receipt> {
        self.current()?;
        let w = &self.sim.world;
        let at = self.now();
        if r.world_id != self.world_id || r.actor != principal || !available(w, principal, at) {
            return Ok(Receipt::denied(self.revision, UNAVAILABLE));
        }
        // A retry is a receipt lookup, not an old card or a new grant.
        if let Some(seq) = w
            .forums
            .receipts
            .get(&(r.world_id.clone(), r.request_id.clone()))
        {
            let rec = self.record(*seq)?;
            self.current()?;
            return Ok(if rec.request == r {
                Receipt::confirmed(&rec, self.revision, true)
            } else {
                Receipt::denied(self.revision, "request_conflict")
            });
        }
        let Ok(next) = self.revision.checked_add(1).ok_or(()) else {
            anyhow::bail!("revision_overflow")
        };
        let rec = match Record::make(w, &r, at, next) {
            Ok(record) => record,
            Err(reason) => return Ok(Receipt::denied(self.revision, reason)),
        };
        let receipt = Receipt::confirmed(&rec, next, false);
        let event = Event::Forum {
            record: Box::new(rec),
        };
        // Do not publish a new projection (or a successful response) on
        // interruption, stale writers or a failed SQLite commit.
        self.sim.store.forum_commit(self.revision, at, &event)?;
        self.sim.world.apply(at, &event);
        self.revision = next;
        Ok(receipt)
    }
}
