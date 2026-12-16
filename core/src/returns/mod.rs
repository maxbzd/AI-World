//! Opt-in support for simulated one-unit orders. This module owns neither
//! a wallet nor a warehouse. A resolution is not proof of a transfer.
//! See lab/internet-2027/145-returns for settlement and inventory hooks.
use crate::{
    life,
    model::{BusinessId, ResidentId, Tier},
    rng::{fnv1a, mix},
    time::SimTime,
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
mod journal;
pub use journal::{Access, Outcome, Step, View};

pub const RESPONSE_MINUTES: i64 = 60;
const MAX_JSON: i64 = (1 << 53) - 1;
const SEAL: &str = "returns.v1.seal";

/// Irrevocable order facts from the trusted host, not part of the request.
/// v1: one physical unit; a replacement must use that same edition.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Order {
    pub world_id: String,
    pub order_id: i64,
    pub buyer: ResidentId,
    pub seller: BusinessId,
    pub owner: ResidentId,
    pub service: BusinessId,
    pub support: ResidentId,
    pub transaction_id: i64,
    pub currency: String,
    pub amount_minor: i64,
    pub fee_minor: i64,
    pub delivery_minor: i64,
    pub delivery_seq: i64,
    pub deadline: i64,
    pub end_minute: i64,
    pub cancelled: bool,
    pub lot_id: i64,
    pub product_id: u32,
    pub category: String,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub transaction_id: i64,
    pub refund_seq: i64,
    pub total_minor: i64,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Facts {
    pub order: Order,
    /// Never count an active reservation as a free unit.
    pub spare: bool,
    pub refund: Option<Receipt>,
}
pub trait Source {
    /// Read from the *supplied* world under its transaction. Match #141's
    /// allocation, #142's cumulative position and #143's final delivery.
    fn facts(&self, w: &World, world_id: &str, order_id: i64) -> Option<Facts>;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Claim {
    Missing,
    Late,
    Defect,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reply {
    Decline,
    Replace,
    Partial(i64),
    AcknowledgeCancellation,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Action {
    File(Claim),
    Answer(Reply),
    Accept,
    Withdraw,
    Escalate,
    Decide,
    Appeal(Claim),
    Reconsider,
    Reconcile,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world_id: String,
    pub order_id: i64,
    pub actor: ResidentId,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub action: Action,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Buyer,
    Seller,
    Support,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Finding {
    Cancelled,
    Delivered,
    OnTime,
    Late,
    NoDefectEvidence,
    ByAgreement,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Stage {
    Waiting,
    Declined,
    Proposed(Reply),
    Review,
    Denied,
    Appeal,
    FinalDenial,
    Due(i64),
    Paid(Receipt),
    Replaced,
    Withdrawn,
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
    Stale,
    TooSoon,
    WrongStage,
    OutOfStock,
    AmbiguousItem,
    AlreadyRefunded,
    Unconfirmed,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub payload_version: u16,
    pub command: Command,
    pub source_refs: Vec<i64>,
    pub facts: Facts,
    pub role: Role,
    pub claim: Claim,
    pub stage: Stage,
    pub finding: Option<Finding>,
    pub reply_by: i64,
}

#[derive(Clone, Debug, Serialize)]
struct Case {
    order: Order,
    stage: Stage,
    claim: Claim,
    reply_by: i64,
    steps: Vec<i64>,
}
#[derive(Clone, Default, Debug, Serialize)]
pub(crate) struct Book {
    world: Option<String>,
    last: i64,
    cases: BTreeMap<i64, Case>,
    requests: BTreeMap<u32, BTreeMap<String, (i64, u64)>>,
    seal: u64,
}
impl Book {
    pub(crate) fn is_empty(&self) -> bool {
        self.world.is_none()
    }
    fn belongs(&self, id: &str) -> bool {
        key(id) && self.world.as_deref().is_none_or(|s| s == id)
    }
    fn receipt(&self, c: &Command) -> Option<(i64, u64)> {
        self.requests.get(&c.actor)?.get(&c.request_id).copied()
    }
}
/// Narrow capability for the shared admission gate of #142. Not an
/// instruction to pay. Existing #142 checks and seller consent still apply.
impl World {
    pub fn returns_permit(&self, world: &str, order: i64, transaction: i64, target: i64) -> bool {
        self.returns.cases.get(&order).is_some_and(|x| {
            x.order.world_id == world
                && x.order.transaction_id == transaction
                && x.stage == Stage::Due(target)
                && self
                    .businesses
                    .get(&x.order.seller)
                    .is_some_and(|b| b.open && b.owner == x.order.owner)
                && self
                    .businesses
                    .get(&x.order.service)
                    .is_some_and(|b| b.open && b.owner == x.order.support)
        })
    }
}

fn key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && !matches!(s, "." | "..")
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}
fn person(w: &World, id: u32, at: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(at) >= 18 && life::available(r, at))
}
impl Order {
    fn role(&self, actor: u32) -> Option<Role> {
        if actor == self.buyer {
            Some(Role::Buyer)
        } else if actor == self.owner {
            Some(Role::Seller)
        } else if actor == self.support {
            Some(Role::Support)
        } else {
            None
        }
    }
    fn valid(&self, w: &World, at: SimTime) -> bool {
        self.buyer != self.owner
            && self.owner != self.support
            && self.buyer != self.support
            && self.seller != self.service
            && self.currency == "UAH"
            && (1..=MAX_JSON).contains(&self.amount_minor)
            && (0..self.amount_minor).contains(&self.fee_minor)
            && (0..self.amount_minor).contains(&self.delivery_minor)
            && 0 < self.lot_id
            && self.lot_id < self.order_id
            && self.order_id < self.transaction_id
            && self.transaction_id < self.delivery_seq
            && self.delivery_seq <= w.journal_revision
            && (w.start.0..=at.0).contains(&self.end_minute)
            && self.deadline >= w.start.0
            && self.deadline <= SimTime::from_ymd(9999, 12, 31).0
            && [self.buyer, self.owner, self.support]
                .into_iter()
                .all(|id| person(w, id, at))
            && w.businesses
                .get(&self.service)
                .is_some_and(|s| s.open && s.owner == self.support)
            && w.businesses.get(&self.seller).is_some_and(|s| {
                s.open
                    && s.owner == self.owner
                    && s.products
                        .iter()
                        .any(|p| p.id == self.product_id && p.category == self.category)
            })
    }

    // Game policy only. Failure to answer permits review, never automatic payment.
    fn rule(&self, claim: Claim, appeal: bool) -> (Stage, Finding) {
        let no = if appeal {
            Stage::FinalDenial
        } else {
            Stage::Denied
        };
        if self.cancelled {
            return (Stage::Due(self.amount_minor), Finding::Cancelled);
        }
        match claim {
            Claim::Missing => (no, Finding::Delivered),
            Claim::Late if self.end_minute > self.deadline && self.delivery_minor > 0 => {
                (Stage::Due(self.delivery_minor), Finding::Late)
            }
            Claim::Late if self.end_minute > self.deadline => (no, Finding::Late),
            Claim::Late => (no, Finding::OnTime),
            Claim::Defect => (no, Finding::NoDefectEvidence),
        }
    }
    /// R6 has no per-item serial number. Do not replace a guessed match.
    fn original(&self, w: &World) -> Option<usize> {
        let mut it = w
            .residents
            .get(&self.buyer)?
            .items
            .iter()
            .enumerate()
            .filter(|(_, x)| {
                x.category == self.category
                    && x.bought_at.0 == self.end_minute
                    && x.tier == Tier::Standard
                    && x.valid_days == 0
            });
        let (id, _) = it.next()?;
        it.next().is_none().then_some(id)
    }
}

impl Record {
    /// Consume exactly one spare from the original live lot on this event;
    /// the defective unit leaves the buyer for quarantine, not for resale.
    pub fn replacement_lot(&self) -> Option<i64> {
        (self.stage == Stage::Replaced).then_some(self.facts.order.lot_id)
    }
    fn fingerprint(&self) -> u64 {
        fnv1a(&serde_json::to_vec(self).expect("return record"))
    }

    fn plan(w: &World, c: &Command, at: SimTime, f: &Facts) -> Result<Self, Reason> {
        use Action::*;
        use Role::*;
        use Stage::*;
        let o = &f.order;
        let b = &w.returns;
        if !b.belongs(&c.world_id)
            || c.world_id != o.world_id
            || c.order_id != o.order_id
            || !o.valid(w, at)
        {
            return Err(Reason::Unavailable);
        }
        let role = o.role(c.actor).ok_or(Reason::Unavailable)?;
        if !key(&c.request_id)
            || !(1..MAX_JSON).contains(&w.journal_revision)
            || at < w.start
            || at > SimTime::from_ymd(9999, 12, 31)
        {
            return Err(Reason::Invalid);
        }
        if c.expected_revision != w.journal_revision || c.expected_minute != at.0 || at.0 < b.last {
            return Err(Reason::Stale);
        }
        if b.receipt(c).is_some() {
            return Err(Reason::Conflict);
        }
        let mut refs = vec![o.order_id, o.transaction_id, o.delivery_seq];
        let previous = b.cases.get(&o.order_id);
        let mut why = None;
        if f.refund.is_some() && c.action != Reconcile {
            return Err(Reason::AlreadyRefunded);
        }
        let (claim, stage, reply_by) = if let Some(x) = previous {
            if x.order != *o {
                return Err(Reason::Conflict);
            }
            let last = *x.steps.last().expect("case opened");
            refs.push(last);
            let mut claim = x.claim;
            let stage = match (role, c.action, x.stage) {
                (Seller, Answer(reply), Waiting) => match reply {
                    Reply::Decline => Declined,
                    Reply::AcknowledgeCancellation if o.cancelled => {
                        why = Some(Finding::Cancelled);
                        Due(o.amount_minor)
                    }
                    Reply::Partial(n) if !o.cancelled && (1..o.amount_minor).contains(&n) => {
                        Proposed(reply)
                    }
                    Reply::Replace if !o.cancelled && claim == Claim::Defect => {
                        if !f.spare {
                            return Err(Reason::OutOfStock);
                        }
                        if o.original(w).is_none() {
                            return Err(Reason::AmbiguousItem);
                        }
                        refs.push(o.lot_id);
                        Proposed(reply)
                    }
                    _ => return Err(Reason::Invalid),
                },
                (Buyer, Accept, Proposed(Reply::Partial(n))) => {
                    why = Some(Finding::ByAgreement);
                    Due(n)
                }
                (Buyer, Accept, Proposed(Reply::Replace)) => {
                    if !f.spare {
                        return Err(Reason::OutOfStock);
                    }
                    if o.original(w).is_none()
                        || w.residents[&o.buyer].city != w.businesses[&o.seller].city
                        || w.residents[&o.buyer].away_now(at).is_some()
                    {
                        return Err(Reason::AmbiguousItem);
                    }
                    if at.0 <= o.end_minute {
                        return Err(Reason::TooSoon);
                    }
                    refs.push(o.lot_id);
                    why = Some(Finding::ByAgreement);
                    Replaced
                }
                (
                    Buyer,
                    Withdraw,
                    Waiting | Declined | Proposed(_) | Review | Denied | Stage::Appeal,
                ) => Withdrawn,
                (Buyer, Escalate, Waiting) if at.0 < x.reply_by => return Err(Reason::TooSoon),
                (Buyer, Escalate, Waiting | Declined | Proposed(_)) => Review,
                (Support, Decide, Review) | (Support, Reconsider, Stage::Appeal) => {
                    let (decision, reason) = o.rule(claim, x.stage == Stage::Appeal);
                    why = Some(reason);
                    decision
                }
                (Buyer, Action::Appeal(amended), Denied) => {
                    claim = amended;
                    Stage::Appeal
                }
                (_, Reconcile, Due(target)) => {
                    let p = f.refund.ok_or(Reason::Unconfirmed)?;
                    if p.transaction_id != o.transaction_id
                        || p.total_minor != target
                        || p.refund_seq <= last
                        || p.refund_seq > w.journal_revision
                    {
                        return Err(Reason::Unconfirmed);
                    }
                    refs.push(p.refund_seq);
                    Paid(p)
                }
                _ => return Err(Reason::WrongStage),
            };
            (claim, stage, x.reply_by)
        } else {
            let (Buyer, File(claim)) = (role, c.action) else {
                return Err(Reason::WrongStage);
            };
            if b.cases.values().any(|x| {
                x.order.transaction_id == o.transaction_id || x.order.delivery_seq == o.delivery_seq
            }) {
                return Err(Reason::Conflict);
            }
            (claim, Waiting, at.0 + RESPONSE_MINUTES)
        };
        Ok(Self {
            payload_version: 1,
            command: c.clone(),
            source_refs: refs,
            facts: f.clone(),
            role,
            claim,
            stage,
            finding: why,
            reply_by,
        })
    }
    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            w.journal_revision.checked_add(1) == Some(seq)
                && Self::plan(w, &self.command, at, &self.facts).as_ref().ok() == Some(self),
            "Неверная запись спора №{seq}"
        );
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World) {
        let c = &self.command;
        let seq = c.expected_revision + 1;
        let o = &self.facts.order;
        if self.stage == Stage::Replaced {
            let idx = o.original(w).expect("validated unique original");
            w.residents.get_mut(&o.buyer).unwrap().items[idx].bought_at =
                SimTime(c.expected_minute);
        }
        let b = &mut w.returns;
        b.world.get_or_insert_with(|| c.world_id.clone());
        b.last = c.expected_minute;
        let fingerprint = self.fingerprint();
        b.seal = mix(b.seal, fingerprint);
        b.requests
            .entry(c.actor)
            .or_default()
            .insert(c.request_id.clone(), (seq, fingerprint));
        let x = b.cases.entry(c.order_id).or_insert_with(|| Case {
            order: o.clone(),
            stage: self.stage,
            reply_by: self.reply_by,
            claim: self.claim,
            steps: Vec::new(),
        });
        x.stage = self.stage;
        x.claim = self.claim;
        x.steps.push(seq);
    }
}
