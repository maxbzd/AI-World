//! Owner-driven disputes about observable shop charges in fictional R6.
//! A price threshold supplied by a buyer is not a promise or a finding of guilt.
use crate::{
    events::Event,
    model::{Delta, Primitive, ResolvedAction},
    time::SimTime,
    world::World,
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap as Map, BTreeSet as Set};
mod host;
pub use host::Host;

type Id = u32;
type Seq = i64;
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Purchase {
    pub seq: Seq,
    pub action: u16,
    /// Hex on the wire: a JS or JSON client must not round 64-bit fingerprints.
    #[serde(with = "hex_stamp")]
    pub stamp: u64,
}
mod hex_stamp {
    use serde::{Deserialize, Deserializer, Serializer, de::Error};
    pub fn serialize<S: Serializer>(v: &u64, s: S) -> Result<S::Ok, S::Error> {
        s.serialize_str(&format!("{v:016x}"))
    }
    pub fn deserialize<'de, D: Deserializer<'de>>(d: D) -> Result<u64, D::Error> {
        let v = String::deserialize(d)?;
        if v.len() != 16
            || !v
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return Err(D::Error::custom("invalid receipt fingerprint"));
        }
        u64::from_str_radix(&v, 16).map_err(D::Error::custom)
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Claim {
        purchase: Purchase,
        threshold_minor: i64,
    },
    Share {
        case: Seq,
        source: Seq,
    },
    Witness {
        case: Seq,
        own: Purchase,
    },
    Check {
        case: Seq,
    },
    Read {
        case: Seq,
        source: Seq,
    },
    Compensate {
        case: Seq,
    },
    Decline {
        case: Seq,
    },
    Close {
        case: Seq,
    },
}
impl Op {
    fn case(&self) -> Option<Seq> {
        match self {
            Self::Claim { .. } => None,
            Self::Share { case, .. }
            | Self::Witness { case, .. }
            | Self::Read { case, .. }
            | Self::Check { case }
            | Self::Compensate { case }
            | Self::Decline { case }
            | Self::Close { case } => Some(*case),
        }
    }
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world: String,
    pub nonce: u64,
    pub revision: Seq,
    pub minute: i64,
    pub actor: Id,
    pub action: Op,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub request: Request,
    pub evidence: u64,
    pub credit_change: i16,
    pub paid: i64,
}
#[derive(Debug, Clone, Copy)]
pub struct Sale {
    at: SimTime,
    pub buyer: Id,
    pub seller: Id,
    pub owner: Id,
    pub charge: i64,
    stamp: u64,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Notice {
    Rumor,
    Experience,
    Verified,
    Restored,
}
#[derive(Debug, Clone)]
struct Case {
    p: Purchase,
    owner: Id,
    buyer: Id,
    limit: i64,
    checked: bool,
    paid: bool,
    closed: bool,
    notices: Map<Seq, Notice>,
    speakers: Map<Seq, Id>,
    witness: Set<Id>,
    shared: Set<Id>,
    seen: Set<(Id, Seq)>,
    declined: Set<Id>,
    // Each source family can contribute at most once per reader, including through copies.
    experiences: Set<Id>,
    verified: Set<Id>,
    restored: Set<Id>,
}

#[derive(Debug, Default, Clone)]
pub struct Book {
    pub(crate) revision: Seq,
    header_count: Seq,
    anchor: u64,
    seal: u64,
    sales: Map<Purchase, Sale>,
    cases: Map<Seq, Case>,
    used: Set<Purchase>,
    receipts: Map<(String, u64), (Seq, Request)>,
}
fn eligible(w: &World, id: Id, t: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| crate::life::available(r, t) && !r.real && r.age(t) >= 18)
}
fn sale(w: &World, id: Id, t: SimTime, a: &ResolvedAction) -> Option<Sale> {
    let Primitive::Buy { seller, .. } = &a.primitive else {
        return None;
    };
    let charge = a.price.as_ref()?.minor;
    if !a.ok || charge <= 0 || !eligible(w, id, t) {
        return None;
    }
    let mut turns = a.effects.iter().filter_map(|(who, d)| match d {
        Delta::Sale {
            business,
            amount_minor,
        } => Some((*who, *business, *amount_minor)),
        _ => None,
    });
    let (who, shop, n) = turns.next()?;
    let b = w.businesses.get(&shop)?;
    if !b.open
        || b.owner == id
        || !eligible(w, b.owner, t)
        || who != id
        || n != charge
        || seller.is_some_and(|s| s != shop)
        || turns.next().is_some()
    {
        return None;
    }
    let mut cash = a.effects.iter().filter_map(|(who, d)| {
        if let Delta::Cash { amount } = d {
            Some((*who, *amount))
        } else {
            None
        }
    });
    if cash.next() != Some((id, -charge)) || cash.next().is_some() {
        return None;
    }
    let stamp = crate::rng::fnv1a(&serde_json::to_vec(a).ok()?);
    Some(Sale {
        at: t,
        buyer: id,
        seller: shop,
        owner: b.owner,
        charge,
        stamp,
    })
}
/// Shared by both play/reopen and the independent world-comparison reader.
/// A disguised case or mismatched real-sale subject is never valid evidence.
pub fn check_header(event: &Event, kind: &str, subject: Option<u32>) -> Result<()> {
    if kind == "dispute"
        || matches!(event, Event::Dispute { .. })
        || matches!(event,Event::ActionResolved{actions,..} if actions.iter().any(|a|a.effects.iter().any(|(_,d)| matches!(d,Delta::Sale{..}))))
    {
        ensure!(
            event.kind() == kind && event.subject() == subject,
            "invalid dispute source header"
        );
    }
    Ok(())
}
pub(crate) fn index(w: &mut World, at: SimTime, ev: &Event) {
    w.disputes.revision += 1;
    if matches!(ev, Event::WorldCreated { .. } | Event::Reseeded { .. }) {
        w.disputes.header_count += 1;
    }
    if let Event::WorldCreated {
        seed, pack_hash, ..
    } = ev
    {
        w.disputes.anchor = crate::rng::mix(*seed, *pack_hash);
    }
    if let Event::ActionResolved { id, actions, .. } = ev {
        for (i, a) in actions.iter().enumerate() {
            if let (Ok(action), Some(s)) = (u16::try_from(i), sale(w, *id, at, a)) {
                w.disputes.sales.insert(
                    Purchase {
                        seq: w.disputes.revision,
                        action,
                        stamp: s.stamp,
                    },
                    s,
                );
            }
        }
    }
}
impl Book {
    pub(crate) fn replacing_draft(&mut self) {
        self.revision = self.header_count;
    }

