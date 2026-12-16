use super::*;
use std::collections::BTreeSet;

#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
pub(super) struct Address {
    pub(super) host: String,
    pub(super) route: String,
}

impl Address {
    /// Accept only a single ASCII label under .sim and literal route segments.
    /// No decoding, URL expansion, filesystem paths or network fallback.
    pub(super) fn parse(raw: &str) -> Result<Self, Reason> {
        let segment = |s: &str| {
            (1..=48).contains(&s.len())
                && s.bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b"-_".contains(&c))
        };
        if raw.len() > 196 {
            return Err(Reason::Invalid);
        }
        let (host, route) = raw.split_once('/').unwrap_or((raw, ""));
        let host = host.to_ascii_lowercase();
        let label = host.strip_suffix(".sim").ok_or(Reason::Invalid)?;
        if !(1..=63).contains(&label.len())
            || label.starts_with('-')
            || label.ends_with('-')
            || !label
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || c == b'-')
            || route.len() > 128
            || (!route.is_empty() && !route.split('/').all(segment))
        {
            return Err(Reason::Invalid);
        }
        Ok(Self {
            host,
            route: route.into(),
        })
    }
    fn canonical(&self) -> String {
        if self.route.is_empty() {
            self.host.clone()
        } else {
            format!("{}/{}", self.host, self.route)
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Hop {
    pub domain_id: i64,
    pub tenure_seq: i64,
    pub binding_seq: i64,
}

/// Keep this structured reference in browser history, not just address.
/// It confers no rights: the current renderer must still recheck access.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub world_id: String,
    pub address: String,
    pub hops: Vec<Hop>,
    pub destination: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<ObjectRef>,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum Resolution {
    Open { link: Link },
    Missing,
    Expired,
    NoPage,
    Invalid,
    Unavailable,
    Archived,
    Cycle,
    TooDeep,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Control {
    pub domain_id: i64,
    pub expires_minute: i64,
    pub can_manage: bool,
    pub offer_seq: Option<i64>,
}

pub struct Directory<'a> {
    pub(super) world: &'a World,
    pub(super) scope: &'a str,
    pub(super) actor: Option<u32>,
}

impl Book {
    fn edge(
        &self,
        addr: &Address,
        at: SimTime,
        required: Option<i64>,
    ) -> Result<(&Lease, &Binding), Resolution> {
        let lease = self.leases.get(&addr.host).ok_or(Resolution::Missing)?;
        if at >= lease.expires {
            return Err(Resolution::Expired);
        }
        if required.is_some_and(|id| id != lease.tenure) {
            return Err(Resolution::Archived);
        }
        let binding = lease.routes.get(&addr.route).ok_or(Resolution::NoPage)?;
        Ok((lease, binding))
    }

    pub(super) fn check_redirect(
        &self,
        host: &str,
        route: &str,
        dest: &Address,
        at: SimTime,
    ) -> Result<(), Reason> {
        let origin = Address {
            host: host.into(),
            route: route.into(),
        };
        let mut seen = BTreeSet::from([origin.clone()]);
        let mut next = dest;
        let mut required = None;
        loop {
            if !seen.insert(next.clone()) {
                return Err(Reason::Cycle);
            }
            if seen.len() > MAX_HOPS {
                return Err(Reason::TooDeep);
            }
            match self.edge(next, at, required) {
                Ok((
                    _,
                    Binding {
                        target: Target::Redirect { address, tenure },
                        ..
                    },
                )) => {
                    next = address;
                    required = Some(*tenure);
                }
                Ok(_) | Err(Resolution::NoPage) => break,
                Err(_) => return Err(Reason::Unavailable),
            }
        }
        // Appending one short edge at the tail may break a previously valid
        // eight-hop bookmark from another domain. Check all active ancestors
        // before committing. Do not let expired or superseded edges veto edits.
        let mut incoming: BTreeMap<&Address, Vec<Address>> = BTreeMap::new();
        let owner = self.leases[host].owner;
        for (name, lease) in &self.leases {
            if lease.owner != owner || at >= lease.expires {
                continue;
            }
            for (path, binding) in &lease.routes {
                let Target::Redirect { address, tenure } = &binding.target else {
                    continue;
                };
                if name == host && path == route {
                    continue;
                }
                if self
                    .leases
                    .get(&address.host)
                    .is_some_and(|dest| at < dest.expires && *tenure == dest.tenure)
                {
                    incoming.entry(address).or_default().push(Address {
                        host: name.clone(),
                        route: path.clone(),
                    });
                }
            }
        }
        let mut pending = vec![(origin, seen.len())];
        while let Some((key, depth)) = pending.pop() {
            if let Some(parents) = incoming.remove(&key) {
                if depth >= MAX_HOPS {
                    return Err(Reason::TooDeep);
                }
                pending.extend(parents.into_iter().map(|p| (p, depth + 1)));
            }
        }
        Ok(())
    }
}

impl Directory<'_> {
    /// No searchable private ownership or route table. Only current owner
    /// and named recipient can examine the handle needed for a transfer.
    pub fn control(&self, name: &str) -> Option<Control> {
        let actor = self.actor?;
        let addr = Address::parse(name).ok()?;
        let l = self.world.addresses.leases.get(&addr.host)?;
        let can_manage = l.owner == actor;
        let active = |id| {
            self.world
                .residents
                .get(&id)
                .is_some_and(|r| r.alive && r.age(self.world.now) >= 18)
        };
        if !addr.route.is_empty()
            || self.world.now >= l.expires
            || !active(l.owner)
            || !active(actor)
            || !(can_manage || l.offer.is_some_and(|(id, _)| id == actor))
        {
            return None;
        }
        Some(Control {
            domain_id: l.id,
            expires_minute: l.expires.0,
            can_manage,
            offer_seq: l.offer.map(|(_, s)| s),
        })
    }

    /// Obtain a new pin for explicitly typed input. No reads or visits are recorded.
    pub fn lookup(&self, raw: &str, source: Option<ObjectRef>) -> Resolution {
        let Ok(address) = Address::parse(raw) else {
            return Resolution::Invalid;
        };
        let at = self.world.now;
        let public = |p: &ObjectRef| p.allowed(self.world, self.scope, at, None);
        if source.as_ref().is_some_and(|p| !public(p)) {
            return Resolution::Unavailable;
        }
        // A typed root may also be a permanent #92 name. Never fall back
        // from a missing page or a stale redirect into somebody else's lease.
        if address.route.is_empty()
            && !self.world.addresses.occupied(&address.host, at)
            && let Some((hop, page)) = resources::permanent(self.world, self.scope, &address.host)
            && public(&page)
        {
            return Resolution::Open {
                link: Link {
                    world_id: self.scope.into(),
                    address: address.canonical(),
                    hops: vec![hop],
                    destination: page,
                    source,
                },
            };
        }
        let mut seen = BTreeSet::new();
        let mut hops = Vec::new();
        let mut cursor = &address;
        let mut required = None;
        loop {
            if !seen.insert(cursor) {
                return Resolution::Cycle;
            }
            if seen.len() > MAX_HOPS {
                return Resolution::TooDeep;
            }
            let (l, b) = match self.world.addresses.edge(cursor, at, required) {
                Ok(v) => v,
                Err(e) => return e,
            };
            hops.push(Hop {
                domain_id: l.id,
                tenure_seq: l.tenure,
                binding_seq: b.seq,
            });
            match &b.target {
                Target::Redirect { address, tenure } => {
                    cursor = address;
                    required = Some(*tenure);
                }
                Target::Page(page) if public(page) => {
                    return Resolution::Open {
                        link: Link {
                            world_id: self.scope.into(),
                            address: address.canonical(),
                            hops,
                            destination: page.clone(),
                            source,
                        },
                    };
                }
                _ => return Resolution::Unavailable,
            }
        }
    }

    /// Broken history is an explicit archive, NEVER a fresh lookup result.
    pub fn follow(&self, saved: &Link) -> Resolution {
        if saved.world_id != self.scope || saved.hops.is_empty() || saved.hops.len() > MAX_HOPS {
            return Resolution::Unavailable;
        }
        match self.lookup(&saved.address, saved.source.clone()) {
            Resolution::Open { link } if &link == saved => Resolution::Open { link },
            _ => Resolution::Archived,
        }
    }
}
