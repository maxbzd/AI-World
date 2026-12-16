//! An opt-in, finite online edition of a real R6 business product.
//! A channel never owns stock. Paid, immediate handover uses R6 money,
//! till, monthly sales and possessions, not a second checkout service.
mod journal;
mod view;

use crate::{
    model::{BusinessId, Delta, ResidentId, Tier},
    time::SimTime,
    world::{Business, Product, World},
};
pub use journal::{Access, Outcome};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
pub use view::{Auction, Catalog, Offer, Source};

const MAX_PRICE: i64 = 1_000_000_000;
const MAX_LOTS: usize = 128;
const MAX_SAFE: i64 = (1 << 53) - 1;
const CLAIM_MINUTES: i64 = 1440;

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Channel {
    Workshop,
    Amazon,
    Etsy,
    Rozetka,
    Ebay,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Edition {
    pub business_id: BusinessId,
    pub product_id: u32,
    pub variant: String,
    pub units: u16,
    pub price_minor: i64,
    pub handmade: bool,
    pub bid_end: Option<i64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Publish {
        edition: Edition,
    },
    Buy {
        service_key: Channel,
        price_minor: i64,
    },
    Bid {
        amount_minor: i64,
    },
    CancelBid,
    Withdraw,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub actor: ResidentId,
    pub target: Option<i64>,
    pub action: Action,
}

#[derive(Debug, Clone, Copy, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Stale,
    Conflict,
    Invalid,
    Limit,
    Unavailable,
    OwnShop,
    NotOwner,
    Duplicate,
    NotLocal,
    SoldOut,
    Reserved,
    PriceChanged,
    Insufficient,
    BidTooLow,
    AuctionClosed,
    NoAward,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
}

#[derive(Debug, Clone, Serialize)]
struct Bid {
    actor: ResidentId,
    amount_minor: i64,
    seq: i64,
}

#[derive(Debug, Clone, Serialize)]
struct Lot {
    owner: ResidentId,
    edition: Edition,
    remaining: u16,
    withdrawn: bool,
    high: Option<Bid>,
    claimed: bool,
}

#[derive(Default, Debug, Clone, Serialize)]
pub(crate) struct Index {
    world_id: Option<String>,
    last_minute: i64,
    lots: BTreeMap<i64, Lot>,
    // The journal, not this idempotency index, holds the receipt.
    requests: BTreeMap<String, i64>,
}

impl Index {
    pub(crate) fn is_empty(&self) -> bool {
        self.world_id.is_none()
    }
    fn belongs(&self, key: &str) -> bool {
        valid_id(key) && self.world_id.as_deref().is_none_or(|x| x == key)
    }
}

fn valid_id(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.'))
}

fn available(w: &World, who: u32, now: SimTime) -> bool {
    w.residents.get(&who).is_some_and(|r| {
        r.alive && r.age(now) >= 18 && !r.deployed && r.jail_until.is_none_or(|until| until <= now)
    })
}

fn workshop(b: &Business) -> bool {
    matches!(
        b.archetype.as_str(),
        "manufacturing" | "creative_studio" | "repair_workshop"
    )
}

fn product(b: &Business, id: u32) -> Option<&Product> {
    let mut hits = b.products.iter().filter(|p| p.id == id);
    let source = hits.next()?;
    hits.next().is_none().then_some(source)
}

impl Edition {
    fn source<'a>(
        &self,
        w: &'a World,
        owner: u32,
        now: SimTime,
    ) -> Option<(&'a Business, &'a Product)> {
        let b = w.businesses.get(&self.business_id)?;
        if !b.open || b.owner != owner || b.founded > now || !available(w, owner, now) {
            return None;
        }
        Some((b, product(b, self.product_id)?))
    }
    fn valid(&self, now: i64) -> bool {
        let name = &self.variant;
        (1..=1000).contains(&self.units)
            && (1..=MAX_PRICE).contains(&self.price_minor)
            && self.business_id > 0
            && self.product_id > 0
            && (1..=48).contains(&name.chars().count())
            && name.chars().any(char::is_alphanumeric)
            && name
                .chars()
                .all(|c| c.is_alphanumeric() || " -+.'’/×".contains(c))
            && name.trim() == name
            && !name.contains("  ")
            && self.bid_end.is_none_or(|t| {
                (now + 1..=now + 30 * 1440).contains(&t)
                    && t + CLAIM_MINUTES <= SimTime::from_ymd(9999, 12, 31).0
            })
    }
}

