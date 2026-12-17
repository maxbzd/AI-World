//! One R6 transaction per local command. Replay the current snapshot before
//! authorization so delayed requests cannot borrow an earlier roster or role.
use super::*;
use crate::{events::Event, pack::Pack, store::Store};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: &'static str,
    pub event_ids: Vec<Seq>,
    pub revision: Seq,
    pub replayed: bool,
    pub cost_minutes: i64,
    pub amount_minor: i64,
}
impl Receipt {
    fn refuse(revision: Seq, reason: &'static str) -> Self {
        Self {
            accepted: false,
            reason,
            event_ids: vec![],
            revision,
            replayed: false,
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
    fn acknowledged(seq: Seq, revision: Seq, cost: i64, replayed: bool) -> Self {
        Self {
            accepted: true,
            reason: if replayed {
                "already_recorded"
            } else {
                "applied"
            },
            event_ids: vec![seq],
            revision,
            replayed,
            cost_minutes: cost,
            amount_minor: 0,
        }
    }
}

/// Trusted, local save owner. A host must pick the principal independently
/// of the JSON. The file locator separates copied saves; it is not a login.
pub struct Host {
    path: PathBuf,
    key: String,
    pack_hash: u64,
}
fn locator(path: &Path) -> Result<String> {
    let birth = path.metadata()?.created()?;
    Ok(format!(
        "mod166-{:016x}",
        crate::rng::fnv1a(format!("{path:?}:{birth:?}").as_bytes())
    ))
}

impl Host {
    pub fn open(path: &Path, pack: &Pack, enabled: bool) -> Result<Self> {
        ensure!(enabled, "moderation_disabled");
        let path = path.canonicalize()?;
        Ok(Self {
            key: locator(&path)?,
            path,
            pack_hash: pack.hash,
        })
    }
    /// The transaction closes on drop for reads/refusals. A competing write
    /// after this snapshot causes a SQLite conflict rather than a stale commit.
    fn snapshot(&self) -> Result<(Store, World, Seq)> {
        ensure!(locator(&self.path)? == self.key, "stale_world");
        let store = Store::open(&self.path)?;
        store.begin()?;
        ensure!(
            store.meta_get("studio")?.as_deref() != Some("pending"),
            "studio_pending"
        );
        let mut replay = store.saved_replay()?;
        let mut w = World::default();
        let mut last = 0;
        store.visit_events(|seq, t, event| {
            if let Event::WorldCreated { pack_hash, .. } = &event {
                ensure!(*pack_hash == self.pack_hash, "wrong_pack");
            }
            replay.apply(&mut w, seq, t, &event)?;
            last = seq;
            Ok(())
        })?;
        replay.finish(&mut w)?;
        ensure!(locator(&self.path)? == self.key, "stale_world");
        Ok((store, w, last))
    }
    // Truncating/copying over a path need not change its creation time.
    // Also bind the request to this simulation, not only the filesystem.
    fn scope(&self, w: &World) -> String {
        let anchor = format!("{}:{}:{}", w.seed, w.start.0, self.pack_hash);
        format!("{}-{:016x}", self.key, crate::rng::fnv1a(anchor.as_bytes()))
    }
    pub fn status(&self) -> Result<Value> {
        let (_store, w, revision) = self.snapshot()?;
        Ok(
            json!({"simulation":"AI World","world_id":self.scope(&w),"revision":revision,"at_minute":w.now.0}),
        )
    }
    pub fn read(&self, world_id: &str, viewer: Member, query: View) -> Result<Value> {
        let (_store, w, revision) = self.snapshot()?;
        ensure!(self.scope(&w) == world_id, DENY);
        let data = w
            .moderation
            .view(&w, viewer, query)
            .map_err(anyhow::Error::msg)?;
        Ok(json!({"world_id":self.scope(&w),"revision":revision,"at_minute":w.now.0,"data":data}))
    }
    pub fn execute(&self, principal: Member, r: &Request) -> Result<Receipt> {
        let (store, w, last) = self.snapshot()?;
        if r.actor != principal || r.world_id != self.scope(&w) || !adult(&w, principal, w.now) {
            return Ok(Receipt::refuse(last, DENY));
        }
        if let Some((seq, submitted)) = w
            .moderation
            .receipts
            .get(&(r.world_id.clone(), r.request_id.clone()))
        {
            if submitted.actor != principal {
                return Ok(Receipt::refuse(last, DENY));
            }
            return Ok(if submitted == r {
                // A receipt carries no original text or current grant.
                Receipt::acknowledged(*seq, last, 0, true)
            } else {
                Receipt::refuse(last, "request_conflict")
            });
        }
        let seq = last
            .checked_add(1)
            .ok_or_else(|| anyhow::anyhow!("invalid_revision"))?;
        let record = match Record::make(&w, seq, w.now, r) {
            Ok(v) => v,
            Err(reason) => return Ok(Receipt::refuse(last, reason)),
        };
        let cost = record.cost_minutes;
        let event = Event::Moderation {
            record: Box::new(record),
        };
        ensure!(store.append(w.now, &event)? == seq, "conflict");
        ensure!(locator(&self.path)? == self.key, "stale_world");
        store.commit()?;
        Ok(Receipt::acknowledged(seq, seq, cost, false))
    }
}
