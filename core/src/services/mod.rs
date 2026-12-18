//! Owner-controlled, local transfers. One R6 event per accepted mutation.
//! Destination objects are live references, never copies of a private title.
use crate::{time::SimTime, world::World};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
mod owner;
pub use owner::{Card, Desk, Owner, Reply, Request};

type Id = i64;
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Booking,
    Release,
    Calendar,
    Page,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Source {
    /// Owner records a fictional appointment; NOT a booking in an external service.
    Appointment { title: String, minute: i64 },
    /// Only an existing R6 plan owned by this resident, pinned to the revision read.
    Plan { plan: u32, due: i64, steps: u32 },
    /// R6 works must actually have been published before this minute.
    Work { work: u32, published: i64 },
}
impl Source {
    fn kind(&self) -> Kind {
        match self {
            Self::Work { .. } => Kind::Release,
            _ => Kind::Booking,
        }
    }
    fn fields(&self, w: &World, owner: u32, at: SimTime) -> Option<(String, i64)> {
        match self {
            Self::Appointment { title, minute } => Some((title.clone(), *minute)),
            Self::Plan { plan, due, steps } => {
                w.agendas.get(&owner)?.experience.plan_event(*plan, at)?;
                let p = w
                    .agendas
                    .get(&owner)?
                    .active
                    .iter()
                    .find(|p| p.id == *plan && p.due.0 == *due && p.steps == *steps)?;
                Some((p.goal.clone(), *due))
            }
            Self::Work { work, published } => {
                let p = w.residents.get(&owner)?.works.iter().find(|x| {
                    x.id == *work && x.published == Some(SimTime(*published)) && *published <= at.0
                })?;
                Some((p.title.clone(), *published))
            }
        }
    }
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Spec {
    pub from: Id,
    pub to: Id,
    pub input: Kind,
    pub output: Kind,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Endpoint {
        label: String,
    },
    /// Both endpoints must exist. Source owner proposes; target approves separately.
    Link {
        spec: Spec,
    },
    Revise {
        link: Id,
        version: u32,
        spec: Spec,
    },
    Consent {
        link: Id,
        version: u32,
        accept: bool,
    },
    Retire {
        link: Id,
        version: u32,
    },
    Object {
        endpoint: Id,
        source: Source,
        share: bool,
    },
    /// Root owner independently authorizes each destination, including further hops.
    Permit {
        root: Id,
        to: Id,
        allow: bool,
    },
    Close {
        object: Id,
    },
    Deliver {
        link: Id,
        version: u32,
        object: Id,
    },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub seq: Id,
    pub actor: u32,
    pub key: String,
    pub op: Op,
    checksum: u64,
}
impl Record {
    fn checksum(&self, at: SimTime) -> Result<u64> {
        Ok(crate::rng::fnv1a(&serde_json::to_vec(&(
            at, self.seq, self.actor, &self.key, &self.op,
        ))?))
    }
}
#[derive(Clone, Debug)]
struct Route {
    spec: Spec,
    version: u32,
    approval: Option<Id>,
    last: Option<bool>,
    retired: bool,
}
#[derive(Clone, Debug)]
enum Data {
    Root {
        source: Source,
        share: bool,
    },
    Ref {
        parent: Id,
        link: Id,
        version: u32,
        approval: Id,
        grant: Id,
    },
}
#[derive(Clone, Debug)]
struct Obj {
    endpoint: Id,
    kind: Kind,
    data: Data,
    closed: bool,
}
#[derive(Clone, Debug, Default)]
pub struct Book {
    endpoints: BTreeMap<Id, (u32, String)>,
    links: BTreeMap<Id, Route>,
    versions: BTreeMap<(Id, u32), (Id, Spec)>,
    objects: BTreeMap<Id, Obj>,
    grants: BTreeMap<(Id, Id), Id>,
    seen: BTreeMap<(u32, String), (Id, i64, Op)>,
    deliveries: BTreeMap<(Id, u32, Id, Id, Id), Id>,
}
fn short(s: &str) -> bool {
    !s.trim().is_empty() && s.chars().count() <= 96 && !s.chars().any(char::is_control)
}
fn live(w: &World, id: u32) -> bool {
    w.residents.get(&id).is_some_and(|p| p.alive && !p.real)
}
impl Book {
    fn who(&self, e: Id) -> Result<u32> {
        self.endpoints.get(&e).map(|v| v.0).context("Unavailable")
    }
    fn spec(&self, s: &Spec, actor: u32, w: &World) -> Result<()> {
        ensure!(
            s.from != s.to && self.who(s.from)? == actor && live(w, self.who(s.to)?),
            "Unavailable"
        );
        ensure!(
            matches!(s.output, Kind::Calendar | Kind::Page),
            "UnsupportedOutput"
        );
        Ok(())
    }
    fn route(&self, id: Id, v: u32, actor: u32, destination: bool) -> Result<&Route> {
        let r = self.links.get(&id).context("Unavailable")?;
        ensure!(
            self.who(if destination { r.spec.to } else { r.spec.from })? == actor,
            "Unavailable"
        );
        ensure!(!r.retired && r.version == v, "StaleOrRetired");
        Ok(r)
    }
    /// A root may see its own unshared item. Any delivery or derived read requires a live chain.
    fn resolve(
        &self,
        w: &World,
        at: SimTime,
        id: Id,
        export: bool,
    ) -> Result<(String, i64, Vec<Id>, Id)> {
        let mut key = id;
        let mut path = Vec::new();
        let mut grants = Vec::new();
        loop {
            let o = self.objects.get(&key).context("Unavailable")?;
            let owner = self.who(o.endpoint)?;
            ensure!(
                !o.closed && live(w, owner) && path.len() < 8 && !path.contains(&o.endpoint),
                "Unavailable"
            );
            path.push(o.endpoint);
            match &o.data {
                Data::Root { source, share } => {
                    ensure!(*share || (!export && path.len() == 1), "Unavailable");
                    let (s, m) = source.fields(w, owner, at).context("Unavailable")?;
                    ensure!(
                        grants
                            .iter()
                            .all(|(target, epoch)| self.grants.get(&(key, *target)) == Some(epoch)),
                        "Unavailable"
                    );
                    return Ok((s, m, path, key));
                }
                Data::Ref {
                    parent,
                    link,
                    version,
                    approval,
                    grant,
                } => {
                    let r = self.links.get(link).context("Unavailable")?;
                    ensure!(
                        !r.retired && r.version == *version && r.approval == Some(*approval),
                        "Unavailable"
                    );
                    grants.push((o.endpoint, *grant));
                    key = *parent;
                }
            }
        }
    }
    fn validate(&self, w: &World, at: SimTime, r: &Record) -> Result<()> {
        ensure!(r.seq > 0 && live(w, r.actor), "Unavailable");
        ensure!(
            (1..=64).contains(&r.key.len())
                && r.key
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"-_.:".contains(&b)),
            "RequestId"
        );
        ensure!(
            !self.seen.contains_key(&(r.actor, r.key.clone())),
            "DuplicateRecord"
        );
        let a = r.actor;
        match &r.op {
            Op::Endpoint { label } => ensure!(
                short(label) && self.endpoints.values().filter(|e| e.0 == a).count() < 32,
                "EndpointLimitOrLabel"
            ),
            Op::Link { spec } => self.spec(spec, a, w)?,
            Op::Revise {
                link,
                version,
                spec,
            } => {
                let old = self.route(*link, *version, a, false)?;
                ensure!(
                    self.who(old.spec.from)? == a
                        && old.spec.from == spec.from
                        && *version < u32::MAX,
                    "Unavailable"
                );
                self.spec(spec, a, w)?;
            }
            Op::Consent {
                link,
                version,
                accept,
            } => {
                let route = self.route(*link, *version, a, true)?;
                ensure!(self.who(route.spec.to)? == a, "Unavailable");
                ensure!(route.last != Some(*accept), "Unchanged");
            }
            Op::Retire { link, version } => ensure!(
                self.who(self.route(*link, *version, a, false)?.spec.from)? == a,
                "Unavailable"
            ),
            Op::Object {
                endpoint, source, ..
            } => {
                ensure!(self.who(*endpoint)? == a, "Unavailable");
                let (s, m) = source.fields(w, a, at).context("Unavailable")?;
                ensure!(
                    short(&s) && (0..=SimTime::from_ymd(9999, 12, 31).0).contains(&m),
                    "InvalidSource"
                );
                if matches!(source, Source::Appointment { .. }) {
                    ensure!(m > at.0, "Expired");
                }
            }
            Op::Permit { root, to, allow } => {
                let o = self.objects.get(root).context("Unavailable")?;
                ensure!(
                    self.who(o.endpoint)? == a
                        && matches!(o.data, Data::Root { share: true, .. })
                        && !o.closed
                        && *to != o.endpoint
                        && live(w, self.who(*to)?),
                    "Unavailable"
                );
                ensure!(
                    self.grants.contains_key(&(*root, *to)) != *allow,
                    "Unchanged"
                );
            }
            Op::Close { object } => {
                let o = self.objects.get(object).context("Unavailable")?;
                ensure!(self.who(o.endpoint)? == a && !o.closed, "Unavailable");
            }
            Op::Deliver {
                link,
                version,
                object,
            } => {
                let route = self.route(*link, *version, a, false)?;
                let o = self.objects.get(object).context("Unavailable")?;
                ensure!(
                    self.who(route.spec.from)? == a
                        && live(w, self.who(route.spec.to)?)
                        && o.endpoint == route.spec.from
                        && o.kind == route.spec.input,
                    "Unavailable"
                );
                let epoch = route.approval.context("NotAccepted")?;
                let (_, m, path, root) = self.resolve(w, at, *object, true)?;
                ensure!(
                    !matches!(route.spec.output, Kind::Calendar) || m > at.0,
                    "PastCalendar"
                );
                ensure!(
                    !path.contains(&route.spec.to) && path.len() < 8,
                    "CycleOrDepth"
                );
                ensure!(
                    self.grants.contains_key(&(root, route.spec.to)),
                    "NotPermitted"
                );
                ensure!(
                    !self.deliveries.contains_key(&(
                        *link,
                        *version,
                        epoch,
                        self.grants[&(root, route.spec.to)],
                        *object
                    )),
                    "AlreadyDelivered"
                );
            }
        }
        Ok(())
    }
    pub(crate) fn record(&mut self, at: SimTime, r: &Record) {
        let id = r.seq;
        self.seen
            .insert((r.actor, r.key.clone()), (id, at.0, r.op.clone()));
        match &r.op {
            Op::Endpoint { label } => {
                self.endpoints.insert(id, (r.actor, label.clone()));
            }
            Op::Link { spec } => {
                self.versions.insert((id, 1), (id, spec.clone()));
                self.links.insert(
                    id,
                    Route {
                        spec: spec.clone(),
                        version: 1,
                        approval: None,
                        last: None,
                        retired: false,
                    },
                );
            }
            Op::Revise {
                link,
                version,
                spec,
            } => {
                if let Some(v) = self.links.get_mut(link) {
                    self.versions
                        .insert((*link, version.saturating_add(1)), (id, spec.clone()));
                    v.spec = spec.clone();
                    v.version = version.saturating_add(1);
                    v.approval = None;
                    v.last = None;
                }
            }
            Op::Consent { link, accept, .. } => {
                if let Some(v) = self.links.get_mut(link) {
                    v.approval = accept.then_some(id);
                    v.last = Some(*accept);
                }
            }
            Op::Retire { link, .. } => {
                if let Some(v) = self.links.get_mut(link) {
                    v.retired = true;
                    v.approval = None;
                }
            }
            Op::Object {
                endpoint,
                source,
                share,
            } => {
                self.objects.insert(
                    id,
                    Obj {
                        endpoint: *endpoint,
                        kind: source.kind(),
                        data: Data::Root {
                            source: source.clone(),
                            share: *share,
                        },
                        closed: false,
                    },
                );
            }
            Op::Permit { root, to, allow } => {
                if *allow {
                    self.grants.insert((*root, *to), id);
                } else {
                    self.grants.remove(&(*root, *to));
                }
            }
            Op::Close { object } => {
                if let Some(v) = self.objects.get_mut(object) {
                    v.closed = true;
                }
            }
            Op::Deliver {
                link,
                version,
                object,
            } => {
                if let Some(route) = self.links.get(link)
                    && let Some(approval) = route.approval
                {
                    let mut root = *object;
                    for _ in 0..8 {
                        match self.objects.get(&root).map(|o| &o.data) {
                            Some(Data::Ref { parent, .. }) => root = *parent,
                            _ => break,
                        }
                    }
                    let Some(&grant) = self.grants.get(&(root, route.spec.to)) else {
                        return;
                    };
                    self.objects.insert(
                        id,
                        Obj {
                            endpoint: route.spec.to,
                            kind: route.spec.output,
                            data: Data::Ref {
                                parent: *object,
                                link: *link,
                                version: *version,
                                approval,
                                grant,
                            },
                            closed: false,
                        },
                    );
                    self.deliveries
                        .insert((*link, *version, approval, grant, *object), id);
                }
            }
        }
    }
}
pub(crate) fn check(w: &World, seq: i64, at: SimTime, r: &Record) -> Result<()> {
    ensure!(
        seq == r.seq && r.checksum == r.checksum(at)?,
        "Service reference mismatch"
    );
    w.services.validate(w, at, r)
}