impl Lot {
    fn open(&self, now: i64) -> bool {
        self.remaining > 0 && !self.withdrawn && self.edition.bid_end.is_some_and(|t| now < t)
    }
    fn held(&self, now: i64) -> bool {
        self.high.is_some()
            && !self.claimed
            && self
                .edition
                .bid_end
                .is_some_and(|t| now < t + CLAIM_MINUTES)
    }
    fn free(&self, now: i64) -> u16 {
        self.remaining - u16::from(self.held(now))
    }
    fn supports(&self, service: Channel) -> bool {
        match service {
            Channel::Etsy => self.edition.handmade,
            Channel::Ebay => self.edition.bid_end.is_some(),
            _ => true,
        }
    }
    fn min_bid(&self) -> i64 {
        self.high
            .as_ref()
            .map_or(self.edition.price_minor, |b| b.amount_minor + 1)
    }
    fn check_buy(
        &self,
        w: &World,
        now: SimTime,
        b: &Business,
        who: u32,
        service: Channel,
        price: i64,
    ) -> Result<(), Reason> {
        if !self.supports(service) {
            return Err(Reason::Unavailable);
        }
        if self.remaining == 0 {
            return Err(Reason::SoldOut);
        }
        let buyer = &w.residents[&who];
        let expected = if service == Channel::Ebay {
            self.high
                .as_ref()
                .filter(|bid| bid.actor == who && !self.open(now.0) && self.held(now.0))
                .ok_or(Reason::NoAward)?
                .amount_minor
        } else {
            if self.free(now.0) == 0 {
                return Err(Reason::Reserved);
            }
            if service == Channel::Rozetka
                && (buyer.city != b.city
                    || buyer.away.as_ref().is_some_and(|(_, until)| *until > now))
            {
                return Err(Reason::NotLocal);
            }
            self.edition.price_minor
        };
        if price != expected {
            return Err(Reason::PriceChanged);
        }
        if buyer.cash_minor < price {
            return Err(Reason::Insufficient);
        }
        if b.cash_minor.checked_add(price).is_none() || b.sales_month.checked_add(price).is_none() {
            return Err(Reason::Limit);
        }
        Ok(())
    }
}

