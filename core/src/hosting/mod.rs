//! Private, opt-in hosting service. All traffic is aggregate game data.
//! There are no URLs, scripts, sockets, real accounts, or real payments here.
use crate::{
    model::ResidentId,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

mod journal;
pub use journal::*;

const WINDOW: i64 = 10;
const MAX: i64 = (1 << 53) - 1;

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Tariff {
    Start,
    Plus,
}

impl Tariff {
    pub fn price_minor(self) -> i64 {
        match self {
            Self::Start => 1200,
            Self::Plus => 3600,
        }
    }
    pub fn capacity(self) -> u32 {
        match self {
            Self::Start => 8,
            Self::Plus => 32,
        }
    }
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    /// New or expired lease. Never silently renew an active one.
    Rent {
        tariff: Tariff,
        quoted_minor: i64,
    },
    /// Charge the rounded-up difference on the *remaining* term only.
    Upgrade {
        quoted_minor: i64,
    },
    /// Attested aggregate demand, not a list of individuals or clients.
    Demand {
        requests: u32,
    },
    /// Start delivery of a service request. No sale or second debit here.
    StartOrder,
    Deliver {
        order_id: i64,
    },
    Cancel {
        order_id: i64,
    },
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub actor: Option<ResidentId>,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub site_id: u64,
    pub version: u64,
    pub action: Action,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum State {
    Pending,
    Delivered,
    Cancelled,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Delivery {
    pub order_id: i64,
    pub state: State,
    pub source_version: u64,
    pub changed_seq: i64,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum Availability {
    Unhosted,
    Expired,
    Full { retry_at: i64 },
    Online,
}

#[derive(Debug, Clone, Copy, Serialize, PartialEq, Eq)]
pub struct Panel {
    pub tariff: Tariff,
    pub until_minute: i64,
    pub served_in_window: u32,
    pub upgrade_minor: Option<i64>,
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct View {
    pub revision: i64,
    pub availability: Availability,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub owner_panel: Option<Panel>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub order: Option<Delivery>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub(crate) struct Projection {
    sites: BTreeMap<u64, Lease>,
    deliveries: BTreeMap<i64, Envelope>,
    // Derived from deliveries at replay. A seek never scans other sites.
    #[serde(skip)]
    inbox: BTreeSet<(u64, u32, u32, i64)>,
    // Watermark of accepted R6 hosting facts, not an independent clock.
    last_minute: Option<i64>,
    // Exact lookup, including after a reload. Bodies stay in R6's only journal.
    requests: BTreeMap<String, BTreeMap<String, i64>>,
}

#[derive(Debug, Clone, Serialize)]
struct Envelope {
    site_id: u64,
    buyer: u32,
    seller: u32,
    delivery: Delivery,
}

#[derive(Debug, Clone, Serialize)]
struct Lease {
    owner: u32,
    tariff: Tariff,
    until: i64,
    // At most ten aggregate bins, even with u32::MAX arrivals per command.
    load: VecDeque<(i64, u32)>,
}

impl Lease {
    fn live(&self, t: i64) -> impl Iterator<Item = &(i64, u32)> {
        self.load.iter().filter(move |(at, _)| *at > t - WINDOW)
    }
    fn used(&self, t: i64) -> u32 {
        self.live(t).map(|(_, n)| *n).sum()
    }
    fn free(&self, t: i64) -> u32 {
        self.tariff.capacity().saturating_sub(self.used(t))
    }
    fn status(&self, t: i64) -> Availability {
        if t >= self.until {
            return Availability::Expired;
        }
        if self.free(t) > 0 {
            return Availability::Online;
        }
        let mut used = self.used(t);
        for &(at, n) in self.live(t) {
            used -= n;
            if used < self.tariff.capacity() {
                return Availability::Full {
                    retry_at: (at + WINDOW).min(self.until),
                };
            }
        }
        unreachable!("a full lease has live bins")
    }
    fn panel(&self, t: i64) -> Panel {
        let upgrade_minor = (self.tariff == Tariff::Start && t < self.until).then(|| {
            let delta = Tariff::Plus.price_minor() - Tariff::Start.price_minor();
            (delta * (self.until - t) + MIN_PER_DAY - 1) / MIN_PER_DAY
        });
        Panel {
            tariff: self.tariff,
            until_minute: self.until,
            served_in_window: self.used(t),
            upgrade_minor,
        }
    }
    fn consume(&mut self, t: i64, n: u32) {
        while self.load.front().is_some_and(|(at, _)| *at <= t - WINDOW) {
            self.load.pop_front();
        }
        if let Some((at, count)) = self.load.back_mut()
            && *at == t
        {
            *count += n;
        } else {
            self.load.push_back((t, n));
        }
    }
}

fn token(s: &str, request: bool) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b) || request && b == b':')
}

impl Projection {
    pub(crate) fn digest(&self, base: u64) -> u64 {
        if self.requests.is_empty() {
            return base;
        }
        crate::rng::mix(
            base,
            crate::rng::fnv1a(&serde_json::to_vec(self).expect("hosting projection")),
        )
    }
    fn prior(&self, r: &Request) -> Option<i64> {
        self.requests.get(&r.world_id)?.get(&r.request_id).copied()
    }
    fn lease(&self, site: u64, owner: u32) -> Option<&Lease> {
        self.sites.get(&site).filter(|x| x.owner == owner)
    }
    fn inbox(&self, g: Grant<'_>, after: i64) -> Vec<Delivery> {
        let Principal::Resident(actor) = g.principal else {
            return Vec::new();
        };
        let key = |id| (g.site_id, g.owner_id, actor, id);
        self.inbox
            .range(key(after.saturating_add(1))..=key(i64::MAX))
            .take(16)
            .map(|(_, _, _, id)| self.deliveries[id].delivery)
            .collect()
    }

    fn view(&self, g: Grant<'_>, id: Option<i64>) -> View {
        let lease = self.lease(g.site_id, g.owner_id);
        let owner = g.principal == Principal::Resident(g.owner_id);
        let order = id
            .and_then(|key| self.deliveries.get(&key))
            .filter(|x| {
                x.site_id == g.site_id
                    && x.seller == g.owner_id
                    && (g.principal == Principal::Resident(x.buyer)
                        || (owner && x.delivery.state == State::Delivered))
            })
            .map(|x| x.delivery);
        View {
            revision: g.revision,
            availability: lease.map_or(Availability::Unhosted, |l| l.status(g.minute)),
            owner_panel: lease.filter(|_| owner).map(|l| l.panel(g.minute)),
            order,
        }
    }
}

// Only effects reproducible from the old fold, immutable terms and intent
// can be replayed. A stored receipt cannot increase the price or capacity.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(deny_unknown_fields)]
struct Effect {
    amount_minor: i64,
    served: u32,
    delivery: Option<Delivery>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    owner_id: u32,
    request: Request,
    effect: Effect,
}

impl Record {
    fn plan(w: &World, t: SimTime, owner: u32, r: &Request) -> Result<Effect, Reason> {
        use Action::*;
        use Reason::*;
        let p = &w.hosting;
        let at = t.0;
        if !(1..MAX).contains(&r.expected_revision)
            || !(1..=MAX as u64).contains(&r.site_id)
            || !(1..=MAX as u64).contains(&r.version)
            || !token(&r.world_id, false)
            || !token(&r.request_id, true)
            || !(0..=SimTime::from_ymd(9999, 12, 31).0).contains(&at)
            || p.prior(r).is_some()
        {
            return Err(Invalid);
        }
        if r.expected_revision != w.journal_revision
            || r.expected_minute != at
            || p.last_minute.is_some_and(|last| last > at)
        {
            return Err(Stale);
        }
        let adult = |id| {
            w.residents
                .get(&id)
                .is_some_and(|x| x.alive && x.age(t) >= 18)
        };
        if !adult(owner)
            || r.actor.is_some_and(|a| !adult(a))
            || r.actor.is_none() != matches!(r.action, Demand { .. })
        {
            return Err(Unavailable);
        }
        let seq = r.expected_revision + 1;
        let lease = p.lease(r.site_id, owner);
        let mut e = Effect::default();
        let pay = |cost, max| {
            if r.actor != Some(owner) {
                return Err(Unavailable);
            }
            if max != cost {
                return Err(QuoteChanged);
            }
            if w.residents[&owner].cash_minor < cost {
                return Err(InsufficientFunds);
            }
            Ok(cost)
        };
        let free = || {
            let l = lease.ok_or(Unavailable)?;
            if at >= l.until {
                return Err(Expired);
            }
            if l.free(at) == 0 {
                return Err(Overloaded);
            }
            Ok(l.free(at))
        };
        match r.action {
            Rent {
                tariff,
                quoted_minor,
            } => {
                if r.actor != Some(owner) {
                    return Err(Unavailable);
                }
                if lease.is_some_and(|l| at < l.until) {
                    return Err(Conflict);
                }
                e.amount_minor = pay(tariff.price_minor(), quoted_minor)?;
            }
            Upgrade { quoted_minor } => {
                if r.actor != Some(owner) {
                    return Err(Unavailable);
                }
                let price = lease
                    .ok_or(Unavailable)?
                    .panel(at)
                    .upgrade_minor
                    .ok_or(Conflict)?;
                e.amount_minor = pay(price, quoted_minor)?;
            }
            Demand { requests } => {
                if requests == 0 {
                    return Err(Invalid);
                }
                e.served = requests.min(free()?);
            }
            StartOrder => {
                if r.actor == Some(owner) {
                    return Err(Unavailable);
                }
                free()?;
                e.served = 1;
                e.delivery = Some(Delivery {
                    order_id: seq,
                    state: State::Pending,
                    source_version: r.version,
                    changed_seq: seq,
                });
            }
            Deliver { order_id } | Cancel { order_id } => {
                let x = p
                    .deliveries
                    .get(&order_id)
                    .filter(|x| {
                        x.site_id == r.site_id && x.seller == owner && Some(x.buyer) == r.actor
                    })
                    .ok_or(Unavailable)?;
                if x.delivery.state != State::Pending {
                    return Err(Conflict);
                }
                let state = if matches!(r.action, Deliver { .. }) {
                    free()?;
                    e.served = 1;
                    State::Delivered
                } else {
                    State::Cancelled
                };
                e.delivery = Some(Delivery {
                    state,
                    changed_seq: seq,
                    ..x.delivery
                });
            }
        }
        Ok(e)
    }

    pub(crate) fn check(&self, w: &World, at: SimTime, seq: i64) -> anyhow::Result<()> {
        anyhow::ensure!(
            self.payload_version == 1
                && self.request.expected_revision.checked_add(1) == Some(seq)
                && Self::plan(w, at, self.owner_id, &self.request) == Ok(self.effect),
            "hosting: inconsistent receipt #{seq}"
        );
        Ok(())
    }

    pub(crate) fn apply(&self, w: &mut World, t: SimTime) {
        let r = &self.request;
        if self.check(w, t, w.journal_revision + 1).is_err() {
            return;
        }
        let seq = r.expected_revision + 1;
        let p = &mut w.hosting;
        p.last_minute = Some(t.0);
        p.requests
            .entry(r.world_id.clone())
            .or_default()
            .insert(r.request_id.clone(), seq);
        if self.effect.amount_minor > 0 {
            w.residents.get_mut(&self.owner_id).unwrap().cash_minor -= self.effect.amount_minor;
        }
        if let Action::Rent { tariff, .. } = r.action {
            // A new term must not clear recent load at the billing boundary.
            let load = p
                .sites
                .remove(&r.site_id)
                .map_or_else(VecDeque::new, |l| l.load);
            p.sites.insert(
                r.site_id,
                Lease {
                    owner: self.owner_id,
                    tariff,
                    until: t.0 + MIN_PER_DAY,
                    load,
                },
            );
        } else if matches!(r.action, Action::Upgrade { .. }) {
            p.sites.get_mut(&r.site_id).unwrap().tariff = Tariff::Plus;
        }
        if self.effect.served > 0 {
            p.sites
                .get_mut(&r.site_id)
                .unwrap()
                .consume(t.0, self.effect.served);
        }
        if let Some(delivery) = self.effect.delivery {
            let buyer = r.actor.unwrap();
            let key = |actor| (r.site_id, self.owner_id, actor, delivery.order_id);
            p.inbox.remove(&key(buyer));
            match delivery.state {
                State::Pending => {
                    p.inbox.insert(key(buyer));
                }
                State::Delivered => {
                    p.inbox.insert(key(self.owner_id));
                }
                State::Cancelled => {}
            }
            p.deliveries.insert(
                delivery.order_id,
                Envelope {
                    site_id: r.site_id,
                    buyer,
                    seller: self.owner_id,
                    delivery,
                },
            );
        }
    }
}
