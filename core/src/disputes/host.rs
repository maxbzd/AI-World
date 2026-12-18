//! Local owner's session. A command cannot choose its own principal or active save.
use super::*;
use crate::{pack::Pack, store::Store};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

pub struct Host {
    path: PathBuf,
    pack: u64,
}
impl Host {
    pub fn open(path: &Path, pack: &Pack) -> Result<Self> {
        Ok(Self {
            path: path.canonicalize()?,
            pack: pack.hash,
        })
    }
    fn snapshot(&self) -> Result<(Store, World, String)> {
        let birth = self.path.metadata()?.created()?;
        let db = Store::open(&self.path)?;
        db.begin()?;
        ensure!(
            db.meta_get("studio")?.as_deref() != Some("pending"),
            "studio_pending"
        );
        let mut w = World::default();
        let mut check = db.saved_replay()?;
        let mut anchor = 0;
        db.visit_events(|seq, at, e| {
            if let Event::WorldCreated {
                seed, pack_hash, ..
            } = &e
            {
                ensure!(*pack_hash == self.pack, "wrong_pack");
                anchor = *seed;
            }
            check.apply(&mut w, seq, at, &e)
        })?;
        check.finish(&mut w)?;
        ensure!(self.path.metadata()?.created()? == birth, "stale_world");
        let id = format!(
            "{:016x}{:016x}",
            crate::rng::fnv1a(format!("{:?}:{birth:?}", self.path).as_bytes()),
            crate::rng::mix(anchor, self.pack)
        );
        Ok((db, w, id))
    }
    pub fn status(&self) -> Result<Value> {
        let (_, w, key) = self.snapshot()?;
        Ok(json!({"world":key,"revision":w.disputes.revision,"minute":w.now.0,"simulation":true}))
    }
    /// Private owner inspection, not an HTTP API. No contact or private-group fields.
    pub fn purchases(&self, actor: Id) -> Result<Value> {
        let (_, w, key) = self.snapshot()?;
        ensure!(eligible(&w, actor, w.now), "unavailable");
        Ok(
            json!({"world":key,"revision":w.disputes.revision,"sales":w.disputes.sales_for(actor).filter(|(_,s)|s.at<=w.now).map(|(p,s)|json!({"purchase":p,"business":s.seller,"amount_minor":s.charge})).collect::<Vec<_>>()}),
        )
    }
    pub fn view(&self, case: Seq) -> Result<Value> {
        let (_, w, _) = self.snapshot()?;
        let c = w.disputes.case(case)?;
        let s = w.disputes.sales[&c.p];
        Ok(
            json!({"simulation":true,"claim":"buyer_reports_charge_above_personal_threshold","primary_rumor_sources":1,"independent_experiences":c.witness.len(),"finding":if !c.checked{"not_checked"}else if s.charge>c.limit{"charge_above_stated_threshold"}else{"claim_refuted_by_receipt"},"guilt":"not_adjudicated","compensated":c.paid,
 "notices":c.notices.iter().map(|(seq,n)|json!({"seq":seq,"kind":format!("{n:?}")})).collect::<Vec<_>>()}),
        )
    }
    pub fn submit(&self, enabled: bool, actor: Id, r: &Request) -> Result<Value> {
        ensure!(enabled, "disabled");
        let (db, w, key) = self.snapshot()?;
        ensure!(
            key == r.world && actor == r.actor && eligible(&w, actor, w.now),
            "unavailable"
        );
        if let Some((seq, old)) = w.disputes.receipts.get(&(key, r.nonce)) {
            ensure!(old == r, "request_conflict");
            return Ok(json!({"seq":seq,"replayed":true,"new_paid_minor":0}));
        }
        let record = Book::generate(&w, w.now, r)?;
        let paid = record.paid;
        let seq = db.append(
            w.now,
            &Event::Dispute {
                record: Box::new(record),
            },
        )?;
        ensure!(seq == r.revision + 1, "stale_revision");
        db.commit()?;
        Ok(json!({"seq":seq,"replayed":false,"new_paid_minor":paid}))
    }
}