impl Record {
    fn validate(&self, w: &World, at: SimTime) -> Result<(), Reason> {
        let r = &self.request;
        let index = &w.stores;
        if self.payload_version != 1
            || !valid_id(&r.request_id)
            || !index.belongs(&r.world_id)
            || !(0..MAX_SAFE).contains(&r.expected_revision)
            || !(0..=SimTime::from_ymd(9999, 12, 31).0).contains(&at.0)
        {
            return Err(Reason::Invalid);
        }
        if r.expected_revision != w.journal_revision
            || r.expected_minute != at.0
            || index.last_minute > at.0
        {
            return Err(Reason::Stale);
        }
        if index.requests.contains_key(&r.request_id) {
            return Err(Reason::Conflict);
        }
        if !available(w, r.actor, at) {
            return Err(Reason::Unavailable);
        }
        if let Action::Publish { edition: e } = &r.action {
            if r.target.is_some() || !e.valid(at.0) {
                return Err(Reason::Invalid);
            }
            let (b, _) = e.source(w, r.actor, at).ok_or(Reason::NotOwner)?;
            if e.handmade && !workshop(b) {
                return Err(Reason::Unavailable);
            }
            if index.lots.len() >= MAX_LOTS {
                return Err(Reason::Limit);
            }
            if index.lots.values().any(|l| {
                l.edition.business_id == e.business_id
                    && l.edition.product_id == e.product_id
                    && l.edition.variant.to_lowercase() == e.variant.to_lowercase()
            }) {
                return Err(Reason::Duplicate);
            }
            return Ok(());
        }
        let lot = index
            .lots
            .get(&r.target.ok_or(Reason::Invalid)?)
            .filter(|l| !l.withdrawn)
            .ok_or(Reason::Unavailable)?;
        let (b, _) = lot
            .edition
            .source(w, lot.owner, at)
            .ok_or(Reason::Unavailable)?;
        if matches!(r.action, Action::Withdraw) {
            if r.actor != b.owner {
                return Err(Reason::NotOwner);
            }
            if lot.held(at.0) {
                return Err(Reason::Reserved);
            }
            return Ok(());
        }
        if r.actor == b.owner {
            return Err(Reason::OwnShop);
        }
        match r.action {
            Action::Bid { amount_minor } => {
                if !lot.open(at.0) {
                    return Err(Reason::AuctionClosed);
                }
                if amount_minor < lot.min_bid() {
                    return Err(Reason::BidTooLow);
                }
                if amount_minor > MAX_PRICE {
                    return Err(Reason::Limit);
                }
                if w.residents[&r.actor].cash_minor < amount_minor {
                    return Err(Reason::Insufficient);
                }
                Ok(())
            }
            Action::CancelBid => {
                if !lot.open(at.0) {
                    return Err(Reason::AuctionClosed);
                }
                if lot.high.as_ref().is_none_or(|b| b.actor != r.actor) {
                    return Err(Reason::NoAward);
                }
                Ok(())
            }
            Action::Buy {
                service_key,
                price_minor,
            } => lot.check_buy(w, at, b, r.actor, service_key, price_minor),
            _ => Err(Reason::Invalid),
        }
    }
    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            w.journal_revision.checked_add(1) == Some(seq) && self.validate(w, at).is_ok(),
            "invalid shop receipt at seq {seq}"
        );
        Ok(())
    }
    /// Deterministic from the validated command and original business product.
    /// There is no independent list of amounts which a damaged save could replay.
    pub(crate) fn apply(&self, w: &mut World, at: SimTime) -> Vec<Delta> {
        let r = &self.request;
        let index = &mut w.stores;
        let seq = r.expected_revision + 1;
        index.world_id.get_or_insert_with(|| r.world_id.clone());
        index.last_minute = at.0;
        index.requests.insert(r.request_id.clone(), seq);
        if let Action::Publish { edition } = &r.action {
            index.lots.insert(
                seq,
                Lot {
                    owner: r.actor,
                    edition: edition.clone(),
                    remaining: edition.units,
                    withdrawn: false,
                    high: None,
                    claimed: false,
                },
            );
            return vec![];
        }
        let lot = index
            .lots
            .get_mut(&r.target.expect("validated target"))
            .expect("validated lot");
        match r.action {
            Action::Buy {
                service_key,
                price_minor,
            } => {
                lot.remaining -= 1;
                if service_key == Channel::Ebay {
                    lot.claimed = true
                }
                let business = lot.edition.business_id;
                let p = product(&w.businesses[&business], lot.edition.product_id)
                    .expect("validated product");
                return vec![
                    Delta::Cash {
                        amount: -price_minor,
                    },
                    Delta::Sale {
                        business,
                        amount_minor: price_minor,
                    },
                    Delta::GainItem {
                        category: p.category.clone(),
                        tier: Tier::Standard,
                        valid_days: 0,
                    },
                ];
            }
            Action::Bid { amount_minor } => {
                lot.high = Some(Bid {
                    actor: r.actor,
                    amount_minor,
                    seq,
                })
            }
            Action::CancelBid => lot.high = None,
            Action::Withdraw => lot.withdrawn = true,
            Action::Publish { .. } => unreachable!(),
        }
        vec![]
    }
    pub(crate) fn actor(&self) -> ResidentId {
        self.request.actor
    }
}
