//! Opt-in, local R6 subscriptions. Dates and balances come from the world;
//! the receipts below are the *only* state transitions for this module.
mod desk;
use crate::{
    model::Marital,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, bail, ensure};
pub use desk::{Desk, Receipt};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

type Id = u32;
type Seq = i64;
const MAX_PRICE: i64 = 100_000_000;
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Media,
    Saas,
    Club,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Tier {
    Single,
    Family,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Offer {
        service: Service,
        single_minor: i64,
        family_minor: i64,
        trial_days: u8,
    },
    Start {
        offer: Seq,
        tier: Tier,
    },
    Next {
        subscription: Seq,
        due: i64,
        tier: Tier,
    },
    Cancel {
        subscription: Seq,
        due: i64,
    },
    Renew {
        subscription: Seq,
        due: i64,
    },
    Invite {
        subscription: Seq,
        person: Id,
    },
    Accept {
        subscription: Seq,
    },
    Leave {
        subscription: Seq,
    },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: Seq,
    pub expected_minute: i64,
    pub actor: Id,
    pub quote_minor: i64,
    pub action: Action,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub seq: Seq,
    pub request: Request,
    pub recipient: Option<Id>,
    pub amount_minor: i64,
    pub through: Option<SimTime>,
}
#[derive(Clone, Debug, Serialize)]
struct Offer {
    owner: Id,
    service: Service,
    single_minor: i64,
    family_minor: i64,
    trial_days: u8,
}
impl Offer {
    fn price(&self, t: Tier) -> i64 {
        match t {
            Tier::Single => self.single_minor,
            Tier::Family => self.family_minor,
        }
    }
}
#[derive(Clone, Debug, Serialize)]
struct Sub {
    buyer: Id,
    offer: Seq,
    tier: Tier,
    due: SimTime,
    anchor: u32,
    next: Option<Tier>,
    invited: BTreeSet<Id>,
    members: BTreeSet<Id>,
}
#[derive(Clone, Debug, Default, Serialize)]
pub struct Book {
    seal: u64,
    // Only these subscriptions carry grants that can change on family events.
    with_seats: BTreeSet<Seq>,
    last_minute: i64,
    offers: BTreeMap<Seq, Offer>,
    subs: BTreeMap<Seq, Sub>,
    processed: BTreeMap<String, Seq>,
}
pub(crate) const SEAL: &str = "subscriptions.v1.seal";
impl Book {
    fn advanced_seal(&self, record: &Record) -> u64 {
        crate::rng::mix(
            self.seal,
            crate::rng::fnv1a(&serde_json::to_vec(record).expect("serializable receipt")),
        )
    }
    pub(crate) fn verify_seal(&self, value: Option<String>) -> Result<()> {
        ensure!(
            value == (!self.is_empty()).then(|| self.seal.to_string()),
            "subscription seal differs"
        );
        Ok(())
    }
    pub fn is_empty(&self) -> bool {
        self.offers.is_empty()
    }
}
fn alive(w: &World, id: Id) -> bool {
    w.residents.get(&id).is_some_and(|r| r.alive && !r.real)
}
fn family(w: &World, a: Id, b: Id) -> bool {
    if a == b {
        return false;
    }
    let (Some(x), Some(y)) = (w.residents.get(&a), w.residents.get(&b)) else {
        return false;
    };
    !x.real
        && !y.real
        && x.alive
        && y.alive
        && ((x.partner == Some(b)
            && y.partner == Some(a)
            && x.marital == Marital::Married
            && y.marital == Marital::Married)
            || x.mother == Some(b)
            || x.father == Some(b)
            || y.mother == Some(a)
            || y.father == Some(a))
}
/// Use the original billing day, not the previously clipped February date.
fn next_month(t: SimTime, anchor: u32) -> Result<SimTime> {
    let (y, m, _) = t.ymd();
    ensure!(
        (1..=31).contains(&anchor) && (y < 9999 || y == 9999 && m < 12),
        "calendar limit"
    );
    let (ny, nm) = if m == 12 { (y + 1, 1) } else { (y, m + 1) };
    let after = if nm == 12 {
        SimTime::from_ymd(ny + 1, 1, 1)
    } else {
        SimTime::from_ymd(ny, nm + 1, 1)
    };
    Ok(
        SimTime::from_ymd(ny, nm, anchor.min(after.plus_days(-1).ymd().2))
            .plus_minutes(t.minute_of_day()),
    )
}
fn check_key(s: &str) -> bool {
    (1..=80).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"-_.".contains(&c))
}
fn sub(w: &World, s: Seq) -> Result<(&Sub, &Offer)> {
    let a = w
        .subscriptions
        .subs
        .get(&s)
        .ok_or_else(|| anyhow::anyhow!("unknown subscription"))?;
    Ok((a, &w.subscriptions.offers[&a.offer]))
}
impl Record {
    pub fn verify(&self, w: &World, seq: Seq, at: SimTime) -> Result<()> {
        ensure!(
            *self == prepare(w, seq, at, &self.request)?,
            "receipt differs from authoritative result"
        );
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World) {
        let r = &self.request;
        let t = SimTime(r.expected_minute);
        if let Some(seller) = self.recipient {
            w.residents.get_mut(&r.actor).unwrap().cash_minor -= self.amount_minor;
            w.residents.get_mut(&seller).unwrap().cash_minor += self.amount_minor;
        }
        let b = &mut w.subscriptions;
        match r.action {
            Action::Offer {
                service,
                single_minor,
                family_minor,
                trial_days,
            } => {
                b.offers.insert(
                    self.seq,
                    Offer {
                        owner: r.actor,
                        service,
                        single_minor,
                        family_minor,
                        trial_days,
                    },
                );
            }
            Action::Start { offer, tier } => {
                let due = self.through.unwrap();
                let anchor = if b.offers[&offer].trial_days > 0 {
                    due.ymd().2
                } else {
                    t.ymd().2
                };
                b.subs.insert(
                    self.seq,
                    Sub {
                        buyer: r.actor,
                        offer,
                        tier,
                        due,
                        anchor,
                        next: None,
                        invited: BTreeSet::new(),
                        members: BTreeSet::new(),
                    },
                );
            }
            Action::Next {
                subscription, tier, ..
            } => b.subs.get_mut(&subscription).unwrap().next = Some(tier),
            Action::Cancel { subscription, .. } => {
                b.subs.get_mut(&subscription).unwrap().next = None
            }
            Action::Renew { subscription, .. } => {
                let s = b.subs.get_mut(&subscription).unwrap();
                if t > s.due {
                    s.anchor = t.ymd().2;
                    s.members.clear();
                    s.invited.clear();
                }
                s.due = self.through.unwrap();
                s.tier = s.next.take().unwrap();
                if s.tier == Tier::Single {
                    s.invited.clear();
                    s.members.clear();
                }
            }
            Action::Invite {
                subscription,
                person,
            } => {
                b.subs
                    .get_mut(&subscription)
                    .unwrap()
                    .invited
                    .insert(person);
            }
            Action::Accept { subscription } => {
                let s = b.subs.get_mut(&subscription).unwrap();
                s.invited.remove(&r.actor);
                s.members.insert(r.actor);
            }
            Action::Leave { subscription } => {
                let s = b.subs.get_mut(&subscription).unwrap();
                s.invited.remove(&r.actor);
                s.members.remove(&r.actor);
            }
        }
        if let Action::Invite { subscription, .. }
        | Action::Accept { subscription }
        | Action::Leave { subscription }
        | Action::Renew { subscription, .. } = r.action
        {
            let s = &b.subs[&subscription];
            if s.invited.is_empty() && s.members.is_empty() {
                b.with_seats.remove(&subscription);
            } else {
                b.with_seats.insert(subscription);
            }
        }
        b.seal = b.advanced_seal(self);
        b.last_minute = t.0;
        b.processed.insert(r.request_id.clone(), self.seq);
    }
}
fn prepare(w: &World, seq: Seq, t: SimTime, r: &Request) -> Result<Record> {
    ensure!(
        seq > 0
            && r.expected_revision == seq - 1
            && r.expected_minute == t.0
            && t >= w.start
            && t.0 >= w.subscriptions.last_minute
            && t <= SimTime::from_ymd(9999, 12, 31),
        "stale quote or clock"
    );
    ensure!(
        check_key(&r.world_id)
            && check_key(&r.request_id)
            && !w.subscriptions.processed.contains_key(&r.request_id),
        "invalid/used request"
    );
    ensure!(alive(w, r.actor), "resident unavailable");
    let person = &w.residents[&r.actor];
    ensure!(
        crate::life::available(person, t)
            && (matches!(r.action, Action::Accept { .. } | Action::Leave { .. })
                || person.age(t) >= 18),
        "resident unavailable"
    );
    ensure!(
        !w.paths
            .get(&r.actor)
            .is_some_and(|p| p.booking.as_ref().is_some_and(|b| b.when == t)
                || p.history
                    .iter()
                    .any(|a| a.at <= t && t.0 - a.at.0 < a.minutes)),
        "resident busy"
    );
    let mut amount = 0;
    let mut seller = None;
    let mut through = None;
    let mut authorization = 0;
    match r.action {
        Action::Offer {
            single_minor,
            family_minor,
            trial_days,
            ..
        } => {
            ensure!(
                (1..=MAX_PRICE).contains(&single_minor)
                    && (1..=MAX_PRICE).contains(&family_minor)
                    && trial_days <= 31,
                "invalid terms"
            );
        }
        Action::Start { offer, tier } => {
            let o = w
                .subscriptions
                .offers
                .get(&offer)
                .ok_or_else(|| anyhow::anyhow!("unknown offer"))?;
            ensure!(
                r.actor != o.owner
                    && alive(w, o.owner)
                    && !w
                        .subscriptions
                        .subs
                        .values()
                        .any(|s| s.buyer == r.actor && s.offer == offer),
                "unavailable or already started"
            );
            through = Some(if o.trial_days == 0 {
                amount = o.price(tier);
                seller = Some(o.owner);
                next_month(t, t.ymd().2)?
            } else {
                t.plus_days(o.trial_days.into())
            });
        }
        Action::Next {
            subscription,
            due,
            tier,
        } => {
            let (s, o) = sub(w, subscription)?;
            ensure!(
                r.actor == s.buyer && due == s.due.0 && alive(w, o.owner) && s.next != Some(tier),
                "not current terms"
            );
            authorization = o.price(tier);
        }
        Action::Cancel { subscription, due } => {
            let (s, _) = sub(w, subscription)?;
            ensure!(
                r.actor == s.buyer && due == s.due.0 && s.next.is_some(),
                "cannot cancel"
            );
        }
        Action::Renew { subscription, due } => {
            let (s, o) = sub(w, subscription)?;
            ensure!(
                r.actor == s.buyer && alive(w, o.owner) && s.due.0 == due && t >= s.due,
                "wrong payer, not due, or old period"
            );
            let tier = s.next.ok_or_else(|| anyhow::anyhow!("not authorized"))?;
            amount = o.price(tier);
            seller = Some(o.owner);
            through = Some(next_month(
                t,
                if t == s.due { s.anchor } else { t.ymd().2 },
            )?);
        }
        Action::Invite {
            subscription,
            person,
        } => {
            let (s, o) = sub(w, subscription)?;
            ensure!(
                s.buyer == r.actor
                    && s.tier == Tier::Family
                    && alive(w, o.owner)
                    && t < s.due
                    && family(w, r.actor, person)
                    && !s.invited.contains(&person)
                    && !s.members.contains(&person)
                    && s.invited.len() + s.members.len() < 5,
                "cannot share"
            );
        }
        Action::Accept { subscription } => {
            let (s, o) = sub(w, subscription)?;
            ensure!(
                alive(w, o.owner)
                    && s.tier == Tier::Family
                    && t < s.due
                    && s.invited.contains(&r.actor)
                    && family(w, s.buyer, r.actor),
                "no current invitation"
            );
        }
        Action::Leave { subscription } => {
            let (s, _) = sub(w, subscription)?;
            ensure!(
                s.members.contains(&r.actor) || s.invited.contains(&r.actor),
                "not a member"
            );
        }
    }
    ensure!(
        through.is_none_or(|v| v <= SimTime::from_ymd(9999, 12, 31)),
        "calendar limit"
    );
    ensure!(
        r.quote_minor
            == if authorization > 0 {
                authorization
            } else {
                amount
            },
        "quote changed"
    );
    if let Some(payee) = seller {
        ensure!(
            amount > 0 && w.residents[&r.actor].cash_minor >= amount,
            "insufficient funds"
        );
        ensure!(
            w.residents[&payee].cash_minor.checked_add(amount).is_some(),
            "payee balance overflow"
        );
    }
    Ok(Record {
        seq,
        request: r.clone(),
        amount_minor: amount,
        recipient: seller,
        through,
    })
}
/// Invalidate accepted seats and pending invitations at the relationship
/// transition itself: marrying again does not restore a historical grant.
pub(crate) fn prune(w: &mut World) {
    let mut gone = Vec::new();
    for id in &w.subscriptions.with_seats {
        let s = &w.subscriptions.subs[id];
        for &p in s.members.iter().chain(&s.invited) {
            if !family(w, s.buyer, p) {
                gone.push((*id, p));
            }
        }
    }
    for (id, p) in gone {
        let s = w.subscriptions.subs.get_mut(&id).unwrap();
        s.members.remove(&p);
        s.invited.remove(&p);
        if s.invited.is_empty() && s.members.is_empty() {
            w.subscriptions.with_seats.remove(&id);
        }
    }
}
pub fn access(w: &World, subscription: Seq, person: Id) -> bool {
    let Ok((s, o)) = sub(w, subscription) else {
        return false;
    };
    alive(w, person)
        && alive(w, s.buyer)
        && alive(w, o.owner)
        && w.now < s.due
        && (person == s.buyer
            || s.tier == Tier::Family && s.members.contains(&person) && family(w, s.buyer, person))
}
pub fn calendar(w: &World, actor: Id) -> Vec<serde_json::Value> {
    let mut rows:Vec<_>=w.subscriptions.subs.iter().filter(|(_,s)|s.buyer==actor).map(|(id,s)|{
        let o=&w.subscriptions.offers[&s.offer];(s.due,*id,serde_json::json!({"subscription":id,"offer":s.offer,"service":o.service,
        "access_now":access(w,*id,actor),"tier":s.tier,"through_exclusive":s.due.0,"due_date":s.due.to_string(),
        "authorized_next_tier":s.next,"authorized_next_minor":s.next.map(|t|o.price(t)).unwrap_or(0),
        "requires_confirmation":true,"currency":"UAH"}))}).collect();
    rows.sort_by_key(|v| (v.0, v.1));
    rows.into_iter().map(|x| x.2).collect()
}

#[cfg(test)]
mod tests;
