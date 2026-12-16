//! The host supplies the active save and authenticated actor independently of
//! serialized input. Reading as observer never creates an action.
use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result as EngineResult, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

#[derive(Clone, Copy, Debug)]
pub enum Access<'a> {
    Disabled,
    Enabled {
        world_id: &'a str,
        actor: Option<u32>,
    },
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
    Conflict,
    InsufficientFunds,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_ids: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<ObjectRef>,
}

impl Outcome {
    fn reject(reason: Reason, revision: i64) -> Self {
        Self {
            accepted: false,
            reason,
            event_ids: vec![],
            revision,
            cost_minutes: 0,
            amount_minor: 0,
            result: None,
        }
    }

    /// A retried response refers to the original version and original charge,
    /// not a new payment or a guarantee the resource is still open.
    fn receipt(r: &Request, reason: Reason, revision: i64) -> Self {
        let seq = r.expected_revision + 1;
        let created = |kind, id, version| ObjectRef {
            kind,
            id,
            world_id: r.world_id.clone(),
            version: Some(version),
        };
        let result = match r.action {
            Action::PublishWork { .. } => created(Kind::App, WORK_BASE + seq as u64, 1),
            Action::CreateSite { .. } => created(Kind::Site, seq as u64, 1),
            _ => {
                let mut target = r.target.clone().expect("validated target");
                let version = target.version.expect("validated version") + 1;
                if matches!(r.action, Action::BindDomain { .. }) {
                    created(Kind::Domain, seq as u64, version)
                } else {
                    target.version = Some(version);
                    target
                }
            }
        };
        let amount_minor = if let Action::Buy { amount_minor, .. } = r.action {
            amount_minor
        } else {
            0
        };
        Self {
            accepted: true,
            reason,
            event_ids: vec![seq],
            revision,
            cost_minutes: 0,
            amount_minor,
            result: Some(result),
        }
    }
}

fn watermark(c: &Connection) -> EngineResult<(i64, i64)> {
    let (seq,high,now):(i64,i64,String)=c.query_row(
        "SELECT (SELECT MAX(seq) FROM events),seq,value FROM sqlite_sequence,meta WHERE name='events' AND key='now'",
        [],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    ensure!(seq == high, "registry: incomplete journal");
    Ok((seq, now.parse()?))
}

impl Sim {
    /// Invoke on an idle Sim. A failed commit never applies to the resident,
    /// a lost successful response is recovered by the request index on replay.
    pub fn registry_command(&mut self, access: Access<'_>, r: Request) -> EngineResult<Outcome> {
        let revision = self.world.journal_revision;
        let Access::Enabled { world_id, actor } = access else {
            return Ok(Outcome::reject(Reason::Disabled, revision));
        };
        if world_id != r.world_id || actor != Some(r.actor) {
            return Ok(Outcome::reject(Reason::Unavailable, revision));
        }
        let c = self.store.registry_connection()?;
        let tx = Transaction::new_unchecked(c, TransactionBehavior::Immediate)?;
        let at = self.world.now;
        let (seq, minute) = watermark(&tx)?;
        let refuse = |reason| Ok(Outcome::reject(reason, seq));
        if seq != revision || minute != at.0 {
            return refuse(Reason::Stale);
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return refuse(Reason::Unavailable);
        }
        if let Some(previous) = self.world.registry.repeated(&r) {
            let body: String = tx.query_row(
                "SELECT payload FROM events WHERE seq=?1",
                [previous],
                |row| row.get(0),
            )?;
            let Event::Registry { record } = serde_json::from_str(&body)? else {
                anyhow::bail!("registry: broken index")
            };
            return if record.request == r {
                Ok(Outcome::receipt(&r, Reason::Replayed, seq))
            } else {
                refuse(Reason::Conflict)
            };
        }
        let record = Record {
            payload_version: 1,
            request: r,
        };
        if let Err(reason) = record.plan(&self.world, at) {
            return refuse(reason);
        }
        let response = Outcome::receipt(&record.request, Reason::Applied, seq + 1);
        let event = Event::Registry {
            record: Box::new(record),
        };
        ensure!(
            self.store.append(at, &event)? == seq + 1,
            "registry: seq changed"
        );
        tx.commit()?;
        self.world.apply(at, &event);
        self.stats.events += 1;
        Ok(response)
    }

    /// Do not hand out a reusable read capability: validate the loaded revision
    /// for every request. External policy can further restrict these public rows.
    pub fn read_registry<T>(
        &self,
        access: Access<'_>,
        query: impl FnOnce(&Directory<'_>) -> T,
    ) -> EngineResult<T> {
        let Access::Enabled { world_id, actor } = access else {
            anyhow::bail!("registry disabled");
        };
        ensure!(token(world_id, false), "invalid world id");
        let c = self.store.registry_connection()?;
        ensure!(
            watermark(c)? == (self.world.journal_revision, self.world.now.0),
            "stale registry"
        );
        Ok(query(&Directory {
            world: &self.world,
            world_id,
            actor,
        }))
    }
}
