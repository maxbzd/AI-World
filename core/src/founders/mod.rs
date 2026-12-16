//! Resident-built apps. This is not a second save or an interpreter.
//! A command is validated against its journal prefix; the event replays into
//! ordinary Work, Calendar and cash deltas plus a bounded set of capabilities.
mod engine;
mod types;
pub(crate) use engine::{fold, validate};
mod policy;
mod session;
use crate::{
    events::Event,
    life,
    model::{Delta, Primitive, ResidentId as Rid},
    time::{MIN_PER_DAY as DAY, SimTime},
    world::{Resident, World},
};
use anyhow::{Result, bail, ensure};
use std::collections::{BTreeMap as Map, BTreeSet as Set, VecDeque};
pub use types::*;

#[derive(Clone, Debug)]
struct App {
    spec: Spec,
    founder: Rid,
    work: u32,
    manager: Rid,
    city: String,
    since: i64,
    stage: Status,
    editions: Vec<Edition>,
    invites: Map<Rid, bool>,
    members: Set<Rid>,
    partners: Set<Rid>,
    blocked: Set<Rid>,
    declined: Set<Rid>,
    successor: Option<Rid>,
    units: u32,
    tested: Map<Rid, Set<Feature>>,
    readers: Map<Id, Set<Rid>>,
    latest: Map<Rid, i64>,
    seen: Map<Rid, Id>,
    notes: Map<Id, Note>,
    slots: Map<Id, Slot>,
    balances: Map<Rid, Balance>,
}
#[derive(Clone, Default, Debug)]
pub struct Registry {
    revision: Id,
    apps: Map<Id, App>,
    used: Map<String, Id>, // idempotence key -> seq. Original bodies stay in SQLite.
    world_id: Option<String>,
    linked: Set<(Rid, u32)>,
    costs: Map<Rid, (i64, u32)>,
    signals: Map<(Rid, Feature), VecDeque<(Id, i64)>>,
    deferred: Map<(Rid, Feature), i64>,
}
impl Registry {
    pub fn revision(&self) -> Id {
        self.revision
    }
    pub fn next_id(&self) -> Id {
        self.apps.last_key_value().map_or(FIRST, |(k, _)| k + 1)
    }
    pub(crate) fn managed(&self, id: Rid, work: u32) -> bool {
        self.linked.contains(&(id, work))
    }
    fn evidence(&self, me: Rid, need: Feature, t: i64) -> Vec<Id> {
        let mut days = Set::new();
        self.signals
            .get(&(me, need))
            .into_iter()
            .flatten()
            .filter_map(|&(seq, at)| {
                (at < t && at >= t - 91 * DAY && days.insert(at / DAY)).then_some(seq)
            })
            .collect()
    }
    fn observe(&mut self, t: i64, ev: &Event, shortfall: bool) {
        let mut signal = |who: Rid, need: Feature| {
            let q = self.signals.entry((who, need)).or_default();
            if q.len() >= 32 {
                q.pop_front();
            }
            q.push_back((self.revision, t));
        };
        match ev {
            Event::ActionResolved { id, actions, .. } => {
                for a in actions {
                    match a.primitive {
                        Primitive::Meet { who, .. }
                            if a.ok && !a.effects.iter().any(|(r, _)| *r == who) =>
                        {
                            signal(*id, Feature::Booking)
                        }
                        Primitive::Post { .. } if a.ok && a.minutes >= 15 => {
                            signal(*id, Feature::ShortText)
                        }
                        _ => {}
                    }
                }
            }
            Event::Effects { effects, .. } => {
                for (id, d) in effects {
                    if let Delta::Life { record } = d {
                        if matches!(record.as_ref(), life::Change::Calendar { failed: true, .. }) {
                            signal(*id, Feature::Booking)
                        }
                    }
                }
            }
            Event::Distress { id } => signal(*id, Feature::Budget),
            Event::LivingCosts { id, .. } if shortfall => signal(*id, Feature::Budget),
            _ => {}
        }
    }
}
fn available(w: &World, id: Rid, t: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| life::available(r, t) && !r.real && r.age(t) >= 18)
}
fn present(r: &Resident, t: SimTime) -> &str {
    r.away_now(t).unwrap_or(&r.city)
}
impl App {
    fn built(&self) -> bool {
        self.units >= 2 * self.spec.rules.capabilities.len() as u32
    }
    fn pilot_passed(&self, w: &World, t: SimTime) -> bool {
        self.spec.rules.capabilities.iter().all(|f| {
            self.tested.iter().any(|(&u, tests)| {
                tests.contains(f)
                    && available(w, u, t)
                    && u != self.founder
                    && self.joined(w, u)
                    && !self.team(w, u)
            })
        })
    }
    fn owner(&self, w: &World) -> Option<Rid> {
        self.spec
            .business_id
            .map_or(Some(self.manager), |id| {
                w.businesses.get(&id).filter(|b| b.open).map(|b| b.owner)
            })
            .filter(|id| w.residents.get(id).is_some_and(|r| r.alive))
    }
    fn status(&self, w: &World) -> Status {
        if self.owner(w).is_some() {
            self.stage
        } else {
            Status::Closed
        }
    }
    fn has(&self, f: Feature) -> bool {
        self.spec.rules.capabilities.contains(&f)
    }
    fn admits(&self, w: &World, r: Rid) -> bool {
        !self.blocked.contains(&r)
            && (self.owner(w) == Some(r)
                || match self.spec.rules.audience {
                    Audience::Public => true,
                    Audience::City => w.residents.get(&r).is_some_and(|x| x.city == self.city),
                    Audience::Invite => self.members.contains(&r) || self.invites.contains_key(&r),
                })
    }
    fn joined(&self, w: &World, r: Rid) -> bool {
        self.admits(w, r) && (self.members.contains(&r) || self.owner(w) == Some(r))
    }
    fn team(&self, w: &World, r: Rid) -> bool {
        self.owner(w) == Some(r) || self.partners.contains(&r) && self.joined(w, r)
    }
    fn active(&self, w: &World, t: i64, n: i64) -> usize {
        self.latest
            .iter()
            .filter(|&(&id, &at)| {
                at <= t
                    && at > t - n * DAY
                    && self.joined(w, id)
                    && !self.team(w, id)
                    && id != self.founder
                    && w.residents.get(&id).is_some_and(|r| r.alive)
            })
            .count()
    }
    // Never widen the original cohort by changing the audience. Replies
    // re-check all ancestors: no existence leak for a withdrawn source.
    fn readable(&self, w: &World, t: i64, who: Option<Rid>, n: &Note) -> bool {
        let mut current = n;
        loop {
            if !self.direct(w, t, who, current) {
                return false;
            }
            let Some(id) = current.parent_id else {
                return true;
            };
            let Some(parent) = self.notes.get(&id) else {
                return false;
            };
            if id >= current.entry {
                return false;
            }
            current = parent;
        }
    }
    fn direct(&self, w: &World, t: i64, who: Option<Rid>, n: &Note) -> bool {
        if !self.has(Feature::ShortText)
            || n.expires_minute.is_some_and(|e| t >= e)
            || n.created_minute > t
            || self.blocked.contains(&n.author)
            || who.is_some_and(|id| self.blocked.contains(&id))
        {
            return false;
        }
        let public = n.visibility == "public" && self.spec.rules.audience == Audience::Public;
        match self.status(w) {
            Status::Paused => false,
            Status::Closed => public,
            Status::Live if public => true,
            _ => who.is_some_and(|id| {
                self.joined(w, id)
                    && self
                        .readers
                        .get(&n.entry)
                        .is_none_or(|ids| ids.contains(&id))
            }),
        }
    }
    fn slots(&self, w: &World, t: SimTime, me: Rid) -> Vec<Slot> {
        if !self.has(Feature::Booking)
            || !self.joined(w, me)
            || !matches!(self.status(w), Status::Prototype | Status::Live)
        {
            return vec![];
        }
        self.slots
            .values()
            .filter(|s| s.at_minute > t.0 && self.joined(w, s.host) && available(w, s.host, t))
            .cloned()
            .collect()
    }
    fn card(&self, w: &World, t: i64, id: Id, viewer: Option<Rid>) -> Card {
        let admin = self.status(w) != Status::Closed && viewer.is_some_and(|who| self.team(w, who));
        let rules = self.spec.rules.clone();
        Card {
            app_id: id,
            service_key: format!("resident_app:{id}"),
            name: self.spec.name.clone(),
            purpose: self.spec.purpose.clone(),
            city: self.city.clone(),
            owner_kind: if self.spec.business_id.is_some() {
                "business"
            } else {
                "resident"
            },
            owner_id: self.spec.business_id.unwrap_or(self.manager),
            founder: self.founder,
            work_id: self.work,
            version: self.editions.len() as u32,
            status: self.status(w),
            capabilities: rules.capabilities.clone(),
            rules,
            releases: self.editions.clone(),
            active_7d: admin.then(|| self.active(w, t, 7)),
            active_30d: admin.then(|| self.active(w, t, 30)),
        }
    }
}
impl World {
    /// For a current in-process snapshot; the host supplies the trusted viewer.
    pub fn product_view(&self, id: Id, mut viewer: Option<Rid>) -> Option<View> {
        let a = self.founders.apps.get(&id)?;
        if let Some(r) = viewer {
            if !available(self, r, self.now) {
                return None;
            }
        }
        let t = self.now;
        let notes = a
            .notes
            .values()
            .filter(|n| a.readable(self, t.0, viewer, n))
            .cloned()
            .collect();
        let slots = viewer.map_or_else(Vec::new, |r| a.slots(self, t, r));
        let card = a.card(self, t.0, id, viewer);
        let access = viewer
            .filter(|&r| !a.blocked.contains(&r) && card.status != Status::Closed)
            .map(|r| {
                let member = a.joined(self, r);
                let last_read = a.seen.get(&r).copied().filter(|id| {
                    member
                        && a.notes
                            .get(id)
                            .is_some_and(|n| a.readable(self, t.0, Some(r), n))
                });
                Access {
                    member,
                    partner: member && a.partners.contains(&r),
                    invited: a.invites.contains_key(&r),
                    invited_to_team: a.invites.get(&r) == Some(&true),
                    successor: a.successor == Some(r),
                    ready_for_testing: member && a.built() && card.status == Status::Prototype,
                    last_read,
                }
            });
        viewer = viewer.filter(|&r| {
            a.joined(self, r)
                && a.has(Feature::Budget)
                && matches!(card.status, Status::Prototype | Status::Live)
        });
        let balance = viewer.and_then(|r| a.balances.get(&r).cloned());
        Some(View {
            access,
            card,
            notes,
            slots,
            balance,
        })
    }
}
