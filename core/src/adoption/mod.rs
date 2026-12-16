//! Market for opt-in, in-world products. SQLite's existing event stream is authoritative.
//! No activity on a view, no social account ids inferred from installation receipts.
mod choice;
mod trade;
mod types;
use crate::{
    events::Event,
    sim::Sim,
    time::{MIN_PER_DAY as DAY, SimTime},
    world::World,
};
use anyhow::{Result, bail, ensure};
pub use choice::{Decision, Policy, choose};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet, VecDeque};
pub use types::*;
const PERIOD: i64 = 30 * DAY;

#[derive(Clone, Debug, Default)]
struct Usage {
    installed: bool,
    dismissed: Option<usize>,
    registered: bool,
    removed: Option<i64>,
    first: Option<i64>,
    visits: VecDeque<i64>,
    paid_through: i64,
    recurring: bool,
    subscription: Option<Id>,
    stars: Option<u8>,
    plan: Option<Plan>,
}
impl Usage {
    fn last(&self) -> Option<i64> {
        self.visits.back().copied()
    }
    fn active(&self, at: i64, days: i64) -> bool {
        self.last().is_some_and(|m| m > at - days * DAY && m <= at)
    }
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct Plan {
    pub at_minute: i64,
    pub daily_limit_minor: i64,
    pub reserve_minor: i64,
}

#[derive(Clone, Debug)]
struct Payment {
    payer: u32,
    amount: i64,
    lines: Vec<Line>,
}
#[derive(Clone, Debug)]
struct Product {
    id: Id,
    key: String,
    name: String,
    founder: Option<u32>,
    work: Option<u32>,
    city: Option<String>,
    capabilities: Vec<&'static str>,
    team: Vec<Share>,
    status: Status,
    support_until: i64,
    releases: Vec<Release>,
    users: BTreeMap<u32, Usage>,
    refundable: BTreeMap<Id, Payment>,
}

fn window(m: i64, end: i64, days: i64) -> bool {
    end - days * DAY < m && m <= end
}
impl Product {
    fn edition(&self) -> Option<&Edition> {
        self.releases.last().map(|r| &r.edition)
    }
    fn status(&self, w: &World, at: i64) -> Status {
        if self.status == Status::Live
            && (at >= self.support_until
                || self.team.iter().any(|s| !trade::valid_owner(w, s.owner)))
        {
            Status::Paused
        } else {
            self.status
        }
    }
    fn view(&self, w: &World, at: i64) -> Card {
        let (owner_kind, owner_id) = match self.team[0].owner {
            Owner::Resident(id) => ("resident", Some(id)),
            Owner::Business(id) => ("business", Some(id)),
            Owner::System => ("system", None),
        };
        let mut c = Card {
            app_id: self.id,
            service_key: self.key.clone(),
            name: self.name.clone(),
            owner_kind,
            owner_id,
            founder: self.founder,
            work_id: self.work,
            city: self.city.clone(),
            team: self.team.clone(),
            version: self.releases.len() as u32,
            status: self.status(w, at),
            capabilities: self.capabilities.clone(),
            releases: self.releases.clone(),
            as_of_minute: at,
            installed: 0,
            registered: 0,
            active_7d: 0,
            active_30d: 0,
            previous_7d: 0,
            churn_30d: 0,
            removed_30d: 0,
            returned_7d: 0,
            returned_30d: 0,
            reviews: 0,
            stars_tenths: None,
        };
        let mut stars = 0;
        for u in self.users.values() {
            c.installed += usize::from(u.installed);
            c.registered += usize::from(u.registered);
            c.active_7d += usize::from(u.active(at, 7));
            c.active_30d += usize::from(u.active(at, 30));
            c.previous_7d += usize::from(u.visits.iter().any(|m| window(*m, at - 7 * DAY, 7)));
            c.churn_30d += usize::from(u.last().is_some_and(|m| window(m, at - PERIOD, 30)));
            c.removed_30d += usize::from(u.removed.is_some_and(|m| window(m, at, 30)));
            if let Some((first, last)) = u.first.zip(u.last()) {
                c.returned_7d += usize::from(last - first >= 7 * DAY);
                c.returned_30d += usize::from(last - first >= PERIOD);
            }
            if let Some(s) = u.stars {
                stars += s as usize;
                c.reviews += 1;
            }
        }
        if c.reviews >= 3 {
            c.stars_tenths = Some((10 * stars + c.reviews / 2) / c.reviews);
        }
        c
    }
}

#[derive(Clone, Debug, Default)]
pub struct Market {
    revision: Id,
    world_id: Option<String>,
    last_minute: i64,
    products: BTreeMap<Id, Product>,
    requests: BTreeSet<String>,
    works: BTreeSet<(u32, u32)>,
    time: BTreeMap<u32, (i64, u8)>,
    infrastructure_minor: i64,
}

impl Market {
    pub fn revision(&self) -> Id {
        self.revision
    }
    pub fn managed(&self, founder: u32, work_id: u32) -> bool {
        self.works.contains(&(founder, work_id))
    }
    pub fn infrastructure_minor(&self) -> i64 {
        self.infrastructure_minor
    }
    /// Only for the trusted simulation, never part of the public projection.
    pub fn private_plan(&self, resident: u32, id: Id) -> Option<Plan> {
        self.products.get(&id)?.users.get(&resident)?.plan
    }
    pub fn due(&self, id: Id, at: i64) -> bool {
        self.products
            .get(&id)
            .is_some_and(|p| p.status == Status::Live && at >= p.support_until)
    }
    pub fn spent(&self, id: u32, at: i64) -> u8 {
        self.time
            .get(&id)
            .filter(|(day, _)| *day == at / DAY)
            .map_or(0, |(_, minutes)| *minutes)
    }
    pub fn request(&self, world_id: &str, request_id: &str, id: Id, command: Command) -> Request {
        Request {
            request_id: request_id.into(),
            world_id: world_id.into(),
            expected_revision: self.revision,
            actor_account_id: None,
            target_kind: Target::App,
            target_id: id,
            command,
        }
    }
}

/// Aggregate, public and present-tense only. Historical views require a prefix replay.
pub fn catalog(w: &World) -> Vec<Card> {
    w.market
        .products
        .values()
        .map(|p| p.view(w, w.now.0))
        .collect()
}

/// The dispatcher is an explicit opt-in. There is no automatic migration or startup hook.
#[derive(Clone, Copy, Debug, Default)]
pub struct Session {
    pub enabled: bool,
}
impl Session {
    pub fn validate(&self, w: &World, actor: Principal, request: &Request) -> Result<Entry> {
        ensure!(self.enabled, "market off");
        Ok(trade::prepare(w, w.now.0, actor, request)?.0)
    }
    pub fn send(&self, s: &mut Sim, actor: Principal, req: Request) -> Result<Response> {
        if !self.enabled {
            return Ok(reject(s, "market off".into()));
        }
        if s.world.market.requests.contains(&req.request_id) {
            let mut prior = None;
            s.store.visit_events(|seq, _, ev| {
                if let Event::AppMarket { entry } = ev
                    && entry.request.request_id == req.request_id
                    && entry.principal == actor
                    && entry.request == req
                {
                    prior = Some(entry.response(seq));
                }
                Ok(())
            })?;
            return Ok(prior.unwrap_or_else(|| reject(s, "conflicting retry".into())));
        }
        let entry = match self.validate(&s.world, actor, &req) {
            Ok(entry) => entry,
            Err(e) => return Ok(reject(s, e.to_string())),
        };
        let ev = Event::AppMarket {
            entry: Box::new(entry),
        };
        let t = s.world.now;
        let seq = s.store.append_market(t, &ev, s.world.market_seq)?;
        s.world.apply(t, &ev);
        let Event::AppMarket { entry } = ev else {
            unreachable!()
        };
        Ok(entry.response(seq))
    }
}
fn reject(s: &Sim, message: String) -> Response {
    Response {
        accepted: false,
        reason: Some(message),
        event_ids: vec![],
        revision: s.world.market.revision,
        cost_minutes: 0,
        amount_minor: 0,
    }
}

pub(crate) fn check(w: &World, t: SimTime, event: &Event) -> Result<()> {
    match event {
        Event::AppMarket { entry } => {
            let expected = trade::prepare(w, t.0, entry.principal, &entry.request)?.0;
            ensure!(expected == **entry, "market receipt mismatch");
        }
        Event::WorkMonthly { id, work, .. } if w.market.managed(*id, *work) => {
            bail!("duplicate legacy revenue")
        }
        _ => {}
    }
    Ok(())
}

pub(crate) fn apply(w: &mut World, t: SimTime, entry: &Entry) -> Result<()> {
    let (confirmed, p) = trade::prepare(w, t.0, entry.principal, &entry.request)?;
    ensure!(confirmed == *entry, "market receipt mismatch");
    for line in &entry.postings {
        match line.account {
            Owner::Resident(id) => {
                let r = w.residents.get_mut(&id).unwrap();
                r.cash_minor += line.amount_minor;
                r.life.peak_cash = r.life.peak_cash.max(r.cash_minor);
            }
            Owner::Business(id) => {
                w.businesses.get_mut(&id).unwrap().cash_minor += line.amount_minor
            }
            Owner::System => w.market.infrastructure_minor += line.amount_minor,
        }
    }
    let m = &mut w.market;
    if let Principal::Resident(id) = entry.principal {
        let minutes = m.spent(id, t.0) + entry.cost_minutes;
        m.time.insert(id, (t.0 / DAY, minutes));
    }
    m.requests.insert(entry.request.request_id.clone());
    m.world_id
        .get_or_insert_with(|| entry.request.world_id.clone());
    m.revision = entry.revision;
    m.last_minute = t.0;
    if let Some(pair) = p.founder.zip(p.work) {
        m.works.insert(pair);
    }
    m.products.insert(p.id, p);
    Ok(())
}
