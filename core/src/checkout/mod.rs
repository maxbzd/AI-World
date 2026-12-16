//! A basket is only a quote. One accepted reservation occupies *all* lines
//! until cancellation or deadline. No money, item transfer or sale is implied.
mod journal;
use crate::{
    life,
    model::{BusinessId, ResidentId},
    time::SimTime,
    world::World,
};
pub use journal::{Access, Outcome};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const TTL: i64 = 30;
const SEAL: &str = "checkout.v1.seal";
const MAX_ID: i64 = (1 << 53) - 1;
const MAX_LINES: usize = 16;
const MAX_UNIT: i64 = 1_000_000_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Method {
    Pickup,
    LocalDelivery,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Choice {
    pub lot_id: i64,
    pub quantity: u16,
}

/// Transient, editable; viewing or abandoning a cart never occupies stock.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Cart {
    pub seller: BusinessId,
    pub service_key: String,
    pub items: Vec<Choice>,
    pub method: Method,
    pub submission_id: Option<i64>,
}

impl Cart {
    /// Set an absolute quantity. Zero removes the line.
    pub fn set(&mut self, lot_id: i64, quantity: u16) -> Result<(), Reason> {
        if !(1..=MAX_ID).contains(&lot_id) || quantity > 99 {
            return Err(Reason::Invalid);
        }
        if quantity == 0 {
            self.items.retain(|c| c.lot_id != lot_id);
        } else if let Some(line) = self.items.iter_mut().find(|c| c.lot_id == lot_id) {
            line.quantity = quantity;
        } else if self.items.len() < MAX_LINES {
            self.items.push(Choice { lot_id, quantity });
        } else {
            return Err(Reason::Invalid);
        }
        Ok(())
    }
    fn validate(&self, revision: i64) -> Result<(), Reason> {
        let mut seen = BTreeSet::new();
        if self.seller == 0
            || !key(&self.service_key)
            || !(1..=MAX_LINES).contains(&self.items.len())
            || self.items.iter().any(|c| {
                !(1..=revision).contains(&c.lot_id)
                    || !(1..=99).contains(&c.quantity)
                    || !seen.insert(c.lot_id)
            })
            || self
                .submission_id
                .is_some_and(|s| self.items.len() != 1 || !(1..=revision).contains(&s))
        {
            return Err(Reason::Invalid);
        }
        Ok(())
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub lot_id: i64,
    pub product_id: u32,
    pub quantity: u16,
    pub price_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Address {
    pub city: String,
    pub district: String,
    /// The destination in the simulation, not a real street address.
    pub destination: Destination,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Destination {
    Business(BusinessId),
    Home(ResidentId),
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Quote {
    pub world_id: String,
    pub revision: i64,
    pub now_minute: i64,
    pub buyer: ResidentId,
    pub seller: BusinessId,
    pub owner: ResidentId,
    pub service_key: String,
    pub submission_id: Option<i64>,
    pub items: Vec<Item>,
    pub method: Method,
    pub address: Address,
    pub ready_minute: i64,
    pub currency: String,
    pub goods_minor: i64,
    pub delivery_minor: i64,
    pub total_minor: i64,
    pub deadline: i64,
}
impl Quote {
    pub fn cart(&self) -> Cart {
        Cart {
            seller: self.seller,
            service_key: self.service_key.clone(),
            method: self.method,
            submission_id: self.submission_id,
            items: self
                .items
                .iter()
                .map(|i| Choice {
                    lot_id: i.lot_id,
                    quantity: i.quantity,
                })
                .collect(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Reserve { quote: Box<Quote> },
    Cancel { order_id: i64 },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world_id: String,
    pub request_id: String,
    pub actor: ResidentId,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub action: Action,
}
impl Command {
    pub fn confirm(request_id: String, q: Quote) -> Self {
        Self {
            world_id: q.world_id.clone(),
            request_id,
            actor: q.buyer,
            expected_revision: q.revision,
            expected_minute: q.now_minute,
            action: Action::Reserve { quote: Box::new(q) },
        }
    }
    fn order_id(&self) -> i64 {
        match self.action {
            Action::Reserve { .. } => self.expected_revision + 1,
            Action::Cancel { order_id } => order_id,
        }
    }
}

/// Engine-side only. Resolve a live, exact subset of the current stock and
/// pickup/delivery terms. Do not deserialize a Snapshot from the buyer.
/// For #104, require a current, explicitly mapped, uncancelled submission.
pub trait Source {
    fn snapshot(
        &self,
        world: &World,
        world_id: &str,
        actor: ResidentId,
        cart: &Cart,
        at: SimTime,
    ) -> Option<Snapshot>;
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Lot {
    pub lot_id: i64,
    pub product_id: u32,
    pub price_minor: i64,
    /// Remaining units after auction holds, BEFORE #141 holds.
    pub available: u16,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Intent {
    pub submission_id: i64,
    pub buyer: ResidentId,
    pub owner: ResidentId,
    pub lot_id: i64,
    pub quantity: u16,
    pub unit_minor: i64,
    pub total_minor: i64,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Snapshot {
    pub world_id: String,
    pub revision: i64,
    pub now_minute: i64,
    pub seller: BusinessId,
    pub owner: ResidentId,
    pub service_key: String,
    pub currency: String,
    pub lots: Vec<Lot>,
    pub method: Method,
    pub delivery_minor: i64,
    pub ready_minute: i64,
    pub intent: Option<Intent>,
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
    PriceChanged,
    Changed,
    Stock,
    Funds,
    SourceUsed,
    Closed,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum State {
    Reserved,
    Cancelled,
    Expired,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Order {
    pub order_id: i64,
    pub state: State,
    pub cancelled_seq: Option<i64>,
    /// No payment is executed by checkout. Only #142 can supply a genuine receipt.
    pub payment_ref: Option<i64>,
    pub terms: Quote,
}

#[derive(Debug, Clone, Serialize)]
struct Entry {
    terms: Quote,
    cancelled_seq: Option<i64>,
}
impl Entry {
    fn state(&self, at: i64) -> State {
        if self.cancelled_seq.is_some() {
            State::Cancelled
        } else if at >= self.terms.deadline {
            State::Expired
        } else {
            State::Reserved
        }
    }
}

#[derive(Default, Debug, Clone, Serialize)]
pub(crate) struct Book {
    world_id: Option<String>,
    last_minute: i64,
    orders: BTreeMap<i64, Entry>,
    by_submission: BTreeMap<i64, i64>,
    receipts: BTreeMap<ResidentId, BTreeMap<String, (i64, u64)>>,
    seal: u64,
}

fn key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-._:".contains(&b))
}
fn person(w: &World, id: u32, t: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(t) >= 18 && life::available(r, t))
}
impl Book {
    pub(crate) fn is_empty(&self) -> bool {
        self.world_id.is_none()
    }
    fn belongs(&self, id: &str) -> bool {
        key(id)
            && !id.contains(':')
            && !matches!(id, "." | "..")
            && self.world_id.as_deref().is_none_or(|world| id == world)
    }
    // Detect accidental edits or replacement, not a coordinated rewrite
    // of the owner's entire SQLite file. The event log remains authoritative.
    fn next_seal(&self, r: &Record) -> u64 {
        crate::rng::mix(self.seal, r.fingerprint())
    }
    pub(crate) fn verify(&self, store: &crate::store::Store) -> anyhow::Result<()> {
        let expected = (!self.is_empty()).then(|| self.seal.to_string());
        anyhow::ensure!(store.meta_get(SEAL)? == expected, "checkout log mismatch");
        if !self.is_empty() {
            let now = store.meta_get("now")?.and_then(|s| s.parse::<i64>().ok());
            anyhow::ensure!(
                now.is_some_and(|n| n >= self.last_minute),
                "clock before checkout"
            );
        }
        Ok(())
    }
    fn receipt(&self, c: &Command) -> Option<(i64, u64)> {
        self.receipts.get(&c.actor)?.get(&c.request_id).copied()
    }
    fn active(&self, at: i64) -> impl Iterator<Item = &Quote> {
        // All deadlines use the same TTL, therefore they are monotone.
        self.orders
            .values()
            .rev()
            .take_while(move |e| e.terms.deadline > at)
            .filter(|e| e.cancelled_seq.is_none())
            .map(|e| &e.terms)
    }
    fn held(&self, lot: i64, at: i64) -> u16 {
        self.active(at)
            .flat_map(|q| &q.items)
            .filter(|i| i.lot_id == lot)
            .map(|i| i.quantity)
            .sum()
    }
    fn view(&self, buyer: u32, id: i64, at: i64) -> Option<Order> {
        let e = self.orders.get(&id).filter(|e| e.terms.buyer == buyer)?;
        Some(Order {
            order_id: id,
            terms: e.terms.clone(),
            state: e.state(at),
            cancelled_seq: e.cancelled_seq,
            payment_ref: None,
        })
    }
    pub(crate) fn project(&mut self, r: &Record) {
        let c = &r.command;
        let seq = c.expected_revision + 1;
        self.world_id.get_or_insert_with(|| c.world_id.clone());
        self.last_minute = c.expected_minute;
        self.receipts
            .entry(c.actor)
            .or_default()
            .insert(c.request_id.clone(), (seq, r.fingerprint()));
        self.seal = self.next_seal(r);
        match &c.action {
            Action::Reserve { quote } => {
                if let Some(sub) = quote.submission_id {
                    self.by_submission.insert(sub, seq);
                }
                self.orders.insert(
                    seq,
                    Entry {
                        terms: (**quote).clone(),
                        cancelled_seq: None,
                    },
                );
            }
            Action::Cancel { order_id } => {
                self.orders
                    .get_mut(order_id)
                    .expect("validated order")
                    .cancelled_seq = Some(seq)
            }
        }
    }
}

impl World {
    /// Host integration for all stock consumers, including bids and withdrawals.
    /// Unknown world or a request before the observed prefix is NOT zero.
    pub fn checkout_reserved(&self, world_id: &str, lot: i64, at: SimTime) -> Option<u16> {
        (self.checkout.belongs(world_id) && at.0 >= self.checkout.last_minute && lot > 0)
            .then(|| self.checkout.held(lot, at.0))
    }
    pub fn checkout_holds_form(&self, world_id: &str, id: i64, at: SimTime) -> Option<bool> {
        if !self.checkout.belongs(world_id) || at.0 < self.checkout.last_minute || id < 1 {
            return None;
        }
        Some(
            self.checkout
                .by_submission
                .get(&id)
                .and_then(|seq| self.checkout.orders.get(seq))
                .is_some_and(|e| e.state(at.0) == State::Reserved),
        )
    }
}

impl Snapshot {
    fn evaluate(
        &self,
        w: &World,
        world_id: &str,
        buyer: u32,
        cart: &Cart,
        t: SimTime,
    ) -> Result<Quote, Reason> {
        let at = t.0;
        cart.validate(w.journal_revision)?;
        if !w.checkout.belongs(world_id)
            || self.world_id != world_id
            || self.currency != "UAH"
            || self.seller != cart.seller
            || self.service_key != cart.service_key
            || self.method != cart.method
            || self.lots.len() != cart.items.len()
            || !person(w, buyer, t)
            || !person(w, self.owner, t)
            || self.owner == buyer
        {
            return Err(Reason::Unavailable);
        }
        if self.revision != w.journal_revision
            || self.now_minute != at
            || at < w.checkout.last_minute
        {
            return Err(Reason::Stale);
        }
        let business = w
            .businesses
            .get(&self.seller)
            .filter(|b| b.open && b.founded <= t && b.owner == self.owner)
            .ok_or(Reason::Unavailable)?;
        let r = &w.residents[&buyer];
        let max = SimTime::from_ymd(9999, 12, 31).0;
        if r.city != business.city
            || r.away_now(t).is_some()
            || !(0..=max - TTL).contains(&at)
            || !(at..=max.min(at + 30 * 1440)).contains(&self.ready_minute)
            || !(0..=MAX_UNIT).contains(&self.delivery_minor)
            || (cart.method == Method::Pickup && self.delivery_minor != 0)
        {
            return Err(Reason::Unavailable);
        }
        let district = match cart.method {
            Method::Pickup => &business.district,
            Method::LocalDelivery => &r.district,
        };
        if district.is_empty() || r.city.is_empty() {
            return Err(Reason::Unavailable);
        }
        let address = Address {
            city: r.city.clone(),
            district: district.clone(),
            destination: match cart.method {
                Method::Pickup => Destination::Business(self.seller),
                Method::LocalDelivery => Destination::Home(buyer),
            },
        };
        let mut items = Vec::with_capacity(cart.items.len());
        let mut goods_minor = 0;
        for choice in &cart.items {
            let lot = self
                .lots
                .iter()
                .find(|l| l.lot_id == choice.lot_id)
                .ok_or(Reason::Unavailable)?;
            if !(1..=MAX_UNIT).contains(&lot.price_minor)
                || lot.available > 1000
                || lot.product_id == 0
                || business
                    .products
                    .iter()
                    .filter(|p| p.id == lot.product_id)
                    .count()
                    != 1
            {
                return Err(Reason::Invalid);
            }
            let held = w.checkout.held(choice.lot_id, at);
            if lot
                .available
                .checked_sub(held)
                .is_none_or(|free| free < choice.quantity)
            {
                return Err(Reason::Stock);
            }
            goods_minor += i64::from(choice.quantity) * lot.price_minor;
            items.push(Item {
                lot_id: lot.lot_id,
                product_id: lot.product_id,
                quantity: choice.quantity,
                price_minor: lot.price_minor,
            });
        }
        // At most 16 * 99 * 1e9 + 1e9, below the exact integer limit for JSON.
        let total_minor = goods_minor + self.delivery_minor;
        if let Some(sub) = cart.submission_id {
            let first = &items[0];
            let expected = Intent {
                submission_id: sub,
                buyer,
                owner: self.owner,
                lot_id: first.lot_id,
                quantity: first.quantity,
                unit_minor: first.price_minor,
                total_minor: goods_minor,
            };
            if self.intent.as_ref() != Some(&expected) {
                return Err(Reason::Unavailable);
            }
            if w.checkout.by_submission.contains_key(&sub) {
                return Err(Reason::SourceUsed);
            }
        } else if self.intent.is_some() {
            return Err(Reason::Invalid);
        }
        if r.cash_minor < total_minor {
            return Err(Reason::Funds);
        }
        Ok(Quote {
            world_id: world_id.to_owned(),
            revision: w.journal_revision,
            now_minute: at,
            buyer,
            seller: self.seller,
            owner: self.owner,
            service_key: self.service_key.clone(),
            submission_id: cart.submission_id,
            items,
            method: cart.method,
            address,
            ready_minute: self.ready_minute,
            currency: self.currency.clone(),
            goods_minor,
            delivery_minor: self.delivery_minor,
            total_minor,
            deadline: at + TTL,
        })
    }
}

/// The verified supply witness is written by the engine, never a command field.
/// It allows R6 to re-evaluate arithmetic, identities and holds during replay.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    command: Command,
    witness: Option<Snapshot>,
}
impl Record {
    fn fingerprint(&self) -> u64 {
        crate::rng::fnv1a(&serde_json::to_vec(self).expect("typed checkout record"))
    }
    fn validate(&self, w: &World, t: SimTime) -> Result<(), Reason> {
        let c = &self.command;
        if self.payload_version != 1
            || !key(&c.request_id)
            || !(1..MAX_ID).contains(&c.expected_revision)
        {
            return Err(Reason::Invalid);
        }
        if !w.checkout.belongs(&c.world_id) || !person(w, c.actor, t) {
            return Err(Reason::Unavailable);
        }
        if t < w.start
            || w.journal_revision != c.expected_revision
            || w.checkout.last_minute > t.0
            || c.expected_minute != t.0
        {
            return Err(Reason::Stale);
        }
        if w.checkout.receipt(c).is_some() {
            return Err(Reason::Conflict);
        }
        match (&c.action, &self.witness) {
            (Action::Reserve { quote }, Some(snap)) => {
                let now = snap.evaluate(w, &c.world_id, c.actor, &quote.cart(), t)?;
                if now.total_minor != quote.total_minor
                    || now.goods_minor != quote.goods_minor
                    || now
                        .items
                        .iter()
                        .zip(&quote.items)
                        .any(|(a, b)| a.price_minor != b.price_minor)
                {
                    return Err(Reason::PriceChanged);
                }
                if now != **quote {
                    return Err(Reason::Changed);
                }
            }
            (Action::Cancel { order_id }, None) => {
                let e = w
                    .checkout
                    .orders
                    .get(order_id)
                    .filter(|e| e.terms.buyer == c.actor)
                    .ok_or(Reason::Unavailable)?;
                if e.state(t.0) != State::Reserved {
                    return Err(Reason::Closed);
                }
            }
            _ => return Err(Reason::Invalid),
        }
        Ok(())
    }
    pub(crate) fn check(&self, w: &World, seq: i64, t: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            w.journal_revision.checked_add(1) == Some(seq) && self.validate(w, t).is_ok(),
            "invalid checkout receipt at seq {seq}"
        );
        Ok(())
    }
}
