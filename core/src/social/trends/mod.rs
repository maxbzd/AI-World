//! Public opt-in circulation, reconstructed from R6 posts. A link is not
//! a listener, ownership, or proof of copying. No text or inbox inference.
use crate::{
    events::Event,
    life,
    model::{Delta, PostId, Primitive, ResidentId, ResolvedAction, Stat},
    rng::{fnv1a, mix},
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
mod commit;
pub(crate) use commit::manifest;
#[cfg(test)]
mod tests;

const LABEL: &str = "AI World · открытая работа v1";
const MAX_ID: u64 = (1 << 53) - 1;
const MAX_DEPTH: usize = 32;
const MAX_FAMILY: usize = 4096;
const MAX_WORKS: usize = 65536;

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Channel {
    pub app_id: u64,
    pub account_id: u64,
    pub service_key: String,
}

/// Each continuation is a new immutable R6 post, never a title lookup.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Reference {
    pub world_id: String,
    pub post_id: PostId,
    pub version: u32,
    pub source_seq: i64,
    pub at_minute: i64,
    pub author: ResidentId,
    pub channel: Channel,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Origin {
    Independent,
    Link { parent: Reference },
    Remix { parent: Reference },
}
impl Origin {
    fn parent(&self) -> Option<&Reference> {
        match self {
            Self::Independent => None,
            Self::Link { parent } | Self::Remix { parent } => Some(parent),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub request_id: String,
    /// Optional completed #112 read. Never expose a reader's receipt in a View.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub read_event: Option<i64>,
    pub world_id: String,
    pub actor: ResidentId,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub channel: Channel,
    pub origin: Origin,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub request: Request,
    pub title: String,
    pub text: String,
}

/// Trusted, viewer-scoped host. Recheck every ancestor for every view.
pub struct Access<'a> {
    pub active_world: &'a str,
    pub can_show: &'a dyn Fn(&Reference) -> bool,
}

/// Never deserialize from resident input. The host checks a live public
/// channel, actor, rights to transform and delivery of the exact parent.
pub struct Admission<'a> {
    pub view: Access<'a>,
    pub actor: ResidentId,
    pub approves: &'a dyn Fn(&Command) -> bool,
    pub free_minutes: i64,
    /// Included in the total cost (0 for a new original or previously paid #112 read; 1..=8 otherwise).
    pub read_minutes: i64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum Reason {
    Committed,
    Denied,
    Conflict,
    Stale,
    Invalid,
    Full,
    Busy,
    Unavailable,
}
type Check<T> = std::result::Result<T, Reason>;

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub target: Option<Reference>,
    pub cost_minutes: i64,
    pub amount_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    payload_version: u8,
    request: Request,
    read_minutes: i64,
    checksum: u64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Credit {
    pub target: Reference,
    pub title: String,
    pub origin: Origin,
    pub cost_minutes: i64,
    pub read_minutes: i64,
}

impl Credit {
    fn outcome(&self) -> Outcome {
        Outcome {
            accepted: true,
            reason: Reason::Committed,
            revision: self.target.source_seq,
            event_refs: vec![self.target.source_seq],
            target: Some(self.target.clone()),
            cost_minutes: self.cost_minutes,
            amount_minor: 0,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum Phase {
    Quiet,
    Wave,
    Saturated,
    Faded,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct View {
    pub revision: i64,
    pub as_of_minute: i64,
    /// Oldest first. Linkers do not become original authors.
    pub path: Vec<Credit>,
    pub links: usize,
    pub remixes: usize,
    pub crossings: usize,
    pub distinct_72h: usize,
    pub new_24h: usize,
    pub phase: Phase,
}

/// Bounded derived index; no second journal, reader profiles or inboxes.
#[derive(Clone, Debug, Default)]
pub struct Trends {
    pub(crate) revision: i64,
    works: BTreeMap<PostId, Credit>,
    families: BTreeMap<PostId, Vec<PostId>>,
    requests: BTreeMap<String, PostId>,
    last: BTreeMap<ResidentId, SimTime>,
    accounts: BTreeMap<u64, (u64, ResidentId)>,
    services: BTreeMap<u64, String>,
    digest: u64,
}

fn key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b":._-".contains(&b))
}

fn content(s: &str, max: usize) -> bool {
    !s.is_empty() && s.trim() == s && s.chars().count() <= max
}

impl Trends {
    pub fn revision(&self) -> i64 {
        self.revision
    }

    pub(crate) fn fingerprint(&self) -> Option<u64> {
        (!self.works.is_empty()).then_some(self.digest)
    }

    fn scope(&self, world: &str) -> bool {
        key(world)
            && self
                .works
                .first_key_value()
                .is_none_or(|(_, c)| c.target.world_id == world)
    }

    fn path<'a>(
        &'a self,
        mut target: &'a Reference,
        mut until: SimTime,
        access: Option<&Access<'_>>,
    ) -> Check<Vec<&'a Credit>> {
        let mut path = vec![];
        loop {
            let Some(credit) = self.works.get(&target.post_id) else {
                return Err(Reason::Denied);
            };
            if &credit.target != target
                || target.at_minute > until.0
                || path.len() >= MAX_DEPTH
                || access
                    .is_some_and(|v| v.active_world != target.world_id || !(v.can_show)(target))
            {
                return Err(Reason::Denied);
            }
            path.push(credit);
            let Some(parent) = credit.origin.parent() else {
                break;
            };
            if parent.source_seq >= target.source_seq {
                return Err(Reason::Denied);
            }
            until = SimTime(target.at_minute);
            target = parent;
        }
        path.reverse();
        Ok(path)
    }

    fn validate(
        &self,
        w: &World,
        at: SimTime,
        r: &Request,
        read: i64,
        access: Option<&Access<'_>>,
    ) -> Check<Option<PostId>> {
        if !self.scope(&r.world_id)
            || !w
                .residents
                .get(&r.actor)
                .is_some_and(|a| !a.real && life::available(a, at))
        {
            return Err(Reason::Denied);
        }
        let ch = &r.channel;
        if self.revision != r.expected_revision || at.0 != r.expected_minute {
            return Err(Reason::Stale);
        }
        if !key(&r.request_id)
            || !key(&ch.service_key)
            || !ch.service_key.bytes().all(|c| !c.is_ascii_uppercase())
            || !(1..=MAX_ID).contains(&ch.app_id)
            || !(1..=MAX_ID).contains(&ch.account_id)
            || self.revision < 1
            || self.revision >= MAX_ID as i64
            || at.0 < 0
            || self.requests.contains_key(&r.request_id)
        {
            return Err(Reason::Invalid);
        }
        if self.works.len() >= MAX_WORKS || w.post_count >= u32::MAX - 1 {
            return Err(Reason::Full);
        }
        if self
            .accounts
            .get(&ch.account_id)
            .is_some_and(|owner| *owner != (ch.app_id, r.actor))
            || self
                .services
                .get(&ch.app_id)
                .is_some_and(|k| k != &ch.service_key)
            || self
                .services
                .iter()
                .any(|(id, k)| k == &ch.service_key && *id != ch.app_id)
        {
            return Err(Reason::Conflict);
        }
        if self
            .last
            .get(&r.actor)
            .is_some_and(|t| at.0 - t.0 < MIN_PER_DAY)
        {
            return Err(Reason::Busy);
        }
        if let Some(p) = r.origin.parent() {
            if let Some(seq) = r.read_event {
                if read != 0 || seq <= p.source_seq || seq > self.revision {
                    return Err(Reason::Invalid);
                }
            } else if !(1..=8).contains(&read) {
                return Err(Reason::Invalid);
            }
            let path = self.path(p, at, access)?;
            let root = path[0].target.post_id;
            if path.len() >= MAX_DEPTH || self.families[&root].len() >= MAX_FAMILY {
                return Err(Reason::Full);
            }
            Ok(Some(root))
        } else if read == 0 && r.read_event.is_none() {
            Ok(None)
        } else {
            Err(Reason::Invalid)
        }
    }

    fn view(&self, at: SimTime, target: &Reference, access: &Access<'_>) -> Check<View> {
        let path = self.path(target, at, Some(access))?;
        let root = &path[0].target;
        let mut visible = Vec::new();
        let (mut links, mut remixes, mut crossings) = (0, 0, 0);
        for id in &self.families[&root.post_id] {
            let c = &self.works[id];
            let Some(parent) = c.origin.parent() else {
                continue;
            };
            if self.path(&c.target, at, Some(access)).is_err() {
                continue;
            }
            if matches!(c.origin, Origin::Link { .. }) {
                links += 1;
            } else {
                remixes += 1;
            }
            crossings += usize::from(parent.channel.app_id != c.target.channel.app_id);
            if c.target.author != root.author {
                visible.push((c.target.at_minute, c.target.author));
            }
        }
        let (distinct_72h, new_24h, phase) = pulse(at.0, &mut visible);
        Ok(View {
            revision: self.revision,
            as_of_minute: at.0,
            path: path.into_iter().cloned().collect(),
            links,
            remixes,
            crossings,
            distinct_72h,
            new_24h,
            phase,
        })
    }
}

// (now - duration, now]. Each resident counts once across all apps.
// A wave in the past must have had a qualifying window of its own.
fn pulse(now: i64, signals: &mut [(i64, ResidentId)]) -> (usize, usize, Phase) {
    signals.sort_unstable();
    let mut recent = BTreeMap::new();
    let mut all = BTreeSet::new();
    let mut new = 0;
    let mut peak = 0;
    let mut left = 0;
    for &(when, author) in signals.iter() {
        let first = all.insert(author);
        if first && when > now - MIN_PER_DAY {
            new += 1;
        }
        while signals[left].0 <= when - 3 * MIN_PER_DAY {
            let old = signals[left].1;
            let count = recent.get_mut(&old).expect("previous insertion");
            *count -= 1;
            if *count == 0 {
                recent.remove(&old);
            }
            left += 1;
        }
        *recent.entry(author).or_insert(0usize) += 1;
        peak = peak.max(recent.len());
    }
    let active = signals
        .iter()
        .rev()
        .take_while(|(t, _)| *t > now - 3 * MIN_PER_DAY)
        .map(|(_, a)| a)
        .collect::<BTreeSet<_>>()
        .len();
    let last = signals.last().map(|(t, _)| now - *t);
    let phase = if active >= 3 && new == 0 && last.is_some_and(|d| d < MIN_PER_DAY) {
        Phase::Saturated
    } else if active >= 3 {
        Phase::Wave
    } else if peak >= 3 && last.is_some_and(|d| d >= 7 * MIN_PER_DAY) {
        Phase::Faded
    } else {
        Phase::Quiet
    };
    (active, new, phase)
}

pub(crate) fn marked(ev: &Event) -> bool {
    matches!(ev,Event::ActionResolved{actions,..} if actions.iter().any(|a|a.trend.is_some()))
}

pub(crate) fn check(w: &World, seq: i64, at: SimTime, ev: &Event) -> Result<()> {
    commit::inspect(w, seq, at, ev).map(|_| ())
}

// Validate before any of the ordinary post effects, also in raw projections.
pub(crate) fn observe(w: &mut World, at: SimTime, ev: &Event) -> Result<()> {
    let seq = w.trends.revision + 1;
    if let Some((credit, root)) = commit::inspect(w, seq, at, ev)? {
        let Event::ActionResolved { actions, .. } = ev else {
            unreachable!()
        };
        let m = actions[0].trend.as_ref().expect("checked");
        let r = &m.request;
        let t = &mut w.trends;
        let id = credit.target.post_id;
        t.works.insert(id, credit);
        t.families.entry(root).or_default().push(id);
        t.last.insert(r.actor, at);
        t.requests.insert(r.request_id.clone(), id);
        t.services
            .insert(r.channel.app_id, r.channel.service_key.clone());
        t.accounts
            .insert(r.channel.account_id, (r.channel.app_id, r.actor));
        t.digest = mix(t.digest, m.checksum);
    }
    w.trends.revision = seq;
    Ok(())
}
