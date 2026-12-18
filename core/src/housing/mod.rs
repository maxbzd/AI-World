//! Fictional housing exchange. Offers and reservations are projections of the R6
//! log, not accounts. A stay is a right of occupancy, never a transfer of title.
use crate::{
    assets::Property,
    model::Primitive,
    rng::{fnv1a, mix},
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

mod desk;
pub use desk::{Catalog, Outcome, search, submit};

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Airbnb,
    Booking,
    Classifieds,
}

impl Service {
    pub fn label(self) -> &'static str {
        match self {
            Self::Airbnb => "Airbnb",
            Self::Booking => "Booking.com",
            Self::Classifieds => "Объявления",
        }
    }
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Stay {
    Visit,
    Move,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Dates {
    pub start: SimTime,
    pub end: SimTime,
}

impl Dates {
    fn nights(self, now: SimTime, stay: Stay) -> Result<i64> {
        ensure!(
            self.start > now
                && self.start < self.end
                && self.end <= SimTime::from_ymd(9999, 12, 31)
                && self.start.minute_of_day() == 0
                && self.end.minute_of_day() == 0,
            "Выберите будущие даты заезда и выезда"
        );
        let n = (self.end.0 - self.start.0) / MIN_PER_DAY;
        match stay {
            Stay::Visit => ensure!(n <= 27, "Гостевой срок до 27 ночей"),
            // Whole months, so there is exactly one rent bill at each R6 month boundary.
            Stay::Move => ensure!(
                n <= 366 && self.start.ymd().2 == 1 && self.end.ymd().2 == 1,
                "Переезд: от первого до первого числа, максимум год"
            ),
        }
        Ok(n)
    }

    fn overlaps(self, other: Self) -> bool {
        self.start < other.end && other.start < self.end
    }
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Terms {
    pub service: Service,
    pub stay: Stay,
    pub nightly_minor: i64,
    pub deposit_minor: i64,
}

impl Terms {
    fn validate(self) -> Result<()> {
        ensure!(
            (1..=100_000_000).contains(&self.nightly_minor)
                && (0..=1_000_000_000).contains(&self.deposit_minor),
            "Цена или залог вне диапазона"
        );
        Ok(())
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Filter {
    pub dates: Dates,
    pub stay: Stay,
    pub city: Option<String>,
    pub district: Option<String>,
    pub service: Option<Service>,
    /// Upfront, INCLUDING the refundable deposit.
    pub max_total_minor: Option<i64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Quote {
    pub listing: i64,
    pub terms: Terms,
    pub dates: Dates,
    pub city: String,
    pub district: String,
    pub kind: String,
    pub rent_minor: i64,
    pub total_minor: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    List { property: u32, terms: Terms },
    Withdraw { listing: i64 },
    Reserve { quote: Quote },
    Cancel { booking: i64 },
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub now_minute: SimTime,
    pub action: Action,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Step {
    Arrive,
    FailedArrival,
    Depart,
}

/// Only these facts round-trip through SQLite. Cash and occupancy changes
/// are derived again on load; no arbitrary delta can be supplied.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Record {
    Order {
        request: Request,
        actor_change_minor: i64,
    },
    Boundary {
        booking: i64,
        step: Step,
        recipient: u32,
        paid_minor: i64,
    },
}

#[derive(Debug, Clone, Serialize)]
struct Offer {
    owner: u32,
    property: u32,
    acquired: SimTime,
    city: String,
    district: String,
    kind: String,
    terms: Terms,
}

fn dwelling(r: &Resident, property: u32, t: SimTime) -> Result<&Property> {
    let mut found = r.properties.iter().filter(|p| p.id == property);
    let p = found.next().context("Нет права сдавать это жильё")?;
    ensure!(
        property > 0
            && found.next().is_none()
            && r.alive
            && r.age(t) >= 18
            && !r.real
            && matches!(p.kind.as_str(), "flat" | "flat2" | "house")
            && p.bought_at <= t
            && p.loan.is_none()
            && p.rent_minor == 0
            && p.vacant_months == 0
            && !p.city.is_empty()
            && !p.district.is_empty(),
        "Это помещение недоступно"
    );
    Ok(p)
}

impl Offer {
    fn valid(&self, w: &World, t: SimTime) -> bool {
        w.residents
            .get(&self.owner)
            .and_then(|r| dwelling(r, self.property, t).ok())
            .is_some_and(|p| {
                p.bought_at == self.acquired
                    && p.city == self.city
                    && p.district == self.district
                    && p.kind == self.kind
            })
    }

    fn quote(&self, w: &World, t: SimTime, listing: i64, dates: Dates) -> Result<Quote> {
        let nights = dates.nights(t, self.terms.stay)?;
        ensure!(
            self.valid(w, t)
                && !w
                    .housing
                    .bookings
                    .values()
                    .any(|b| b.offer.owner == self.owner
                        && b.offer.property == self.property
                        && b.quote.dates.overlaps(dates)),
            "Жильё недоступно на эти даты"
        );
        let rent_minor = self
            .terms
            .nightly_minor
            .checked_mul(nights)
            .context("Цена")?;
        Ok(Quote {
            listing,
            terms: self.terms,
            dates,
            city: self.city.clone(),
            district: self.district.clone(),
            kind: self.kind.clone(),
            rent_minor,
            total_minor: rent_minor
                .checked_add(self.terms.deposit_minor)
                .context("Залог")?,
        })
    }
}

#[derive(Debug, Clone, Serialize)]
struct Booking {
    guest: u32,
    offer: Offer,
    quote: Quote,
    previous: Option<String>,
}

#[derive(Debug, Default, Clone)]
pub struct Housing {
    pub(crate) seal: Option<u64>,
    offers: BTreeMap<i64, Offer>,
    bookings: BTreeMap<i64, Booking>,
    // Aggregate result: one immutable command per idempotency key.
    receipts: BTreeMap<String, (i64, Request, i64)>,
}

fn visitor(r: &Resident, t: SimTime, offer: &Offer) -> bool {
    !r.owns_home
        && !r.real
        && crate::life::available(r, t)
        && r.age(t) >= 18
        && r.away_now(t).is_none()
        && r.id != offer.owner
        && r.city == offer.city
        && (offer.terms.stay != Stay::Move || r.district != offer.district)
}

fn busy(w: &World, id: u32, t: SimTime) -> bool {
    w.paths
        .get(&id)
        .and_then(|p| p.booking.as_ref())
        .is_some_and(|b| {
            // Do not displace an existing R6 meeting.
            b.when.0.abs_diff(t.0) < 60
        })
}

pub(crate) const SEAL: &str = "housing.v1.seal";

impl Housing {
    // A checksum for accidental deletion/substitution, not authentication.
    // One scalar in meta, committed atomically with the corresponding event.
    pub(crate) fn chain(&self, t: SimTime, record: &Record) -> u64 {
        mix(
            self.seal.unwrap_or(158),
            fnv1a(&serde_json::to_vec(&(t, record)).expect("typed housing event")),
        )
    }

    pub(crate) fn fingerprint(&self, original: u64) -> u64 {
        if self.receipts.is_empty() {
            return original;
        }
        // File/session scope is not a physical state variable.
        let requests: Vec<_> = self
            .receipts
            .values()
            .map(|(seq, r, amt)| (seq, &r.request_id, r.actor, r.now_minute, &r.action, amt))
            .collect();
        let state = serde_json::to_vec(&(&self.offers, &self.bookings, requests))
            .expect("housing projection");
        mix(original, fnv1a(&state))
    }

    // The deceased cannot offer their former property if later revived.
    // Unstarted stays are refunded, and the dead guest's deposit rejoins
    // their wallet BEFORE R6 computes the estate. An active lease survives
    // its original owner's death and follows the actual bequest below.
    pub(crate) fn close_for(&mut self, residents: &mut BTreeMap<u32, Resident>, id: u32) {
        self.offers.retain(|_, a| a.owner != id);
        self.bookings.retain(|_, b| {
            if b.guest != id && (b.offer.owner != id || b.previous.is_some()) {
                return true;
            }
            let amount = if b.previous.is_none() {
                b.quote.total_minor
            } else {
                b.quote.terms.deposit_minor
            };
            if let Some(guest) = residents.get_mut(&b.guest)
                && let Some(cash) = guest.cash_minor.checked_add(amount)
            {
                guest.cash_minor = cash;
                guest.life.peak_cash = guest.life.peak_cash.max(cash);
                return false;
            }
            true // never drop a claim if the wallet cannot receive it
        });
    }

    pub(crate) fn inherited(&mut self, from: u32, old: u32, to: u32, new: u32) {
        for b in self
            .bookings
            .values_mut()
            .filter(|b| b.offer.owner == from && b.offer.property == old)
        {
            b.offer.owner = to;
            b.offer.property = new;
        }
    }

    pub(crate) fn retire(&mut self, id: u32, pid: u32) {
        self.offers
            .retain(|_, a| a.owner != id || a.property != pid);
    }

    fn quotes(&self, w: &World, filter: &Filter) -> Result<Vec<Quote>> {
        filter.dates.nights(w.now, filter.stay)?;
        let mut rows: Vec<_> = self
            .offers
            .iter()
            .filter(|(_, a)| {
                a.terms.stay == filter.stay
                    && filter.service.is_none_or(|s| s == a.terms.service)
                    && filter.city.as_ref().is_none_or(|s| s == &a.city)
                    && filter.district.as_ref().is_none_or(|s| s == &a.district)
            })
            .filter_map(|(id, a)| a.quote(w, w.now, *id, filter.dates).ok())
            .filter(|q| filter.max_total_minor.is_none_or(|v| q.total_minor <= v))
            .collect();
        rows.sort_by_key(|q| (q.total_minor, q.listing));
        Ok(rows)
    }

    fn change(&self, w: &World, t: SimTime, revision: i64, r: &Request) -> Result<i64> {
        ensure!(
            r.expected_revision == revision && r.now_minute == t,
            "Мир изменился: обновите условия"
        );
        ensure!(
            r.request_id.len() <= 96
                && !r.request_id.is_empty()
                && r.request_id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b))
                && !self.receipts.contains_key(&r.request_id),
            "Новый идентификатор запроса обязателен"
        );
        ensure!(
            r.world_id.len() == 16 && r.world_id.bytes().all(|b| b.is_ascii_hexdigit()),
            "Нет мира"
        );
        let me = w.residents.get(&r.actor).context("Житель недоступен")?;
        ensure!(
            r.actor != 0 && me.alive && !me.real && me.age(t) >= 18,
            "Недоступно для этого жителя"
        );
        match &r.action {
            Action::List { property, terms } => {
                dwelling(me, *property, t)?;
                terms.validate()?;
                ensure!(
                    !self.offers.values().any(|a| a.owner == me.id
                        && a.property == *property
                        && a.terms.service == terms.service
                        && a.valid(w, t)),
                    "Сначала снимите объявление"
                );
                Ok(0)
            }
            Action::Withdraw { listing } => {
                ensure!(
                    self.offers.get(listing).is_some_and(|a| a.owner == me.id),
                    "Нет права снять объявление"
                );
                Ok(0)
            }
            Action::Reserve { quote } => {
                let a = self
                    .offers
                    .get(&quote.listing)
                    .context("Объявление снято")?;
                let actual = a.quote(w, t, quote.listing, quote.dates)?;
                ensure!(actual == *quote, "Подтвердите точные условия заново");
                ensure!(
                    visitor(me, t, a) && !busy(w, me.id, quote.dates.start),
                    "Только свободный взрослый наниматель в том же городе, без выселения"
                );
                ensure!(
                    !self
                        .bookings
                        .values()
                        .any(|b| b.guest == me.id && b.quote.dates.overlaps(quote.dates)),
                    "Уже есть бронь гостя на эти даты"
                );
                ensure!(
                    me.cash_minor >= actual.total_minor,
                    "Недостаточно средств с учётом залога"
                );
                Ok(-actual.total_minor)
            }
            Action::Cancel { booking } => {
                let b = self
                    .bookings
                    .get(booking)
                    .context("Нельзя отменить бронь")?;
                ensure!(
                    b.guest == me.id && b.previous.is_none() && t < b.quote.dates.start,
                    "Нельзя отменить бронь"
                );
                me.cash_minor
                    .checked_add(b.quote.total_minor)
                    .context("Лимит возврата")?;
                Ok(b.quote.total_minor)
            }
        }
    }

    pub(crate) fn reserved(&self, owner: u32, property: u32) -> bool {
        self.bookings
            .values()
            .any(|b| b.offer.owner == owner && b.offer.property == property)
    }
    pub(crate) fn replaces_rent(&self, r: &Resident, t: SimTime) -> bool {
        self.bookings.values().any(|b| {
            b.guest == r.id
                && b.previous.is_some()
                && b.quote.terms.stay == Stay::Move
                && t >= b.quote.dates.start
                && t < b.quote.dates.end
                && r.city == b.quote.city
                && r.district == b.quote.district
        })
    }
    pub(crate) fn blocks(&self, actor: u32, p: &Primitive) -> bool {
        if self.bookings.is_empty() {
            return false;
        }
        if let Primitive::SellProperty { id }
        | Primitive::RentOut { id }
        | Primitive::MoveInto { id } = p
            && self.reserved(actor, *id)
        {
            return true;
        }
        matches!(
            p,
            Primitive::BuyHome { .. }
                | Primitive::Move { .. }
                | Primitive::MoveInto { .. }
                | Primitive::Relocate { .. }
        ) && self
            .bookings
            .values()
            .any(|b| b.guest == actor && b.previous.is_some())
    }

    // Checkout precedes arrival at a shared boundary. The stable tie-break is
    // the original reservation seq, not an app or resident label.
    pub(crate) fn next(&self, w: &World, until: SimTime) -> Result<Option<(SimTime, Record)>> {
        let first = self
            .bookings
            .iter()
            .map(|(&seq, b)| {
                if b.previous.is_some() {
                    (b.quote.dates.end, false, seq)
                } else {
                    (b.quote.dates.start, true, seq)
                }
            })
            .min();
        let Some((t, arrival, booking)) = first.filter(|(at, ..)| *at <= until) else {
            return Ok(None);
        };
        let b = &self.bookings[&booking];
        let guest = &w.residents[&b.guest];
        let (step, recipient, paid_minor) = if !arrival {
            (Step::Depart, b.guest, b.quote.terms.deposit_minor)
        } else if b.offer.valid(w, t)
            && visitor(guest, t, &b.offer)
            && !busy(w, guest.id, t)
            && w.residents[&b.offer.owner]
                .cash_minor
                .checked_add(b.quote.rent_minor)
                .is_some()
        {
            (Step::Arrive, b.offer.owner, b.quote.rent_minor)
        } else {
            (Step::FailedArrival, b.guest, b.quote.total_minor)
        };
        w.residents[&recipient]
            .cash_minor
            .checked_add(paid_minor)
            .context("Лимит расчёта")?;
        Ok(Some((
            t,
            Record::Boundary {
                booking,
                step,
                recipient,
                paid_minor,
            },
        )))
    }
}

pub(crate) fn check(w: &World, seq: i64, t: SimTime, record: &Record) -> Result<()> {
    let due = w.housing.next(w, t)?;
    match record {
        Record::Order {
            request,
            actor_change_minor,
        } => {
            ensure!(
                due.is_none() && w.housing.change(w, t, seq - 1, request)? == *actor_change_minor,
                "Повреждён расчёт брони"
            );
        }
        Record::Boundary { .. } => ensure!(
            due.is_some_and(|(at, r)| at == t && &r == record),
            "Повреждён срок или расчёт заселения"
        ),
    }
    Ok(())
}

pub(crate) fn apply(w: &mut World, t: SimTime, record: &Record) {
    // World::apply is also used directly by read-only projections. Reject
    // malformed/unvalidated records there rather than indexing bad IDs.
    let seq = match record {
        Record::Order { request, .. } => {
            let Some(seq) = request.expected_revision.checked_add(1).filter(|x| *x > 0) else {
                return;
            };
            seq
        }
        Record::Boundary { .. } => 1,
    };
    if check(w, seq, t, record).is_err() {
        return;
    }
    let h = &mut w.housing;
    h.seal = Some(h.chain(t, record));
    match record {
        Record::Order {
            request: r,
            actor_change_minor,
        } => {
            let seq = r.expected_revision + 1;
            let me = w.residents.get_mut(&r.actor).expect("checked resident");
            me.cash_minor += *actor_change_minor;
            me.life.peak_cash = me.life.peak_cash.max(me.cash_minor);
            h.receipts
                .insert(r.request_id.clone(), (seq, r.clone(), *actor_change_minor));
            match &r.action {
                Action::List { property, terms } => {
                    let p = me
                        .properties
                        .iter()
                        .find(|p| p.id == *property)
                        .expect("checked property");
                    h.offers.insert(
                        seq,
                        Offer {
                            owner: r.actor,
                            property: *property,
                            terms: *terms,
                            acquired: p.bought_at,
                            city: p.city.clone(),
                            district: p.district.clone(),
                            kind: p.kind.clone(),
                        },
                    );
                }
                Action::Withdraw { listing } => {
                    h.offers.remove(listing);
                }
                Action::Reserve { quote } => {
                    h.bookings.insert(
                        seq,
                        Booking {
                            guest: r.actor,
                            offer: h.offers[&quote.listing].clone(),
                            quote: quote.clone(),
                            previous: None,
                        },
                    );
                }
                Action::Cancel { booking } => {
                    h.bookings.remove(booking);
                }
            }
        }
        Record::Boundary {
            booking,
            step,
            recipient,
            paid_minor,
        } => {
            let payee = w.residents.get_mut(recipient).expect("checked recipient");
            payee.cash_minor += *paid_minor;
            payee.life.peak_cash = payee.life.peak_cash.max(payee.cash_minor);
            match step {
                Step::Arrive => {
                    let b = h.bookings.get_mut(booking).expect("checked arrival");
                    let guest = w.residents.get_mut(&b.guest).expect("checked guest");
                    b.previous = Some(std::mem::replace(
                        &mut guest.district,
                        b.quote.district.clone(),
                    ));
                    if b.quote.terms.stay == Stay::Move {
                        guest.life.moves += 1;
                    }
                }
                Step::Depart | Step::FailedArrival => {
                    let b = h.bookings.remove(booking).expect("checked departure");
                    let guest = w.residents.get_mut(&b.guest).expect("checked guest");
                    // Never overwrite a later God move, ownership or legal status change.
                    if let Some(prior) = b.previous
                        && b.quote.terms.stay == Stay::Visit
                        && !guest.owns_home
                        && guest.alive
                        && guest.city == b.quote.city
                        && guest.district == b.quote.district
                    {
                        guest.district = prior;
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn grid_uses_the_same_conflict_predicate_as_the_real_calendar() {
        let mut n = 0;
        let mut conflicts = 0;
        let interval = |a, b| Dates {
            start: SimTime(a * MIN_PER_DAY),
            end: SimTime(b * MIN_PER_DAY),
        };
        for a in 0..6 {
            for b in (a + 1)..=6 {
                for x in 0..6 {
                    for y in (x + 1)..=6 {
                        let oracle = (a..b).any(|night| (x..y).contains(&night));
                        assert_eq!(interval(a, b).overlaps(interval(x, y)), oracle);
                        n += 1;
                        conflicts += i64::from(oracle);
                    }
                }
            }
        }
        assert_eq!((n, conflicts), (441, 301));
    }
}
