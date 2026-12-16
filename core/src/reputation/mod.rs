//! Confirmed experiences in the simulation. An operator can attach a structured
//! review to a sale, not to a search result or a reservation. Reading this
//! projection never changes a business's built-in market score.
use crate::{
    life,
    model::{BusinessId, ResidentId},
    rng::{fnv1a, mix},
    time::SimTime,
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

mod journal;
mod view;
pub use journal::{Access, DirectSale, Outcome, Sales};
pub use view::{Card, Credit, Score, Summary, WINDOW_DAYS};

const MAX: i64 = (1 << 53) - 1;
const SEAL: &str = "reputation.v1.seal";

/// An action index is zero-based. Version 1 of the delivery adapter accepts
/// only single-product orders. Different sellers can have the same product ID.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Purchase {
    Direct { seq: i64, action: u16 },
    Order { order_id: i64 },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Topic {
    AsDescribed,
    Damaged,
    Late,
    Quality,
    Service,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Feedback {
    pub seller_stars: u8,
    pub product_stars: u8,
    pub topic: Topic,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reply {
    ThankYou,
    LookingIntoIt,
    OfferedHelp,
    Disagree,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Publish {
        purchase: Purchase,
        feedback: Feedback,
    },
    Correct {
        review: i64,
        version: i64,
        feedback: Feedback,
    },
    Answer {
        review: i64,
        version: i64,
        reply: Reply,
    },
    Withdraw {
        review: i64,
        version: i64,
    },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world_id: String,
    pub actor: ResidentId,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub request_id: String,
    pub action: Action,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Unavailable,
    Invalid,
    Conflict,
    Duplicate,
    Stale,
}

/// Trusted in-process adapter only; never accept this from a client. Consult
/// #141's paid allocation, #142's position, and #143's actual Receive under
/// the supplied world and clock. Unpaid, cancelled, ambiguous or denied: None.
pub trait Orders {
    fn received(&self, w: &World, world_id: &str, order_id: i64, at: SimTime) -> Option<Delivery>;
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Delivery {
    pub buyer: ResidentId,
    pub seller: BusinessId,
    pub product: u32,
    pub payment_seq: i64,
    pub received_seq: i64,
    pub received_minute: i64,
    /// Current cumulative, confirmed credit. A dispute or an offer is not a refund.
    pub refund: Option<Refund>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Refund {
    pub payment_seq: i64,
    pub full: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Proof {
    purchase: Purchase,
    buyer: ResidentId,
    seller: BusinessId,
    product: u32,
    received_minute: i64,
    // For direct sales these are the same seq, not two payments.
    payment_seq: i64,
    received_seq: i64,
    fingerprint: u64,
}
impl Proof {
    fn sources(self) -> Vec<i64> {
        match self.purchase {
            Purchase::Direct { seq, .. } => vec![seq],
            Purchase::Order { order_id } => vec![order_id, self.payment_seq, self.received_seq],
        }
    }
    fn valid(self, w: &World, t: SimTime) -> bool {
        self.received_seq <= w.journal_revision
            && (w.start.0..=t.0).contains(&self.received_minute)
            && self.product > 0
            && w.businesses
                .get(&self.seller)
                .is_some_and(|b| b.products.iter().filter(|p| p.id == self.product).count() == 1)
            && match self.purchase {
                Purchase::Direct { seq, .. } => {
                    seq > 0 && self.payment_seq == seq && self.received_seq == seq
                }
                Purchase::Order { order_id } => {
                    0 < order_id
                        && order_id < self.payment_seq
                        && self.payment_seq < self.received_seq
                }
            }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    command: Command,
    proof: Proof,
    /// Immutable source seqs followed by the prior event in this thread.
    source_refs: Vec<i64>,
}

#[derive(Clone, Debug, Serialize)]
struct Entry {
    proof: Proof,
    version: i64,
    feedback: Feedback,
    corrections: u32,
    answer: Option<Reply>,
    answered_earlier: bool,
    withdrawn: bool,
}
#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Book {
    world_id: Option<String>,
    last_minute: i64,
    entries: BTreeMap<i64, Entry>,
    requests: BTreeMap<u32, BTreeMap<String, i64>>,
    seal: u64,
}
impl Book {
    pub(crate) fn is_empty(&self) -> bool {
        self.world_id.is_none()
    }
    fn belongs(&self, id: &str) -> bool {
        token(id) && self.world_id.as_deref().is_none_or(|x| x == id)
    }
    fn receipt(&self, c: &Command) -> Option<i64> {
        self.requests.get(&c.actor)?.get(&c.request_id).copied()
    }
    fn lookup(&self, p: Purchase) -> Option<i64> {
        self.entries
            .iter()
            .find_map(|(&id, e)| (e.proof.purchase == p).then_some(id))
    }
    fn entry(&self, a: Action) -> Option<&Entry> {
        self.entries.get(&a.target()?.0)
    }
    fn project(&mut self, r: &Record, seq: i64) {
        let c = &r.command;
        self.world_id.get_or_insert_with(|| c.world_id.clone());
        self.last_minute = c.expected_minute;
        self.requests
            .entry(c.actor)
            .or_default()
            .insert(c.request_id.clone(), seq);
        self.seal = mix(self.seal, r.fingerprint());
        if let Action::Publish { feedback, .. } = c.action {
            self.entries.insert(
                seq,
                Entry {
                    proof: r.proof,
                    feedback,
                    version: seq,
                    corrections: 0,
                    answer: None,
                    answered_earlier: false,
                    withdrawn: false,
                },
            );
        } else if let Some((review, _)) = c.action.target()
            && let Some(e) = self.entries.get_mut(&review)
        {
            e.version = seq;
            match c.action {
                Action::Correct { feedback, .. } => {
                    e.feedback = feedback;
                    e.corrections += 1;
                    // Never attach an old reply to words the seller did not see.
                    e.answered_earlier |= e.answer.take().is_some();
                }
                Action::Answer { reply, .. } => e.answer = Some(reply),
                Action::Withdraw { .. } => e.withdrawn = true,
                _ => unreachable!(),
            }
        }
    }
}
impl Action {
    fn target(self) -> Option<(i64, i64)> {
        match self {
            Self::Publish { .. } => None,
            Self::Answer {
                review, version, ..
            }
            | Self::Correct {
                review, version, ..
            }
            | Self::Withdraw { review, version } => Some((review, version)),
        }
    }
}
fn token(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && !matches!(s, "." | "..")
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}
fn actor(w: &World, id: u32, at: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(at) >= 18 && life::available(r, at))
}
impl Record {
    fn fingerprint(&self) -> u64 {
        fnv1a(&serde_json::to_vec(self).expect("finite integer receipt"))
    }
    fn refs(proof: Proof, action: Action) -> Vec<i64> {
        let mut v = proof.sources();
        if let Some((_, prev)) = action.target() {
            v.push(prev);
        }
        v
    }
    fn validate(&self, w: &World, seq: i64, t: SimTime) -> Result<(), Reason> {
        let b = &w.reputation;
        let c = &self.command;
        let proof = self.proof;
        if self.payload_version != 1
            || !(1..=MAX).contains(&seq)
            || !token(&c.request_id)
            || self.source_refs != Self::refs(proof, c.action)
            || !proof.valid(w, t)
        {
            return Err(Reason::Invalid);
        }
        if !b.belongs(&c.world_id) || !actor(w, c.actor, t) {
            return Err(Reason::Unavailable);
        }
        if c.expected_revision != w.journal_revision
            || c.expected_revision != seq - 1
            || c.expected_minute != t.0
            || b.last_minute > t.0
        {
            return Err(Reason::Stale);
        }
        if b.receipt(c).is_some() {
            return Err(Reason::Conflict);
        }
        let shop = w.businesses.get(&proof.seller).ok_or(Reason::Unavailable)?;
        let withdrawing = matches!(c.action, Action::Withdraw { .. });
        if !withdrawing
            && (!shop.open
                || shop.owner == proof.buyer
                || !actor(w, shop.owner, t)
                || !actor(w, proof.buyer, t))
        {
            return Err(Reason::Unavailable);
        }
        let expected = if matches!(c.action, Action::Answer { .. }) {
            shop.owner
        } else {
            proof.buyer
        };
        if c.actor != expected {
            return Err(Reason::Unavailable);
        }
        if let Action::Publish { feedback, .. } | Action::Correct { feedback, .. } = c.action
            && (!(1..=5).contains(&feedback.seller_stars)
                || !(1..=5).contains(&feedback.product_stars))
        {
            return Err(Reason::Invalid);
        }
        match c.action {
            Action::Publish { purchase, .. } => {
                if proof.purchase != purchase {
                    return Err(Reason::Invalid);
                }
                if b.lookup(purchase).is_some() {
                    return Err(Reason::Duplicate);
                }
            }
            other => {
                let e = b.entry(other).ok_or(Reason::Unavailable)?;
                if e.withdrawn || e.proof != proof {
                    return Err(Reason::Unavailable);
                }
                if other.target().unwrap().1 != e.version {
                    return Err(Reason::Stale);
                }
                match other {
                    Action::Answer { .. } if e.answer.is_some() => return Err(Reason::Duplicate),
                    Action::Correct { feedback, .. } if feedback == e.feedback => {
                        return Err(Reason::Duplicate);
                    }
                    Action::Correct { .. } if e.corrections >= 32 => return Err(Reason::Invalid),
                    _ => {}
                }
            }
        }
        Ok(())
    }
    pub(crate) fn check(&self, w: &World, seq: i64, t: SimTime) -> anyhow::Result<()> {
        self.validate(w, seq, t)
            .map_err(|e| anyhow::anyhow!("invalid review #{seq}: {e:?}"))
    }
    pub(crate) fn apply(&self, w: &mut World, seq: i64) {
        w.reputation.project(self, seq);
    }
}