    pub(crate) fn fingerprint(&self) -> Option<u64> {
        (!self.cases.is_empty()).then_some(self.seal)
    }
    pub(crate) fn declined(&self, actor: Id, business: Id) -> bool {
        self.cases.values().any(|c| {
            !c.closed
                && c.declined.contains(&actor)
                && self.sales.get(&c.p).is_some_and(|s| s.seller == business)
        })
    }
    pub fn sales_for(&self, who: Id) -> impl Iterator<Item = (Purchase, Sale)> + '_ {
        self.sales
            .iter()
            .filter(move |(_, s)| s.buyer == who)
            .map(|(p, s)| (*p, *s))
    }
    fn case(&self, k: i64) -> Result<&Case> {
        self.cases
            .get(&k)
            .filter(|c| !c.closed)
            .ok_or_else(|| anyhow::anyhow!("unavailable"))
    }
    fn score(&self, c: &Case, id: Id, notice: Notice) -> i16 {
        match notice {
            Notice::Rumor => 0,
            Notice::Experience if !c.experiences.contains(&id) => 3,
            Notice::Verified if !c.verified.contains(&id) => {
                if self.sales[&c.p].charge > c.limit {
                    -10
                } else {
                    4
                }
            }
            Notice::Restored if !c.restored.contains(&id) => 5,
            _ => 0,
        }
    }
    pub fn generate(w: &World, t: SimTime, r: &Request) -> Result<Record> {
        let b = &w.disputes;
        ensure!(
            r.world.len() == 32
                && r.world.ends_with(&format!("{:016x}", b.anchor))
                && r.world.bytes().all(|x| x.is_ascii_hexdigit())
                && r.nonce > 0
                && r.revision == b.revision
                && r.minute == t.0
                && eligible(w, r.actor, t)
                && !b.receipts.contains_key(&(r.world.clone(), r.nonce)),
            "unavailable"
        );
        let (mut evidence, mut change, mut paid) = (0, 0, 0);
        let a = r.actor;
        if let Op::Claim {
            purchase,
            threshold_minor,
        } = r.action
        {
            let s = b
                .sales
                .get(&purchase)
                .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
            ensure!(
                s.buyer == a
                    && s.at <= t
                    && eligible(w, s.owner, t)
                    && threshold_minor >= 0
                    && threshold_minor < 1_000_000_000_000
                    && !b.used.contains(&purchase),
                "unavailable"
            );
            evidence = s.stamp;
        } else {
            let k = r.action.case().unwrap();
            let c = b.case(k)?;
            let s = &b.sales[&c.p];
            ensure!(
                eligible(w, c.owner, t) && eligible(w, c.buyer, t),
                "unavailable"
            );
            match r.action {
                Op::Share { source, .. } => ensure!(
                    c.notices.get(&source) == Some(&Notice::Rumor)
                        && c.seen.contains(&(a, source))
                        && !c.shared.contains(&a)
                        && a != c.owner
                        && a != c.buyer,
                    "unavailable"
                ),
                Op::Witness { own, .. } => {
                    let other = b
                        .sales
                        .get(&own)
                        .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
                    ensure!(
                        a != c.buyer
                            && a != c.owner
                            && other.buyer == a
                            && other.seller == s.seller
                            && other.owner == c.owner
                            && other.at <= t
                            && own != c.p
                            && !c.witness.contains(&a),
                        "unavailable"
                    );
                    evidence = other.stamp;
                }
                Op::Check { .. } => {
                    ensure!((a == c.buyer || a == c.owner) && !c.checked, "unavailable");
                    evidence = s.stamp;
                }
                Op::Read { source, .. } => {
                    let n = c
                        .notices
                        .get(&source)
                        .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
                    ensure!(
                        a != c.owner
                            && a != c.buyer
                            && c.speakers.get(&source) != Some(&a)
                            && !c.seen.contains(&(a, source)),
                        "unavailable"
                    );
                    change = b.score(c, a, *n);
                }
                Op::Compensate { .. } => {
                    ensure!(
                        a == c.owner
                            && w.businesses
                                .get(&s.seller)
                                .is_some_and(|f| f.open && f.owner == a)
                            && c.checked
                            && !c.paid
                            && s.charge > c.limit,
                        "unavailable"
                    );
                    paid = s.charge - c.limit;
                    // Voluntary payment from the owner's personal wallet, NOT an automatic shop refund.
                    ensure!(
                        w.residents[&a].cash_minor >= paid
                            && w.residents[&c.buyer].cash_minor.checked_add(paid).is_some(),
                        "insufficient"
                    );
                }
                Op::Decline { .. } => ensure!(
                    a != c.owner
                        && (a == c.buyer || c.seen.iter().any(|(who, _)| *who == a))
                        && !c.declined.contains(&a),
                    "unavailable"
                ),
                Op::Close { .. } => ensure!(a == c.buyer && c.checked, "unavailable"),
                Op::Claim { .. } => unreachable!(),
            }
        }
        Ok(Record {
            request: r.clone(),
            evidence,
            credit_change: change,
            paid,
        })
    }
}
pub(crate) fn validate(w: &World, t: SimTime, rec: &Record) -> Result<()> {
    ensure!(
        &Book::generate(w, t, &rec.request)? == rec,
        "inconsistent dispute"
    );
    Ok(())
}
pub(crate) fn apply(w: &mut World, rec: &Record) {
    let r = &rec.request;
    let b = &mut w.disputes;
    let seq = b.revision;
    let a = r.actor;
    let stable = serde_json::to_vec(&(
        seq,
        r.minute,
        a,
        &r.action,
        rec.evidence,
        rec.credit_change,
        rec.paid,
    ))
    .expect("dispute serializes");
    b.seal = crate::rng::mix(b.seal, crate::rng::fnv1a(&stable));
    b.receipts
        .insert((r.world.clone(), r.nonce), (seq, r.clone()));
    if let Op::Claim {
        purchase,
        threshold_minor,
    } = r.action
    {
        let s = b.sales[&purchase];
        b.used.insert(purchase);
        b.cases.insert(
            seq,
            Case {
                p: purchase,
                owner: s.owner,
                buyer: s.buyer,
                limit: threshold_minor,
                checked: false,
                paid: false,
                closed: false,
                notices: Map::from([(seq, Notice::Rumor)]),
                speakers: Map::from([(seq, a)]),
                witness: Set::new(),
                shared: Set::new(),
                seen: Set::new(),
                declined: Set::new(),
                experiences: Set::new(),
                verified: Set::new(),
                restored: Set::new(),
            },
        );
        return;
    }
    let c = b
        .cases
        .get_mut(&r.action.case().unwrap())
        .expect("validated dispute");
    match r.action {
        Op::Share { .. } => {
            c.shared.insert(a);
            c.notices.insert(seq, Notice::Rumor);
            c.speakers.insert(seq, a);
        }
        Op::Witness { .. } => {
            c.witness.insert(a);
            c.notices.insert(seq, Notice::Experience);
            c.speakers.insert(seq, a);
        }
        Op::Check { .. } => {
            c.checked = true;
            c.notices.insert(seq, Notice::Verified);
            c.speakers.insert(seq, a);
        }
        Op::Read { source, .. } => {
            c.seen.insert((a, source));
            match c.notices[&source] {
                Notice::Experience => {
                    c.experiences.insert(a);
                }
                Notice::Verified => {
                    c.verified.insert(a);
                }
                Notice::Restored => {
                    c.restored.insert(a);
                }
                Notice::Rumor => {}
            }
            if rec.credit_change != 0 {
                let d = w
                    .residents
                    .get_mut(&a)
                    .unwrap()
                    .relations
                    .entry(c.owner)
                    .or_default();
                *d = (*d + f32::from(rec.credit_change) / 100.).clamp(-1., 1.);
            }
        }
        Op::Compensate { .. } => {
            c.paid = true;
            c.notices.insert(seq, Notice::Restored);
            c.speakers.insert(seq, a);
            w.residents.get_mut(&c.owner).unwrap().cash_minor -= rec.paid;
            w.residents.get_mut(&c.buyer).unwrap().cash_minor += rec.paid;
        }
        Op::Decline { .. } => {
            c.declined.insert(a);
        }
        Op::Close { .. } => c.closed = true,
        Op::Claim { .. } => unreachable!(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn lossless_purchase_reference_only() {
        let p = Purchase {
            seq: 128,
            action: 4,
            stamp: u64::MAX,
        };
        let j = serde_json::to_value(p).unwrap();
        assert_eq!(j["stamp"], "ffffffffffffffff");
        assert_eq!(p, serde_json::from_value(j.clone()).unwrap());
        for stamp in [json!(0), json!("FFFFFFFFFFFFFFFF"), json!("f"), json!(null)] {
            let mut bad = j.clone();
            bad["stamp"] = stamp;
            assert!(serde_json::from_value::<Purchase>(bad).is_err());
        }
    }
    #[test]
    fn reject_private_sources_and_untrusted_verdicts() {
        for bad in [
            json!({"op":"witness","case":2,"group":17}),
            json!({"op":"check","case":2,"guilty":true}),
            json!({"op":"compensate","case":2,"amount_minor":9999}),
            json!({"op":"read","case":2,"source":3,"reader_list":[9]}),
        ] {
            assert!(serde_json::from_value::<Op>(bad).is_err());
        }
    }
}
