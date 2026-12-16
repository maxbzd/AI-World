//! Registry of fictional digital property. Only accepted records enter R6's
//! journal. The registry is a projection, never a source of firms or accounts.
mod journal;
mod projection;

use crate::{time::SimTime, world::World};
pub use journal::*;
pub use projection::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

/// 1..2^52 is reserved for the platform catalog and account layer (#81).
const WORK_BASE: u64 = 1 << 52;
const JSON_MAX: u64 = 2 * WORK_BASE - 1;

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    App,
    Site,
    Domain,
    Account,
    Business,
    Resident,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct ObjectRef {
    pub world_id: String,
    pub kind: Kind,
    pub id: u64,
    /// None follows the same object; a pinned version never silently redirects.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub version: Option<u64>,
}

impl ObjectRef {
    pub fn latest(&self) -> Self {
        Self {
            version: None,
            ..self.clone()
        }
    }
    fn valid_in(&self, world: &str) -> bool {
        self.world_id == world
            && (1..=JSON_MAX).contains(&self.id)
            && self.version.is_none_or(|v| (1..=JSON_MAX).contains(&v))
    }
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "owner_kind", content = "owner_id", rename_all = "snake_case")]
pub enum Owner {
    Resident(u32),
    Business(u32),
}

impl Owner {
    fn controller(self, w: &World) -> Option<u32> {
        let who = match self {
            Self::Resident(id) => id,
            Self::Business(id) => w.businesses.get(&id).filter(|b| b.open)?.owner,
        };
        w.residents.get(&who).filter(|r| r.alive).map(|r| r.id)
    }
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Visibility {
    Private,
    Public,
    PublicWithOwner,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(
    tag = "kind",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Action {
    /// Only a real, published app. This is a registration, not a service launch.
    PublishWork {
        work_id: u32,
        business_id: Option<u32>,
        visibility: Visibility,
    },
    CreateSite {
        name: String,
        app: Option<ObjectRef>,
        business_id: Option<u32>,
        visibility: Visibility,
    },
    BindDomain {
        name: String,
    },
    Rename {
        name: String,
    },
    Visibility {
        visibility: Visibility,
    },
    /// Editor can rename, not publish, sell, invite, close or see other objects.
    Editor {
        resident_id: Option<u32>,
    },
    Offer {
        buyer: u32,
        amount_minor: i64,
    },
    Withdraw,
    Buy {
        amount_minor: i64,
        visibility: Visibility,
    },
    Close,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub target: Option<ObjectRef>,
    pub action: Action,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
}

#[derive(Clone, Debug, Serialize)]
struct Offer {
    world_id: String,
    buyer: u32,
    amount_minor: i64,
}

#[derive(Clone, Debug, Serialize)]
enum Source {
    Work {
        author: u32,
        work_id: u32,
    },
    Site {
        app_id: Option<u64>,
        editor: Option<u32>,
        domains: BTreeMap<u64, String>,
    },
}

#[derive(Clone, Debug, Serialize)]
struct Asset {
    id: u64,
    name: String,
    version: u64,
    owner: Owner,
    visibility: Visibility,
    closed: bool,
    offer: Option<Offer>,
    source: Source,
}

impl Asset {
    fn kind(&self) -> Kind {
        match self.source {
            Source::Work { .. } => Kind::App,
            Source::Site { .. } => Kind::Site,
        }
    }
    fn reference(&self, world: &str) -> ObjectRef {
        ObjectRef {
            world_id: world.into(),
            kind: self.kind(),
            id: self.id,
            version: Some(self.version),
        }
    }
    fn is_public(&self) -> bool {
        self.visibility != Visibility::Private
    }
    fn controller(&self, w: &World) -> Option<u32> {
        if self.closed {
            return None;
        }
        self.owner.controller(w)
    }
}

/// No request payloads or historical copies: duplicate -> journal seq.
#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Registry {
    assets: BTreeMap<u64, Asset>,
    domain_sites: BTreeMap<u64, u64>,
    names: BTreeMap<String, u64>,
    requests: BTreeMap<String, BTreeMap<String, i64>>,
}

impl Registry {
    pub(crate) fn is_empty(&self) -> bool {
        self.assets.is_empty()
    }

    fn repeated(&self, r: &Request) -> Option<i64> {
        self.requests.get(&r.world_id)?.get(&r.request_id).copied()
    }

    fn target(&self, r: &Request) -> Result<&Asset, Reason> {
        let key = r
            .target
            .as_ref()
            .filter(|k| k.valid_in(&r.world_id))
            .ok_or(Reason::Unavailable)?;
        self.assets
            .get(&key.id)
            .filter(|a| key.kind == a.kind() && key.version == Some(a.version))
            .ok_or(Reason::Unavailable)
    }
}

struct Plan {
    asset: Asset,
    domain: Option<(u64, String)>,
    payment: Option<(u32, u32, i64)>, // buyer, seller, minor units of the world currency
}

fn token(s: &str, request: bool) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b) || (request && b == b':'))
}

