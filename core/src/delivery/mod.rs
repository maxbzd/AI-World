//! Optional, local R6 fulfilment. A paid, allocated manifest is neither a
//! receipt of goods nor permission to charge again. Times are R6 minutes.
mod calendar;
mod journal;
pub use calendar::Trip;
pub use journal::{Access, Outcome};

use crate::{
    life,
    model::{BusinessId, Delta, ResidentId, Tier},
    rng::{fnv1a, mix},
    time::SimTime,
    world::{Resident, World},
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const MAX_ID: i64 = (1 << 53) - 1;
const SEAL: &str = "delivery.v1.seal";
const WINDOW: i64 = 5;
const MAX_TRIPS: u8 = 3;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Method {
    Pickup,
    LocalDelivery,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Line {
    pub lot_id: i64,
    pub product_id: u32,
    pub quantity: u16,
    pub price_minor: i64,
}

/// Host-only evidence. Never accept this from command JSON. The host must
/// bind all lots to a single closed reservation and settled transaction.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    pub world_id: String,
    pub order_id: i64,
    pub payment_ref: i64,
    pub buyer: ResidentId,
    pub seller: BusinessId,
    pub owner: ResidentId,
    pub items: Vec<Line>,
    pub currency: String,
    pub total_minor: i64,
    pub city: String,
    pub warehouse: String,
    pub home: String,
    pub method: Method,
    pub created_minute: i64,
    pub paid_minute: i64,
    pub ready_minute: i64,
    pub delivery_minor: i64,
}

/// Read consistent, current, engine-owned facts under the world write lock.
/// No DB writes, cached checkout pages, parsing free text or callbacks into Sim.
pub trait Source {
    fn settled(&self, w: &World, world_id: &str, order_id: i64) -> Option<Manifest>;
    /// A separate grant for this order, not a guess from the worker's name.
    fn may_carry(&self, _w: &World, _order: &Manifest, _actor: ResidentId) -> bool {
        false
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Action {
    Pack,
    Depart,
    Receive,
    Refuse,
    NoAccess,
    Retry,
    Cancel,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub actor: ResidentId,
    pub world_id: String,
    pub expected_minute: i64,
    pub expected_revision: i64,
    pub request_id: String,
    pub order_id: i64,
    pub action: Action,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Unavailable,
    Invalid,
    Stale,
    Conflict,
    Busy,
    WrongStage,
    TooEarly,
    Missed,
    Address,
    Limit,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Stage {
    Packing,
    Ready,
    Travelling,
    AtDoor,
    Returning,
    AwaitingChoice,
    Received,
    Cancelled,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Offer {
    pub method: Method,
    pub ready_minute: i64,
    pub one_way: i64,
    pub deadline: i64,
    pub delivery_minor: i64,
    pub round_trip: i64,
}

fn key(k: &str) -> bool {
    (1..=96).contains(&k.len())
        && !matches!(k, "." | "..")
        && k.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"-._".contains(&c))
}

fn person(w: &World, id: u32, at: SimTime) -> Option<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| !r.real && r.age(at) >= 18 && life::available(r, at))
}

fn pack_time(units: u16) -> i64 {
    5 + 2 * i64::from(units)
}

fn offer(same: bool, method: Method, ready_minute: i64) -> Offer {
    // Same district proxy as Judge::meet. Fictional UAH tariff, not a quote
    // from an external service. The round trip includes the door window.
    let one_way = if same { 15 } else { 50 };
    Offer {
        method,
        ready_minute,
        one_way,
        deadline: ready_minute + one_way + 30,
        delivery_minor: if method == Method::Pickup {
            0
        } else {
            100 * one_way
        },
        round_trip: 2 * one_way + WINDOW,
    }
}

impl World {
    /// Trusted input to the #141 Source. Caller validates product and actor access.
    pub fn delivery_offer(
        &self,
        buyer: ResidentId,
        seller: BusinessId,
        units: u16,
        method: Method,
    ) -> Option<Offer> {
        let at = self.now;
        if !(1..=16 * 99).contains(&units)
            || !(0..=SimTime::from_ymd(9999, 12, 30).0).contains(&at.0)
        {
            return None;
        }
        let b = self.businesses.get(&seller)?;
        let r = person(self, buyer, at)?;
        if !b.open
            || b.owner == buyer
            || b.city != r.city
            || b.founded > at
            || b.city.is_empty()
            || r.away_now(at).is_some()
            || b.district.is_empty()
            || r.district.is_empty()
            || person(self, b.owner, at).is_none()
        {
            return None;
        }
        Some(offer(
            b.district == r.district,
            method,
            self.delivery.lane(seller).max(at.0) + pack_time(units),
        ))
    }
}

impl Manifest {
    fn validate(
        &self,
        w: &World,
        at: SimTime,
        revision: i64,
        packing: bool,
    ) -> Result<Vec<String>, Reason> {
        if self.currency != "UAH"
            || !(1..self.payment_ref).contains(&self.order_id)
            || self.payment_ref > revision
            || self.buyer == self.owner
            || self.seller == 0
            || self.city.is_empty()
            || self.warehouse.is_empty()
            || self.home.is_empty()
            || !(1..=16).contains(&self.items.len())
            || !(0..=self.paid_minute).contains(&self.created_minute)
            || self.paid_minute > at.0
            || self.paid_minute - self.created_minute >= 30
            || self.ready_minute > self.created_minute + 30 * 1440
            || self.ready_minute < self.created_minute
            || self.delivery_minor != self.terms().delivery_minor
        {
            return Err(Reason::Invalid);
        }
        let b = w
            .businesses
            .get(&self.seller)
            .filter(|b| b.founded.0 <= self.created_minute)
            .ok_or(Reason::Unavailable)?;
        if packing
            && (!b.open
                || b.owner != self.owner
                || b.city != self.city
                || b.district != self.warehouse
                || person(w, self.owner, at).is_none())
        {
            return Err(Reason::Unavailable);
        }
        let mut lots = BTreeSet::new();
        let mut categories = Vec::new();
        let mut total = self.delivery_minor;
        for line in &self.items {
            if !(1..self.order_id).contains(&line.lot_id)
                || !lots.insert(line.lot_id)
                || !(1..=99).contains(&line.quantity)
                || !(1..=1_000_000_000).contains(&line.price_minor)
            {
                return Err(Reason::Invalid);
            }
            if packing {
                let mut products = b.products.iter().filter(|p| p.id == line.product_id);
                let product = products.next().ok_or(Reason::Unavailable)?;
                if product.category.is_empty() || products.next().is_some() {
                    return Err(Reason::Unavailable);
                }
                categories.push(product.category.clone());
            }
            total += line.price_minor * i64::from(line.quantity);
        }
        if total != self.total_minor {
            return Err(Reason::Invalid);
        }
        Ok(categories)
    }
    fn terms(&self) -> Offer {
        offer(self.warehouse == self.home, self.method, self.ready_minute)
    }
    fn present(&self, w: &World, t: SimTime) -> bool {
        person(w, self.buyer, t).is_some_and(|r| {
            r.city == self.city && r.district == self.home && r.away_now(t).is_none()
        })
    }
    fn units(&self) -> u16 {
        self.items.iter().map(|l| l.quantity).sum()
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u16,
    command: Command,
    source_refs: Vec<i64>,
    // Only the initial packing record contains the allocated basket.
    manifest: Option<Manifest>,
    categories: Vec<String>,
    trip: Option<Trip>,
    ready_minute: i64,
    late: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct View {
    pub order_id: i64,
    pub revision: i64,
    pub last_seq: i64,
    pub method: Method,
    pub stage: Stage,
    pub last_action: Action,
    pub attempts: u8,
    pub ready_minute: i64,
    pub deadline: i64,
    pub late: bool,
    pub eta: Option<i64>,
    pub home_minute: Option<i64>,
    pub delivery_minor: i64,
    pub received_units: u16,
    pub refund_basis_minor: i64,
}

#[derive(Debug, Clone, Serialize)]
struct Parcel {
    order: Manifest,
    categories: Vec<String>,
    ready: i64,
    latest: i64,
    at: i64,
    action: Action,
    trip: Option<Trip>,
    attempts: u8,
}
impl Parcel {
    fn stage(&self, now: i64) -> Stage {
        match self.action {
            Action::Cancel => Stage::Cancelled,
            Action::Receive => Stage::Received,
            Action::Pack if now < self.ready => Stage::Packing,
            Action::Pack | Action::Retry => Stage::Ready,
            _ => {
                let trip = self.trip.expect("departure required");
                if now < trip.eta {
                    Stage::Travelling
                } else if now < trip.eta + WINDOW && self.action == Action::Depart {
                    Stage::AtDoor
                } else if now < trip.end {
                    Stage::Returning
                } else {
                    Stage::AwaitingChoice
                }
            }
        }
    }
    fn view(&self, w: &World) -> View {
        let stage = self.stage(w.now.0);
        let deadline = self.order.terms().deadline;
        let finished = matches!(stage, Stage::Received | Stage::Cancelled);
        View {
            order_id: self.order.order_id,
            revision: w.journal_revision,
            last_seq: self.latest,
            method: self.order.method,
            stage,
            last_action: self.action,
            attempts: self.attempts,
            ready_minute: self.ready,
            deadline,
            late: if finished {
                self.at > deadline
            } else {
                w.now.0 > deadline
            },
            eta: self.trip.map(|t| t.eta),
            home_minute: self.trip.map(|t| t.end),
            delivery_minor: self.order.delivery_minor,
            received_units: if stage == Stage::Received {
                self.order.units()
            } else {
                0
            },
            refund_basis_minor: if stage == Stage::Cancelled {
                self.order.total_minor
            } else {
                0
            },
        }
    }
}

/// Projection only. No second clock, cash account, or independent stock.
#[derive(Default, Debug, Clone, Serialize)]
pub(crate) struct Book {
    world: Option<String>,
    last: i64,
    parcels: BTreeMap<i64, Parcel>,
    payments: BTreeSet<i64>,
    lanes: BTreeMap<BusinessId, i64>,
    trips: BTreeMap<ResidentId, Trip>,
    at_door: BTreeMap<ResidentId, i64>,
    receipts: BTreeMap<ResidentId, BTreeMap<String, i64>>,
    seal: u64,
    #[serde(skip)]
    native_until: BTreeMap<ResidentId, i64>,
}
impl Book {
    pub(crate) fn is_empty(&self) -> bool {
        self.world.is_none()
    }
    fn lane(&self, seller: BusinessId) -> i64 {
        self.lanes.get(&seller).copied().unwrap_or_default()
    }
    fn belongs(&self, world: &str) -> bool {
        key(world) && self.world.as_deref().is_none_or(|x| x == world)
    }
    fn receipt(&self, c: &Command) -> Option<i64> {
        self.receipts.get(&c.actor)?.get(&c.request_id).copied()
    }
}

impl Record {
    fn plan(w: &World, c: &Command, t: SimTime, input: Option<&Manifest>) -> Result<Self, Reason> {
        let book = &w.delivery;
        if !book.belongs(&c.world_id)
            || !key(&c.request_id)
            || !(1..=w.journal_revision).contains(&c.order_id)
            || w.journal_revision >= MAX_ID
            || !(0..=SimTime::from_ymd(9999, 12, 30).0).contains(&t.0)
            || book.receipt(c).is_some()
        {
            return Err(Reason::Invalid);
        }
        if c.expected_revision != w.journal_revision || t.0 != c.expected_minute || book.last > t.0
        {
            return Err(Reason::Stale);
        }
        person(w, c.actor, t).ok_or(Reason::Unavailable)?;
        let mut categories = Vec::new();
        let mut refs = vec![c.order_id];
        let mut trip = None;
        let (m, ready_minute) = if let Some(m) = input {
            if !matches!(c.action, Action::Pack | Action::Cancel)
                || m.order_id != c.order_id
                || m.world_id != c.world_id
                || m.buyer != c.actor
                || book.payments.contains(&m.payment_ref)
                || book.parcels.contains_key(&c.order_id)
            {
                return Err(Reason::Conflict);
            }
            categories = m.validate(w, t, w.journal_revision, c.action == Action::Pack)?;
            refs.push(m.payment_ref);
            if c.action == Action::Cancel {
                (m, m.ready_minute)
            } else {
                if !m.present(w, t) {
                    return Err(Reason::Address);
                }
                let ready =
                    (t.0.max(book.lane(m.seller)) + pack_time(m.units())).max(m.ready_minute);
                if ready > t.0 + 30 * 1440 {
                    return Err(Reason::Busy);
                }
                (m, ready)
            }
        } else {
            let p = book.parcels.get(&c.order_id).ok_or(Reason::Unavailable)?;
            let m = &p.order;
            let stage = p.stage(t.0);
            refs.extend([m.payment_ref, p.latest]);
            if !matches!(c.action, Action::Depart | Action::NoAccess) && m.buyer != c.actor {
                return Err(Reason::Unavailable);
            }
            match c.action {
                Action::Pack => return Err(Reason::Conflict),
                Action::Cancel
                    if matches!(stage, Stage::Packing | Stage::Ready | Stage::AwaitingChoice) => {}
                Action::Retry if stage == Stage::AwaitingChoice => {
                    if p.attempts >= MAX_TRIPS {
                        return Err(Reason::Limit);
                    }
                }
                Action::Depart if stage == Stage::Packing => return Err(Reason::TooEarly),
                Action::Depart if stage == Stage::Ready => {
                    if p.attempts >= MAX_TRIPS {
                        return Err(Reason::Limit);
                    }
                    if w.businesses.get(&m.seller).is_none_or(|b| {
                        !b.open
                            || b.owner != m.owner
                            || b.city != m.city
                            || b.district != m.warehouse
                    }) {
                        return Err(Reason::Unavailable);
                    }
                    trip = Some(calendar::depart(w, m, c.actor, t)?);
                }
                Action::Receive | Action::Refuse | Action::NoAccess => {
                    match stage {
                        Stage::AtDoor => {}
                        Stage::Travelling => return Err(Reason::TooEarly),
                        Stage::Returning | Stage::AwaitingChoice => return Err(Reason::Missed),
                        _ => return Err(Reason::WrongStage),
                    }
                    let run = p.trip.ok_or(Reason::WrongStage)?;
                    if c.action == Action::NoAccess {
                        if m.method != Method::LocalDelivery
                            || run.resident_id != c.actor
                            || m.present(w, t)
                        {
                            return Err(Reason::Unavailable);
                        }
                    } else {
                        calendar::handover(w, m, run, t)?;
                    }
                }
                _ => return Err(Reason::WrongStage),
            }
            (m, p.ready)
        };
        Ok(Self {
            payload_version: 1,
            command: c.clone(),
            source_refs: refs,
            manifest: input.cloned(),
            categories,
            trip,
            ready_minute,
            late: t.0 > m.terms().deadline,
        })
    }

    pub(crate) fn check(&self, w: &World, seq: i64, t: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            seq == w.journal_revision + 1
                && Self::plan(w, &self.command, t, self.manifest.as_ref())
                    .as_ref()
                    .ok()
                    == Some(self),
            "Повреждено получение заказа в записи №{seq}"
        );
        Ok(())
    }

    fn seal(&self, previous: u64) -> u64 {
        mix(
            previous,
            fnv1a(&serde_json::to_vec(self).expect("delivery serializes")),
        )
    }

    pub(crate) fn apply(&self, w: &mut World) -> Vec<(ResidentId, Delta)> {
        let c = &self.command;
        let seq = c.expected_revision + 1;
        let book = &mut w.delivery;
        book.seal = self.seal(book.seal);
        book.world.get_or_insert_with(|| c.world_id.clone());
        book.last = c.expected_minute;
        book.receipts
            .entry(c.actor)
            .or_default()
            .insert(c.request_id.clone(), seq);
        if let Some(m) = &self.manifest {
            book.payments.insert(m.payment_ref);
            if c.action == Action::Pack {
                book.lanes.insert(m.seller, self.ready_minute);
            }
            book.parcels.insert(
                m.order_id,
                Parcel {
                    order: m.clone(),
                    categories: self.categories.clone(),
                    ready: self.ready_minute,
                    latest: seq,
                    at: book.last,
                    action: c.action,
                    attempts: 0,
                    trip: None,
                },
            );
            return vec![];
        }
        let p = book.parcels.get_mut(&c.order_id).expect("checked parcel");
        p.latest = seq;
        p.at = book.last;
        p.action = c.action;
        if let Some(run) = self.trip {
            p.attempts += 1;
            p.trip = Some(run);
            book.trips.insert(run.resident_id, run);
        }
        if c.action == Action::Retry {
            p.trip = None;
        }
        if c.action == Action::Cancel {
            let seller = p.order.seller;
            // Do not shift a later promised slot; only release unused tail capacity.
            let last = book
                .parcels
                .values()
                .filter(|p| p.order.seller == seller && p.action != Action::Cancel)
                .map(|p| p.ready)
                .max()
                .unwrap_or_default();
            book.lanes.insert(seller, last);
            return vec![];
        }
        if matches!(c.action, Action::Receive | Action::Refuse)
            && p.order.method == Method::LocalDelivery
        {
            book.at_door.insert(p.order.buyer, book.last);
        }
        let mut effects = Vec::new();
        if c.action == Action::Receive {
            for (item, category) in p.order.items.iter().zip(&p.categories) {
                for _ in 0..item.quantity {
                    effects.push((
                        p.order.buyer,
                        Delta::GainItem {
                            category: category.clone(),
                            tier: Tier::Standard,
                            valid_days: 0,
                        },
                    ));
                }
            }
        }
        effects
    }
}
