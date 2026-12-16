//! Leased addresses inside a simulated R6 world. No URL library, I/O, or DNS:
//! a fresh name lookup is deliberately NOT a historical link.
mod journal;
mod resources;
mod routing;

use crate::{
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
pub use journal::*;
pub use routing::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const JSON_MAX: u64 = (1 << 53) - 1;
const RATE_MINOR: i64 = 100;
const MAX_ROUTES: usize = 64;
const MAX_HOPS: usize = 8;

/// A versioned publication, never inferred from current domain ownership.
/// For a site root id is site_id; for a page id is page_id and site_id is required.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct ObjectRef {
    pub world_id: String,
    pub kind: Kind,
    pub id: u64,
    pub version: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub site_id: Option<u64>,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Post,
    Site,
    Page,
}

impl ObjectRef {
    /// actor=None is public read, Some(author) also requires control at bind time.
    fn allowed(&self, w: &World, scope: &str, at: SimTime, actor: Option<u32>) -> bool {
        let valid = |n| (1..=JSON_MAX).contains(&n);
        if self.world_id != scope
            || !valid(self.id)
            || !valid(self.version)
            || self.site_id.is_some() != (self.kind == Kind::Page)
            || self.site_id.is_some_and(|id| !valid(id))
        {
            return false;
        }
        match self.kind {
            Kind::Post => {
                let mut candidates = w.posts.iter().filter(|p| u64::from(p.id) == self.id);
                self.version == 1
                    && candidates
                        .next()
                        .is_some_and(|post| post.at <= at && actor.is_none_or(|a| a == post.author))
                    && candidates.next().is_none()
            }
            Kind::Site | Kind::Page => resources::published(w, self, actor, at),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    /// domain or domain/path, never a web URL
    pub target: String,
    pub action: Action,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(
    tag = "kind",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Action {
    Register { days: u16, amount_minor: i64 },
    Renew { days: u16, amount_minor: i64 },
    Bind { page: ObjectRef },
    Redirect { to: String },
    Unbind,
    Move { to: String },
    Offer { recipient: u32 },
    Withdraw,
    Accept { offer_seq: i64 },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
enum Target {
    Page(ObjectRef),
    /// Preserve the receiver's tenure even when only the source was bookmarked.
    Redirect {
        address: Address,
        tenure: i64,
    },
}

#[derive(Clone, Debug, Serialize)]
struct Binding {
    seq: i64,
    target: Target,
}

#[derive(Clone, Debug, Serialize)]
struct Lease {
    id: i64,
    tenure: i64,
    owner: u32,
    expires: SimTime,
    offer: Option<(u32, i64)>,
    routes: BTreeMap<String, Binding>,
}

/// Derived only from the main events table; superseded routes live only there.
#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Book {
    scope: Option<String>,
    last_at: SimTime,
    leases: BTreeMap<String, Lease>,
    requests: BTreeMap<String, i64>,
}

impl Book {
    pub(crate) fn is_empty(&self) -> bool {
        self.scope.is_none()
    }
    fn same_world(&self, scope: &str) -> bool {
        self.scope.as_deref().is_none_or(|s| s == scope)
    }
    pub(crate) fn occupied(&self, host: &str, at: SimTime) -> bool {
        self.leases.get(host).is_some_and(|l| at < l.expires)
    }
}

fn token(s: &str, request: bool) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b) || (request && b == b':'))
}

struct Change {
    from: Option<String>,
    host: String,
    lease: Lease,
    fee: i64,
}

impl Record {
    fn plan(&self, w: &World, at: SimTime) -> Result<Change, Reason> {
        use Action::*;
        use Reason::*;
        let r = &self.request;
        let book = &w.addresses;
        let adult = |id| {
            w.residents
                .get(&id)
                .is_some_and(|p| p.alive && p.age(at) >= 18)
        };
        if self.payload_version != 1
            || !token(&r.world_id, false)
            || !token(&r.request_id, true)
            || !(1..JSON_MAX as i64).contains(&r.expected_revision)
            || book.requests.contains_key(&r.request_id)
            // Only committed address commands are monotone; scheduled R6 steps need not be.
            || at < book.last_at
            || at > SimTime::from_ymd(9999, 12, 31)
        {
            return Err(Invalid);
        }
        if !book.same_world(&r.world_id) || !adult(r.actor) {
            return Err(Unavailable);
        }
        if w.journal_revision != r.expected_revision || at.0 != r.expected_minute {
            return Err(Stale);
        }
        let seq = r.expected_revision + 1;
        let Address { mut host, route } = Address::parse(&r.target)?;
        if !matches!(r.action, Bind { .. } | Redirect { .. } | Unbind) && !route.is_empty() {
            return Err(Invalid);
        }
        let free = |name: &str| !book.occupied(name, at) && !resources::reserved(w, name);
        let paid_until = |start: SimTime, days: u16, price: i64| {
            if !(1..=365).contains(&days) || price != i64::from(days) * RATE_MINOR {
                return Err(Invalid);
            }
            if w.residents[&r.actor].cash_minor < price {
                return Err(InsufficientFunds);
            }
            let end = start
                .0
                .checked_add(i64::from(days) * MIN_PER_DAY)
                .ok_or(Invalid)?;
            if end > SimTime::from_ymd(9999, 12, 31).0 {
                return Err(Invalid);
            }
            Ok(SimTime(end))
        };
        let mut from = None;
        let mut fee = 0;
        let lease = match &r.action {
            Register { days, amount_minor } => {
                if !free(&host) {
                    return Err(Conflict);
                }
                fee = *amount_minor;
                Lease {
                    id: seq,
                    tenure: seq,
                    owner: r.actor,
                    expires: paid_until(at, *days, fee)?,
                    offer: None,
                    routes: BTreeMap::new(),
                }
            }
            op => {
                let mut l = book
                    .leases
                    .get(&host)
                    .filter(|l| at < l.expires && adult(l.owner))
                    .ok_or(Unavailable)?
                    .clone();
                if r.actor != l.owner && !matches!(op, Accept { .. }) {
                    return Err(Unavailable);
                }
                let old = l.offer.take(); // every change cancels previous terms
                match op {
                    Renew { days, amount_minor } => {
                        fee = *amount_minor;
                        l.expires = paid_until(l.expires, *days, fee)?;
                    }
                    Bind { page } => {
                        if !page.allowed(w, &r.world_id, at, Some(r.actor)) {
                            return Err(Unavailable);
                        }
                        l.bind(route, Target::Page(page.clone()), seq)?;
                    }
                    Redirect { to } => {
                        let address = Address::parse(to)?;
                        let dest = book
                            .leases
                            .get(&address.host)
                            .filter(|d| at < d.expires && d.owner == r.actor)
                            .ok_or(Unavailable)?;
                        book.check_redirect(&host, &route, &address, at)?;
                        l.bind(
                            route,
                            Target::Redirect {
                                address,
                                tenure: dest.tenure,
                            },
                            seq,
                        )?;
                    }
                    Unbind => {
                        l.routes.remove(&route).ok_or(Unavailable)?;
                    }
                    Move { to } => {
                        let new = Address::parse(to)?;
                        if !new.route.is_empty() {
                            return Err(Invalid);
                        }
                        if !free(&new.host) {
                            return Err(Conflict);
                        }
                        from = Some(std::mem::replace(&mut host, new.host));
                        let old_tenure = l.tenure;
                        l.tenure = seq;
                        // An internal redirect moves with the domain, not with
                        // the address subsequently registered at the old name.
                        for binding in l.routes.values_mut() {
                            if let Target::Redirect { address, tenure } = &mut binding.target
                                && *tenure == old_tenure
                            {
                                address.host = host.clone();
                                *tenure = seq;
                            }
                        }
                    }
                    Offer { recipient } if *recipient != r.actor && adult(*recipient) => {
                        l.offer = Some((*recipient, seq))
                    }
                    Withdraw if old.is_some() => (),
                    Accept { offer_seq } if old == Some((r.actor, *offer_seq)) => {
                        l.owner = r.actor;
                        l.tenure = seq;
                        l.routes.clear(); // no rights to the old owner's publications
                    }
                    _ => return Err(Unavailable),
                }
                l
            }
        };
        Ok(Change {
            from,
            host,
            lease,
            fee,
        })
    }

    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(seq == w.journal_revision + 1, "address seq mismatch");
        self.plan(w, at)
            .map_err(|reason| anyhow::anyhow!("address #{seq}: {reason:?}"))?;
        Ok(())
    }

    pub(crate) fn apply(&self, w: &mut World, at: SimTime) {
        // Both saved replay and command validation check the exact same plan.
        let Ok(p) = self.plan(w, at) else { return };
        let r = &self.request;
        if let Some(payer) = w.residents.get_mut(&r.actor) {
            payer.cash_minor -= p.fee;
        }
        let book = &mut w.addresses;
        book.last_at = at;
        book.scope.get_or_insert_with(|| r.world_id.clone());
        if let Some(old) = p.from {
            book.leases.remove(&old);
        }
        book.leases.insert(p.host, p.lease);
        book.requests
            .insert(r.request_id.clone(), r.expected_revision + 1);
    }
}

impl Lease {
    fn bind(&mut self, route: String, target: Target, seq: i64) -> Result<(), Reason> {
        if self.routes.get(&route).is_some_and(|v| v.target == target)
            || (!self.routes.contains_key(&route) && self.routes.len() >= MAX_ROUTES)
        {
            return Err(Reason::Conflict);
        }
        self.routes.insert(route, Binding { seq, target });
        Ok(())
    }
}