fn title(s: &str) -> Result<String, Reason> {
    if s.trim().is_empty() || s.chars().count() > 80 || s.chars().any(char::is_control) {
        return Err(Reason::Invalid);
    }
    Ok(s.trim().into())
}

/// The registry issues fictional, local names only. No DNS or network access.
fn domain(s: &str) -> Result<String, Reason> {
    let canonical = s.to_ascii_lowercase();
    let label = canonical.strip_suffix(".sim").ok_or(Reason::Invalid)?;
    if !(1..=63).contains(&label.len())
        || label.starts_with('-')
        || label.ends_with('-')
        || !label
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-')
    {
        return Err(Reason::Invalid);
    }
    Ok(canonical)
}

impl Record {
    fn plan(&self, w: &World, at: SimTime) -> Result<Plan, Reason> {
        use Action::*;
        use Reason::*;
        let r = &self.request;
        let registry = &w.registry;
        if self.payload_version != 1
            || !token(&r.world_id, false)
            || !token(&r.request_id, true)
            || !(1..WORK_BASE as i64 - 1).contains(&r.expected_revision)
            || registry.repeated(r).is_some()
        {
            return Err(Invalid);
        }
        if w.journal_revision != r.expected_revision || at.0 != r.expected_minute {
            return Err(Stale);
        }
        let seq = r.expected_revision as u64 + 1;
        let adult = |id| {
            w.residents
                .get(&id)
                .is_some_and(|a| a.alive && a.age(at) >= 18)
        };
        if !adult(r.actor) {
            return Err(Unavailable);
        }
        let owner_for = |business: Option<u32>| {
            let owner = business.map_or(Owner::Resident(r.actor), Owner::Business);
            if r.target.is_some() || owner.controller(w) != Some(r.actor) {
                return Err(Unavailable);
            }
            Ok(owner)
        };
        let mut domain_change = None;
        let mut payment = None;
        let asset = match &r.action {
            PublishWork {
                work_id,
                business_id,
                visibility,
            } => {
                let owner = owner_for(*business_id)?;
                let mut works = w.residents[&r.actor]
                    .works
                    .iter()
                    .filter(|x| x.id == *work_id);
                let work = works
                    .next()
                    .filter(|x| x.kind == "app" && x.published.is_some_and(|p| p <= at))
                    .ok_or(Unavailable)?;
                if works.next().is_some()
                    || registry.assets.values().any(|a| {
                        matches!(a.source,
                    Source::Work{author,work_id:id} if author==r.actor && id==*work_id)
                    })
                {
                    return Err(Conflict);
                }
                Asset {
                    id: WORK_BASE + seq,
                    name: title(&work.title)?,
                    version: 1,
                    owner,
                    visibility: *visibility,
                    closed: false,
                    offer: None,
                    source: Source::Work {
                        author: r.actor,
                        work_id: *work_id,
                    },
                }
            }
            CreateSite {
                name,
                app,
                business_id,
                visibility,
            } => {
                let owner = owner_for(*business_id)?;
                let app_id = if let Some(key) = app {
                    let product = registry
                        .assets
                        .get(&key.id)
                        .filter(|a| {
                            key.valid_in(&r.world_id)
                                && key.kind == Kind::App
                                && a.kind() == Kind::App
                                && key.version == Some(a.version)
                                && a.owner == owner
                                && a.controller(w) == Some(r.actor)
                        })
                        .ok_or(Unavailable)?;
                    Some(product.id)
                } else {
                    None
                };
                Asset {
                    id: seq,
                    name: title(name)?,
                    version: 1,
                    owner,
                    visibility: *visibility,
                    closed: false,
                    offer: None,
                    source: Source::Site {
                        app_id,
                        editor: None,
                        domains: BTreeMap::new(),
                    },
                }
            }
            op => {
                let mut a = registry.target(r)?.clone();
                let principal = a.controller(w).ok_or(Unavailable)?;
                let owner = r.actor == principal;
                let offer = a.offer.take(); // Any edit invalidates the old terms.
                match op {
                    Rename { name }
                        if owner
                            || matches!(a.source,Source::Site{editor:Some(x),..} if x==r.actor) =>
                    {
                        let updated = title(name)?;
                        if updated == a.name {
                            return Err(Conflict);
                        }
                        a.name = updated;
                    }
                    Visibility { visibility } if owner => {
                        if *visibility == a.visibility {
                            return Err(Conflict);
                        }
                        a.visibility = *visibility;
                    }
                    Editor { resident_id } if owner => {
                        let Source::Site { editor, .. } = &mut a.source else {
                            return Err(Invalid);
                        };
                        if editor == resident_id
                            || resident_id.is_some_and(|id| id == principal || !adult(id))
                        {
                            return Err(Invalid);
                        }
                        *editor = *resident_id;
                    }
                    BindDomain { name } if owner => {
                        let Source::Site { domains, .. } = &mut a.source else {
                            return Err(Invalid);
                        };
                        let name = domain(name)?;
                        if registry.names.contains_key(&name) || domains.len() >= 32 {
                            return Err(Conflict);
                        }
                        domains.insert(seq, name.clone());
                        domain_change = Some((seq, name));
                    }
                    Offer {
                        buyer,
                        amount_minor,
                    } if owner && a.is_public() && matches!(a.owner, Owner::Resident(_)) => {
                        if *buyer == principal
                            || !adult(*buyer)
                            || !(1..=1_000_000_000).contains(amount_minor)
                        {
                            return Err(Invalid);
                        }
                        a.offer = Some(self::Offer {
                            world_id: r.world_id.clone(),
                            buyer: *buyer,
                            amount_minor: *amount_minor,
                        });
                    }
                    Withdraw if owner && offer.is_some() => {}
                    Buy {
                        amount_minor,
                        visibility,
                    } if offer.is_some_and(|x| {
                        x.world_id == r.world_id
                            && x.buyer == r.actor
                            && x.amount_minor == *amount_minor
                    }) =>
                    {
                        if w.residents[&r.actor].cash_minor < *amount_minor
                            || w.residents[&principal]
                                .cash_minor
                                .checked_add(*amount_minor)
                                .is_none()
                        {
                            return Err(InsufficientFunds);
                        }
                        payment = Some((r.actor, principal, *amount_minor));
                        a.owner = Owner::Resident(r.actor);
                        a.visibility = *visibility;
                        if let Source::Site { editor, app_id, .. } = &mut a.source {
                            *editor = None;
                            *app_id = None; // no implied sale of the app
                        }
                    }
                    Close if owner => {
                        a.closed = true;
                    }
                    _ => return Err(Unavailable),
                }
                a.version += 1;
                a
            }
        };
        Ok(Plan {
            asset,
            domain: domain_change,
            payment,
        })
    }

    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(seq == w.journal_revision + 1, "registry seq mismatch");
        self.plan(w, at)
            .map_err(|e| anyhow::anyhow!("registry #{seq}: {e:?}"))?;
        Ok(())
    }

    /// Recompute the effect against the preceding facts, never trust arbitrary
    /// balances, owner IDs or redirected targets in a saved receipt.
    pub(crate) fn apply(&self, w: &mut World, at: SimTime) {
        let Ok(p) = self.plan(w, at) else {
            return;
        }; // open/open_saved reject invalid records
        if let Some((buyer, seller, amount)) = p.payment {
            for (who, delta) in [(buyer, -amount), (seller, amount)] {
                let Some(r) = w.residents.get_mut(&who) else {
                    unreachable!()
                };
                r.cash_minor += delta;
                r.life.peak_cash = r.life.peak_cash.max(r.cash_minor);
            }
        }
        let index = &mut w.registry;
        if let Some((id, name)) = p.domain {
            index.domain_sites.insert(id, p.asset.id);
            index.names.insert(name, id);
        }
        index.assets.insert(p.asset.id, p.asset);
        let r = &self.request;
        index
            .requests
            .entry(r.world_id.clone())
            .or_default()
            .insert(r.request_id.clone(), r.expected_revision + 1);
    }
}
