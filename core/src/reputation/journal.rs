use super::*;
use crate::{
    events::Event,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
    store::Store,
};
use anyhow::{Result, ensure};
use rusqlite::{Connection, OptionalExtension, Transaction, TransactionBehavior};

/// Assigned by the local host, never by request JSON. A different save must
/// have a different host ID even if its seed, people and event numbers match.
#[derive(Clone, Copy)]
pub enum Access<'a> {
    Off,
    Observe {
        world_id: &'a str,
    },
    God {
        world_id: &'a str,
        actor: ResidentId,
    },
}
impl<'a> Access<'a> {
    pub(super) fn session(self, w: &World) -> Result<(&'a str, Option<u32>), Reason> {
        let (id, who) = match self {
            Access::Off => return Err(Reason::Disabled),
            Access::Observe { world_id } => (world_id, None),
            Access::God {
                world_id,
                actor: id,
            } if actor(w, id, w.now) => (world_id, Some(id)),
            _ => return Err(Reason::Unavailable),
        };
        if !w.reputation.belongs(id) {
            return Err(Reason::Unavailable);
        }
        Ok((id, who))
    }
}
#[derive(Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub amount_minor: i64,
    pub cost_minutes: u16,
}
impl Outcome {
    fn new(reason: Reason, revision: i64, event: Option<i64>) -> Self {
        Self {
            accepted: event.is_some(),
            reason,
            revision,
            event_refs: event.into_iter().collect(),
            amount_minor: 0,
            cost_minutes: 0,
        }
    }
}
#[derive(Debug, Serialize)]
pub struct DirectSale {
    pub purchase: Purchase,
    pub seller: BusinessId,
    pub product: u32,
    pub received_minute: i64,
    pub review: Option<i64>,
}
#[derive(Debug, Serialize)]
pub struct Sales {
    pub items: Vec<DirectSale>,
    pub before: Option<i64>,
}

fn stamp(db: &Connection) -> Result<(i64, i64)> {
    let (seq, last, minute, studio): (i64, i64, String, Option<String>) = db.query_row(
        "SELECT seq,(SELECT MAX(seq) FROM events),value,(SELECT value FROM meta WHERE key='studio')
         FROM sqlite_sequence,meta WHERE name='events' AND key='now'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
    )?;
    ensure!(
        seq == last && studio.as_deref() != Some("pending"),
        "incomplete world"
    );
    Ok((seq, minute.parse()?))
}

impl Book {
    pub(crate) fn verify(&self, store: &Store) -> Result<()> {
        let saved = store.meta_get(SEAL)?;
        let expected = self.world_id.as_ref().map(|_| self.seal.to_string());
        ensure!(saved == expected, "missing or corrupt review metadata");
        Ok(())
    }
    fn verify_live(&self, store: &Store) -> Result<()> {
        self.verify(store)?;
        let mut st = store.reputation_db().prepare(
            "SELECT seq,t,subject,payload FROM events WHERE kind='reputation' ORDER BY seq",
        )?;
        let mut rows = st.query([])?;
        let mut seal = 0;
        while let Some(row) = rows.next()? {
            let seq: i64 = row.get(0)?;
            let Event::Reputation { record } = serde_json::from_str(row.get_ref(3)?.as_str()?)?
            else {
                anyhow::bail!("wrong review index");
            };
            ensure!(
                row.get::<_, Option<u32>>(2)?.is_none()
                    && record.command.expected_revision == seq - 1
                    && record.command.expected_minute == row.get::<_, i64>(1)?,
                "invalid review index"
            );
            seal = mix(seal, record.fingerprint());
        }
        ensure!(seal == self.seal, "review history changed; reopen the save");
        Ok(())
    }
}

fn row(db: &Connection, seq: i64, kind: &str) -> Result<Option<(i64, Option<u32>, String)>> {
    Ok(db
        .query_row(
            "SELECT t,subject,payload FROM events WHERE seq=?1 AND kind=?2",
            (seq, kind),
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
        )
        .optional()?)
}

