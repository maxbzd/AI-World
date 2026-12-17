//! Owner-operated, offline work orders. No network, external money or second clock.
//! A submission is evidence, never an instruction to move money.
mod journal;
pub use journal::{Outcome, command, view};
pub(crate) use journal::{apply, check};

use crate::{
    life,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, bail, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

type Id = u32;
const MAX: i64 = (1 << 53) - 1;
const LIMIT: i64 = 100_000_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Split {
    Equal,
    DoubleFirst,
}

impl Split {
    fn weights(self) -> [u32; 4] {
        match self {
            Self::Equal => [1, 1, 1, 1],
            Self::DoubleFirst => [2, 1, 1, 1],
        }
    }
}

/// R6 #68: contributions are whole UAH, unlike prices, which are minor units.
/// The fee, buyer identity and order number do not enter the content check.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Brief {
    pub reserve_uah: u32,
    pub split: Split,
    pub min_skill: u8,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Verdict {
    BelowMinimum,
    Total,
    Allocation,
    Matches,
}

impl Brief {
    pub fn validate(self) -> Result<()> {
        let parts: u32 = self.split.weights().iter().sum();
        ensure!(
            self.min_skill <= 100
                && (100 * parts..=1_000_000).contains(&self.reserve_uah)
                && self.reserve_uah.is_multiple_of(parts),
            "invalid_brief"
        );
        Ok(())
    }
    /// Independent of the delivery envelope; detects swapped content even
    /// when the author copied the correct reference onto the wrong document.
    pub fn inspect(self, values: [u32; 4]) -> Verdict {
        if values.iter().any(|&v| v < 100) {
            return Verdict::BelowMinimum;
        }
        if values.iter().map(|&v| u64::from(v)).sum::<u64>() != u64::from(self.reserve_uah) {
            return Verdict::Total;
        }
        let unit = values[3];
        if self
            .split
            .weights()
            .iter()
            .zip(values)
            .any(|(&k, v)| u64::from(k) * u64::from(unit) != u64::from(v))
        {
            return Verdict::Allocation;
        }
        Verdict::Matches
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Terms {
    pub brief: Brief,
    pub price_minor: i64,
    pub days: u8,
    pub service: Id,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    /// Buyer posts a ceiling; bidders supply quotes up to it.
    Open {
        terms: Terms,
    },
    Offer {
        order: i64,
        price_minor: i64,
    },
    Withdraw {
        order: i64,
    },
    Select {
        order: i64,
        worker: Id,
    },
    /// Seller posts a fixed package; the buyer orders that exact scope.
    List {
        terms: Terms,
    },
    Unlist {
        package: i64,
    },
    Hire {
        package: i64,
    },
    Outline {
        order: i64,
        weights: [u32; 4],
    },
    Approve {
        order: i64,
        advance: bool,
    },
    Submit {
        order: i64,
        for_order: i64,
        weekly_uah: [u32; 4],
    },
    Revise {
        order: i64,
    },
    Accept {
        order: i64,
    },
    Dispute {
        order: i64,
    },
    Resolve {
        order: i64,
    },
    Cancel {
        order: i64,
    },
    Review {
        order: i64,
        stars: u8,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub request_id: String,
    pub world_id: String,
    pub actor: Id,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub expected_state: String,
    pub action: Action,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Transfer {
    pub buyer: Id,
    pub worker: Id,
    pub service: Id,
    pub gross_minor: i64,
    pub fee_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub version: u8,
    pub command: Command,
    pub cost_minutes: u16,
    pub transfer: Option<Transfer>,
    // Accidental corruption check, not an authentication token.
    pub seal: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
enum Stage {
    Open,
    Working,
    Preview,
    Approved,
    Submitted,
    Correction,
    Disputed,
    Complete,
    Partial,
    Cancelled,
}

#[derive(Clone, Debug, Serialize)]
struct Order {
    id: i64,
    platform: &'static str,
    package: Option<i64>,
    buyer: Id,
    terms: Terms,
    due: SimTime,
    stage: Stage,
    offers: BTreeMap<Id, i64>,
    worker: Option<Id>,
    ready_at: SimTime,
    outline: Option<[u32; 4]>,
    weekly_uah: Option<[u32; 4]>,
    verdict: Option<Verdict>,
    revised: bool,
    advance_minor: i64,
    advance_ref: Option<i64>,
    payment_ref: Option<i64>,
    stars: Option<u8>,
}

#[derive(Clone, Debug, Serialize)]
struct Package {
    id: i64,
    worker: Id,
    terms: Terms,
    listed: bool,
}

#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Book {
    orders: BTreeMap<i64, Order>,
    packages: BTreeMap<i64, Package>,
    // Index of the original receipts, rebuilt solely from the R6 journal.
    #[serde(skip)]
    receipts: BTreeMap<(String, Id, String), i64>,
    last_at: Option<SimTime>,
}
impl Book {
    pub(crate) fn is_empty(&self) -> bool {
        self.last_at.is_none()
    }
    fn previous(&self, c: &Command) -> Option<i64> {
        self.receipts
            .get(&(c.world_id.clone(), c.actor, c.request_id.clone()))
            .copied()
    }
}

fn eligible(w: &World, id: Id, t: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(t) >= 18 && life::available(r, t))
}

fn validate_terms(w: &World, a: Id, t: SimTime, terms: Terms) -> Result<()> {
    terms.brief.validate()?;
    ensure!(
        terms.service != a && eligible(w, terms.service, t),
        "invalid_service"
    );
    ensure!(
        (100..=LIMIT).contains(&terms.price_minor) && (3..=30).contains(&terms.days),
        "invalid_terms"
    );
    Ok(())
}

/// A single real R6 leisure session, not an independent budget. Weekday
/// occupied time starts at 09:00 here because core schedules expose lengths,
/// not exact shifts. This conservative convention is not the #95 calendar.
fn free(w: &World, id: Id, t: SimTime, minutes: i64) -> bool {
    if !eligible(w, id, t) {
        return false;
    }
    let r = &w.residents[&id];
    let p = w.paths.get(&id);
    let start = t.minute_of_day();
    let work = r.occupation.as_ref().map_or_else(
        || {
            if t.weekday() < 5 && r.profession.is_some() {
                480
            } else {
                0
            }
        },
        |job| job.schedule.minutes(t),
    );
    let end = 9 * 60
        + work
        + if t.weekday() < 5 && r.studying.is_some() {
            150
        } else {
            0
        };
    r.body.energy >= 25.0
        && start >= 8 * 60
        && start + minutes <= 22 * 60
        && !(end > 9 * 60 && start < end && start + minutes > 9 * 60)
        && !p.is_some_and(|p| {
            p.pending.is_some()
                || p.last_session.is_some_and(|at| t.0 - at.0 < MIN_PER_DAY)
                || p.booking.as_ref().is_some_and(|b| {
                    b.when < t.plus_minutes(minutes) && b.when.plus_minutes(60) > t
                })
        })
}

#[derive(Clone, Copy, Debug, Serialize)]
struct Candidate {
    worker: Id,
    skill: u8,
    free_now: bool,
    reviews: u32,
    score: i32,
    price_minor: i64,
}
fn candidate(w: &World, id: Id, t: SimTime, price_minor: i64) -> Result<Candidate> {
    ensure!(eligible(w, id, t), "unavailable");
    let skill = life::effective(w, &w.residents[&id], "finance", t).floor() as u8;
    let mut unique = BTreeMap::new();
    for x in w.freelance.orders.values().filter(|x| x.worker == Some(id)) {
        if let Some(stars) = x.stars {
            unique.insert(x.buyer, stars);
        }
    }
    // One rating per distinct buyer. Two neutral priors temper small samples.
    let reviews = unique.len() as u32;
    let bonus =
        unique.values().map(|&n| i64::from(n) - 3).sum::<i64>() * 90 / (i64::from(reviews) + 2);
    Ok(Candidate {
        worker: id,
        skill,
        free_now: free(w, id, t, 30),
        reviews,
        score: i32::from(skill) * 10 + bonus as i32,
        price_minor,
    })
}
fn can_start(w: &World, order: &Order, id: Id, price: i64, t: SimTime) -> Result<()> {
    ensure!(id != order.buyer && id != order.terms.service, "wrong_role");
    let c = candidate(w, id, t, price)?;
    ensure!(c.skill >= order.terms.brief.min_skill, "skill");
    ensure!(c.free_now, "busy");
    ensure!(t.plus_minutes(MIN_PER_DAY + 45) <= order.due, "too_late");
    // A bidder must not be able to probe the client’s private balance.
    // Check the full price only when the buyer actually hires someone.
    Ok(())
}

impl Order {
    fn new(id: i64, buyer: Id, terms: Terms, t: SimTime) -> Self {
        Self {
            id,
            buyer,
            terms,
            due: t.plus_days(i64::from(terms.days)),
            stage: Stage::Open,
            platform: "Upwork",
            package: None,
            offers: BTreeMap::new(),
            worker: None,
            ready_at: t,
            outline: None,
            weekly_uah: None,
            verdict: None,
            revised: false,
            advance_minor: 0,
            advance_ref: None,
            payment_ref: None,
            stars: None,
        }
    }
    fn transfer(&self, w: &World, t: SimTime, total: i64, closing: bool) -> Result<Transfer> {
        let worker = self.worker.ok_or_else(|| anyhow::anyhow!("no_worker"))?;
        let service = self.terms.service;
        ensure!(
            [self.buyer, worker, service]
                .iter()
                .all(|&x| eligible(w, x, t)),
            "unavailable"
        );
        let gross = total - self.advance_minor;
        // 345 / 12 345, rounded down once on the actual awarded amount.
        let fee = if closing { total * 345 / 12_345 } else { 0 };
        ensure!(
            gross > fee && w.residents[&self.buyer].cash_minor >= gross,
            "funds"
        );
        ensure!(
            w.residents[&worker]
                .cash_minor
                .checked_add(gross - fee)
                .is_some()
                && w.residents[&service].cash_minor.checked_add(fee).is_some(),
            "overflow"
        );
        Ok(Transfer {
            buyer: self.buyer,
            worker,
            service,
            gross_minor: gross,
            fee_minor: fee,
        })
    }
}

enum Update {
    Card(Order),
    Listing(Package),
}
struct Decision {
    update: Update,
    cost: u16,
    transfer: Option<Transfer>,
}

fn key(s: &str) -> bool {
    (1..=80).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._:-".contains(&b))
}
fn decide(w: &World, t: SimTime, seq: i64, c: &Command) -> Result<Decision> {
    use Action::*;
    use Stage::{
        Approved, Cancelled, Complete, Correction, Disputed, Partial, Preview, Submitted, Working,
    };
    let a = c.actor;
    ensure!(
        seq > 0
            && seq <= MAX
            && c.expected_revision == seq - 1
            && c.expected_minute == t.0
            && t >= w.start
            && w.freelance.last_at.is_none_or(|at| t >= at),
        "stale"
    );
    ensure!(
        key(&c.request_id) && key(&c.world_id) && key(&c.expected_state),
        "invalid_key"
    );
    ensure!(w.freelance.previous(c).is_none(), "duplicate");
    ensure!(eligible(w, a, t), "unavailable");
    let mut cost = 0;
    let mut transfer = None;
    let book = &w.freelance;
    let update = match c.action {
        Open { terms } => {
            validate_terms(w, a, t, terms)?;
            ensure!(w.residents[&a].cash_minor >= terms.price_minor, "funds");
            Update::Card(Order::new(seq, a, terms, t))
        }
        List { terms } => {
            validate_terms(w, a, t, terms)?;
            ensure!(
                candidate(w, a, t, terms.price_minor)?.skill >= terms.brief.min_skill,
                "skill"
            );
            Update::Listing(Package {
                id: seq,
                worker: a,
                terms,
                listed: true,
            })
        }
        Unlist { package } => {
            let mut p = book
                .packages
                .get(&package)
                .filter(|p| p.worker == a && p.listed)
                .cloned()
                .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
            p.listed = false;
            Update::Listing(p)
        }
        Hire { package } => {
            let p = book
                .packages
                .get(&package)
                .filter(|p| p.listed)
                .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
            validate_terms(w, a, t, p.terms)?;
            let mut x = Order::new(seq, a, p.terms, t);
            can_start(w, &x, p.worker, p.terms.price_minor, t)?;
            ensure!(w.residents[&a].cash_minor >= p.terms.price_minor, "funds");
            x.platform = "Fiverr";
            x.package = Some(package);
            x.worker = Some(p.worker);
            x.stage = Working;
            Update::Card(x)
        }
        Offer { order, .. }
        | Withdraw { order }
        | Select { order, .. }
        | Outline { order, .. }
        | Approve { order, .. }
        | Submit { order, .. }
        | Revise { order }
        | Accept { order }
        | Dispute { order }
        | Resolve { order }
        | Cancel { order }
        | Review { order, .. } => {
            let mut x = book
                .orders
                .get(&order)
                .cloned()
                .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
            let buyer = a == x.buyer;
            let seller = Some(a) == x.worker;
            ensure!(
                buyer
                    || seller
                    || (x.stage == Stage::Open
                        && matches!(c.action, Offer { .. } | Withdraw { .. })),
                "unavailable"
            );
            ensure!(t >= x.ready_at, "in_progress");
            let active = t < x.due;
            let price = x.terms.price_minor;
            match c.action {
                Offer { price_minor, .. } if x.stage == Stage::Open && !buyer && active => {
                    ensure!(
                        (100..=price).contains(&price_minor) && x.offers.len() < 64,
                        "price_or_limit"
                    );
                    can_start(w, &x, a, price_minor, t)?;
                    ensure!(x.offers.insert(a, price_minor).is_none(), "already_offered");
                }
                Withdraw { .. } if x.stage == Stage::Open && !buyer => {
                    ensure!(x.offers.remove(&a).is_some(), "no_offer");
                }
                Select { worker, .. } if buyer && x.stage == Stage::Open && active => {
                    let offer = *x
                        .offers
                        .get(&worker)
                        .ok_or_else(|| anyhow::anyhow!("no_offer"))?;
                    can_start(w, &x, worker, offer, t)?;
                    ensure!(w.residents[&a].cash_minor >= offer, "funds");
                    x.terms.price_minor = offer;
                    x.worker = Some(worker);
                    x.stage = Working;
                }
                Outline { weights, .. } if seller && x.stage == Working && active => {
                    ensure!(weights == x.terms.brief.split.weights(), "wrong_outline");
                    ensure!(t.plus_minutes(MIN_PER_DAY + 45) <= x.due, "too_late");
                    cost = 30;
                    x.outline = Some(weights);
                    x.stage = Preview;
                }
                Approve { advance, .. } if buyer && x.stage == Preview && active => {
                    ensure!(t.plus_minutes(45) <= x.due, "too_late");
                    if advance {
                        transfer = Some(x.transfer(w, t, price / 4, false)?);
                        x.advance_minor = price / 4;
                        x.advance_ref = Some(seq);
                    }
                    x.stage = Approved;
                }
                Submit {
                    for_order,
                    weekly_uah,
                    ..
                } if seller && matches!(x.stage, Approved | Correction) && active => {
                    ensure!(for_order == order, "wrong_document");
                    ensure!(x.weekly_uah != Some(weekly_uah), "unchanged");
                    cost = if x.revised { 30 } else { 45 };
                    x.weekly_uah = Some(weekly_uah);
                    x.verdict = Some(x.terms.brief.inspect(weekly_uah));
                    x.stage = Submitted;
                }
                Revise { .. }
                    if buyer
                        && x.stage == Submitted
                        && active
                        && !x.revised
                        && x.verdict != Some(Verdict::Matches) =>
                {
                    // Even a free worker needs the next daily session.
                    ensure!(
                        x.ready_at
                            .plus_minutes(MIN_PER_DAY - 45 + 30)
                            .max(t.plus_minutes(30))
                            <= x.due,
                        "too_late"
                    );
                    x.revised = true;
                    x.stage = Correction;
                }
                Accept { .. } if buyer && x.stage == Submitted => {
                    ensure!(x.verdict == Some(Verdict::Matches), "requirements");
                    transfer = Some(x.transfer(w, t, price, true)?);
                    x.stage = Complete;
                    x.payment_ref = Some(seq);
                }
                Dispute { .. }
                    if (buyer || seller)
                        && (x.stage == Submitted
                            || (matches!(x.stage, Approved | Correction) && !active)) =>
                {
                    x.stage = Disputed;
                }
                Resolve { .. } if (buyer || seller) && x.stage == Disputed => {
                    // The accepted outline is the first half of the contract.
                    // A verified final schedule entitles the worker to both halves.
                    let complete = x.verdict == Some(Verdict::Matches);
                    transfer =
                        Some(x.transfer(w, t, if complete { price } else { price / 2 }, true)?);
                    x.stage = if complete { Complete } else { Partial };
                    x.payment_ref = Some(seq);
                }
                Cancel { .. }
                    if (buyer || seller) && matches!(x.stage, Stage::Open | Working | Preview) =>
                {
                    x.stage = Cancelled;
                }
                Review { stars, .. } if buyer && matches!(x.stage, Complete | Partial) => {
                    ensure!(
                        x.stars.is_none() && (1..=5).contains(&stars),
                        "invalid_review"
                    );
                    x.stars = Some(stars);
                }
                _ => bail!("wrong_role_stage_or_deadline"),
            }
            if cost > 0 {
                let minutes = i64::from(cost);
                ensure!(free(w, a, t, minutes), "busy");
                ensure!(
                    candidate(w, a, t, price)?.skill >= x.terms.brief.min_skill,
                    "skill"
                );
                x.ready_at = t.plus_minutes(minutes);
                ensure!(x.ready_at <= x.due, "too_late");
            }
            Update::Card(x)
        }
    };
    Ok(Decision {
        update,
        cost,
        transfer,
    })
}