/// Keep only the purchase facts needed by the review. Never copy the buyer's
/// address, free text, contact details or the serialized terms into a review.
fn direct(
    w: &World,
    pack: &Pack,
    p: Purchase,
    minute: i64,
    subject: Option<u32>,
    raw: &str,
) -> Result<Option<Proof>> {
    let Purchase::Direct { seq, action } = p else {
        return Ok(None);
    };
    let Event::ActionResolved { id, actions, .. } = serde_json::from_str(raw)? else {
        return Ok(None);
    };
    let Some(a) = actions.get(action as usize).filter(|a| a.ok) else {
        return Ok(None);
    };
    let Primitive::Buy { seller, .. } = a.primitive else {
        return Ok(None);
    };
    let Some(price) = a.price.as_ref().filter(|price| price.minor > 0) else {
        return Ok(None);
    };
    let mut payments = a.effects.iter().filter_map(|(who, d)| match d {
        Delta::Cash { amount } => Some((*who, *amount)),
        _ => None,
    });
    let mut sales = a.effects.iter().filter_map(|(who, d)| match d {
        Delta::Sale {
            business,
            amount_minor,
        } => Some((*who, *business, *amount_minor)),
        _ => None,
    });
    let Some((customer, business, n)) = sales.next() else {
        return Ok(None);
    };
    if subject != Some(id)
        || customer != id
        || n != price.minor
        || seller.is_some_and(|s| s != business)
        || sales.next().is_some()
        || payments.next() != Some((id, -n))
        || payments.next().is_some()
    {
        return Ok(None);
    }
    // Judge records the resolved category, not a product ID. No guess if
    // several products at this seller match that category.
    let Some(b) = w.businesses.get(&business) else {
        return Ok(None);
    };
    let Some(leaf) = pack.classify(&price.category.replace('_', " ")) else {
        return Ok(None);
    };
    let mut matches = b.products.iter().filter(|x| x.category == leaf.id);
    let Some(product) = matches.next() else {
        return Ok(None);
    };
    if matches.next().is_some() {
        return Ok(None);
    }
    Ok(Some(Proof {
        purchase: p,
        buyer: id,
        seller: business,
        product: product.id,
        received_minute: minute,
        payment_seq: seq,
        received_seq: seq,
        fingerprint: fnv1a(raw.as_bytes()),
    }))
}

// A typed host controls access; the actual journal must also back the
// participant, item, transfer and handover. These are the pinned v1 fields,
// not a match against an address or a human-readable description.
fn order_hash(db: &Connection, proof: Proof, world: &str) -> Result<Option<u64>> {
    let Purchase::Order { order_id } = proof.purchase else {
        return Ok(None);
    };
    let mut gross = 0;
    let mut last = 0;
    let mut hash = 0;
    for (seq, kind) in proof
        .sources()
        .into_iter()
        .zip(["checkout", "payment", "delivery"])
    {
        let Some((t, subject, data)) = row(db, seq, kind)? else {
            return Ok(None);
        };
        if subject.is_some()
            || t < 0
            || t > proof.received_minute
            || (kind == "delivery" && t != proof.received_minute)
        {
            return Ok(None);
        }
        let ev: serde_json::Value = serde_json::from_str(&data)?;
        let r = &ev["record"];
        let c = &r["command"];
        if t < last
            || ev["type"] != kind
            || r["payload_version"] != 1
            || c["actor"] != proof.buyer
            || c["world_id"] != world
            || c["expected_revision"] != seq - 1
            || c["expected_minute"] != t
        {
            return Ok(None);
        }
        last = t;
        let valid = match kind {
            "checkout" => {
                let q = &c["action"]["quote"];
                gross = q["total_minor"].as_i64().unwrap_or(0);
                c["action"]["kind"] == "reserve"
                    && q["world_id"] == world
                    && q["buyer"] == proof.buyer
                    && q["seller"] == proof.seller
                    && q["owner"] != proof.buyer
                    && q["currency"] == "UAH"
                    && (1..=MAX).contains(&gross)
                    && q["items"].as_array().is_some_and(|a| {
                        a.len() == 1 && a[0]["product_id"] == proof.product && a[0]["quantity"] == 1
                    })
            }
            "payment" => {
                let terms = &c["terms"];
                let basis = &terms["basis_ref"];
                c["kind"] == "pay"
                    && r["status"] == "settled"
                    && r["transaction_id"] == seq
                    && terms["payer"]["resident"] == proof.buyer
                    && terms["recipient"]["business"] == proof.seller
                    && terms["currency"] == "UAH"
                    && terms["amount_minor"] == gross
                    && basis["kind"] == "order"
                    && basis["id"] == order_id
                    && basis["world_id"] == world
                    && basis["version"] == 1
            }
            "delivery" => {
                c["order_id"] == order_id
                    && c["action"] == "receive"
                    && r["source_refs"][0] == order_id
                    && r["source_refs"][1] == proof.payment_seq
            }
            _ => false,
        };
        if !valid {
            return Ok(None);
        }
        hash = mix(hash, mix(t as u64, fnv1a(data.as_bytes())));
    }
    Ok(Some(hash))
}

impl Proof {
    /// Validate immutable source rows at replay and on reads. Additional
    /// fields such as the current refund are *not* frozen at posting time.
    pub(super) fn intact(&self, db: &Connection, world: &str) -> Result<bool> {
        match self.purchase {
            Purchase::Direct { seq, .. } => Ok(row(db, seq, "action_resolved")?.is_some_and(
                |(t, who, raw)| {
                    t == self.received_minute
                        && who == Some(self.buyer)
                        && fnv1a(raw.as_bytes()) == self.fingerprint
                },
            )),
            Purchase::Order { .. } => Ok(order_hash(db, *self, world)? == Some(self.fingerprint)),
        }
    }
}

impl Record {
    pub(crate) fn check_sources(&self, store: &Store) -> Result<()> {
        ensure!(
            self.proof
                .intact(store.reputation_db(), &self.command.world_id)?,
            "review source changed"
        );
        Ok(())
    }
}

impl Sim {
    pub(super) fn review_snapshot(&self) -> Result<Transaction<'_>> {
        let tx =
            Transaction::new_unchecked(self.store.reputation_db(), TransactionBehavior::Deferred)?;
        let w = &self.world;
        ensure!(
            stamp(&tx)? == (w.journal_revision, w.now.0) && w.reputation.last_minute <= w.now.0,
            "stale review world"
        );
        w.reputation.verify_live(&self.store)?;
        Ok(tx)
    }

    /// Private, paged by the last 32 purchase candidate events. A single
    /// ActionResolved may contain more than one Buy; preserve its ordinal.
    pub fn review_sales(&self, access: Access<'_>, before: Option<i64>) -> Result<Option<Sales>> {
        let w = &self.world;
        let Ok((_, Some(id))) = access.session(w) else {
            return Ok(None);
        };
        let tx = self.review_snapshot()?;
        let mut st = tx.prepare(
            "SELECT seq,t,payload FROM events WHERE subject=?1 AND kind='action_resolved'
            AND seq<?2 AND t<=?3 ORDER BY seq DESC LIMIT 33",
        )?;
        let mut rows = st.query((id, before.unwrap_or(i64::MAX), w.now.0))?;
        let mut items = vec![];
        let mut prev = None;
        let mut n = 0;
        while let Some(r) = rows.next()? {
            if n == 32 {
                return Ok(Some(Sales {
                    items,
                    before: prev,
                }));
            }
            let seq = r.get(0)?;
            let t = r.get(1)?;
            let raw = r.get_ref(2)?.as_str()?;
            prev = Some(seq);
            n += 1;
            let Event::ActionResolved { actions, .. } = serde_json::from_str(raw)? else {
                anyhow::bail!("wrong action index")
            };
            for (idx, a) in actions.iter().enumerate() {
                if !matches!(a.primitive, Primitive::Buy { .. }) || !a.ok {
                    continue;
                }
                let purchase = Purchase::Direct {
                    seq,
                    action: idx.try_into()?,
                };
                if let Some(x) = direct(w, &self.pack, purchase, t, Some(id), raw)?
                    && x.valid(w, w.now)
                    && w.businesses[&x.seller].owner != id
                {
                    items.push(DirectSale {
                        purchase,
                        seller: x.seller,
                        product: x.product,
                        received_minute: t,
                        review: w.reputation.lookup(purchase),
                    });
                }
            }
        }
        Ok(Some(Sales {
            items,
            before: None,
        }))
    }

    pub(super) fn proof_for(
        &self,
        world: &str,
        p: Purchase,
        orders: Option<&dyn Orders>,
    ) -> Result<Option<(Proof, Option<Refund>)>> {
        let w = &self.world;
        let db = self.store.reputation_db();
        match p {
            Purchase::Direct { seq, .. } => {
                let Some((minute, subject, raw)) = row(db, seq, "action_resolved")? else {
                    return Ok(None);
                };
                Ok(direct(w, &self.pack, p, minute, subject, &raw)?.map(|x| (x, None)))
            }
            Purchase::Order { order_id } => {
                let Some(o) = orders.and_then(|src| src.received(w, world, order_id, w.now)) else {
                    return Ok(None);
                };
                let mut proof = Proof {
                    purchase: p,
                    buyer: o.buyer,
                    seller: o.seller,
                    product: o.product,
                    payment_seq: o.payment_seq,
                    received_seq: o.received_seq,
                    received_minute: o.received_minute,
                    fingerprint: 0,
                };
                if !proof.valid(w, w.now) {
                    return Ok(None);
                }
                let Some(hash) = order_hash(db, proof, world)? else {
                    return Ok(None);
                };
                proof.fingerprint = hash;
                if let Some(f) = o.refund {
                    let Some((t, subject, raw)) = row(db, f.payment_seq, "payment")? else {
                        return Ok(None);
                    };
                    let ev: serde_json::Value = serde_json::from_str(&raw)?;
                    let rec = &ev["record"];
                    let command = &rec["command"];
                    let status = if f.full {
                        "refunded"
                    } else {
                        "partially_refunded"
                    };
                    if ev["type"] != "payment"
                        || rec["payload_version"] != 1
                        || command["world_id"] != world
                        || command["kind"]["refund"]["transaction_id"] != proof.payment_seq
                        || rec["transaction_id"] != proof.payment_seq
                        || rec["status"] != status
                        || command["terms"]["basis_ref"]["id"] != order_id
                        || f.payment_seq <= o.received_seq
                        || f.payment_seq > w.journal_revision
                        || subject.is_some()
                        || t < o.received_minute
                        || t > w.now.0
                    {
                        return Ok(None);
                    }
                }
                Ok(Some((proof, o.refund)))
            }
        }
    }

    /// Explicit host intervention only. No implicit charge, sale, refund, time
    /// advance or device reservation. The source never comes from JSON.
    pub fn review_command(
        &mut self,
        access: Access<'_>,
        orders: Option<&dyn Orders>,
        c: Command,
    ) -> Result<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let reject = |r| Ok(Outcome::new(r, rev, None));
        let (world, who) = match access.session(w) {
            Ok((id, Some(actor))) => (id, actor),
            Ok(_) => return reject(Reason::Unavailable),
            Err(r) => return reject(r),
        };
        if world != c.world_id || who != c.actor || self.pack.world.currency != "UAH" {
            return reject(Reason::Unavailable);
        }
        if !token(&c.request_id) {
            return reject(Reason::Invalid);
        }
        let tx =
            Transaction::new_unchecked(self.store.reputation_db(), TransactionBehavior::Immediate)?;
        let (tip, minute) = stamp(&tx)?;
        if (rev, w.now.0) != (tip, minute) {
            return Ok(Outcome::new(Reason::Stale, tip, None));
        }
        let book = &w.reputation;
        book.verify_live(&self.store)?;
        if let Some(seq) = book.receipt(&c) {
            let Some((_, _, raw)) = row(&tx, seq, "reputation")? else {
                anyhow::bail!("missing review")
            };
            let Event::Reputation { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("wrong review")
            };
            record.check_sources(&self.store)?;
            if record.command != c {
                return reject(Reason::Conflict);
            }
            return Ok(Outcome::new(Reason::Replayed, rev, Some(seq)));
        }
        if (c.expected_revision, c.expected_minute) != (tip, minute) {
            return reject(Reason::Stale);
        }
        let proof = match c.action {
            Action::Publish { purchase, .. } => {
                let Some((proof, _)) = self.proof_for(world, purchase, orders)? else {
                    return reject(Reason::Unavailable);
                };
                // A foreign receipt and an unknown one must look the same,
                // including purchases whose action time is still ahead.
                if proof.buyer != who {
                    return reject(Reason::Unavailable);
                }
                proof
            }
            other => {
                let Some(e) = book.entry(other) else {
                    return reject(Reason::Unavailable);
                };
                ensure!(e.proof.intact(&tx, world)?, "review source changed");
                // Withdrawal remains possible even if a shop closes or its host is offline.
                if !matches!(other, Action::Withdraw { .. })
                    && matches!(e.proof.purchase, Purchase::Order { .. })
                    && self
                        .proof_for(world, e.proof.purchase, orders)?
                        .map(|x| x.0)
                        != Some(e.proof)
                {
                    return reject(Reason::Unavailable);
                }
                e.proof
            }
        };
        let record = Record {
            payload_version: 1,
            proof,
            source_refs: Record::refs(proof, c.action),
            command: c,
        };
        if let Err(reason) = record.validate(w, rev + 1, w.now) {
            return reject(reason);
        }
        let seal = mix(book.seal, record.fingerprint());
        let event = Event::Reputation {
            record: Box::new(record),
        };
        let at = w.now;
        let seq = self.store.append(at, &event)?;
        ensure!(seq == rev + 1, "unexpected review sequence");
        self.store.meta_set(SEAL, &seal.to_string())?;
        tx.commit()?;
        self.world.apply(at, &event);
        self.stats.events += 1;
        Ok(Outcome::new(Reason::Applied, seq, Some(seq)))
    }
}
