//! A single private decision across services. This module is opt-in; registration
//! belongs to the integrating branch. No database, posts, or links are mutated.
use super::{FOLLOW_COST, MAX_MINUTES, interest, rng_key, spare_minutes};
use crate::{
    life,
    rng::{Rng, mix},
    time::{MIN_PER_DAY, MIN_PER_WEEK, SimTime},
    world::{PostRec, Resident, World},
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const MAX_ID: u64 = (1 << 53) - 1;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Policy {
    Popular,
    Rotate,
    Personal,
    SecondRead,
    FirstAudience,
    NoRotation,
}

/// Minimal authorized projection at the requested instant. The host resolves
/// viewer, live app, current block/group/follower permissions and account owner.
/// None means *no access* (including missing information). Never cache grants.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Grant {
    pub app_id: u64,
    pub account_id: u64,
    pub owner_id: u32,
    pub post_id: u32,
    pub created_minute: SimTime,
    pub expires_minute: Option<SimTime>,
    pub cost_minutes: i64,
    pub followers_known: Option<u32>,
    pub following: bool,
    pub can_follow: bool,
}

impl Grant {
    fn valid(self, post: &PostRec, when: SimTime) -> bool {
        (1..=MAX_ID).contains(&self.app_id)
            && (1..=MAX_ID).contains(&self.account_id)
            && self.owner_id == post.author
            && self.post_id == post.id
            && self.created_minute == post.at
            && self.created_minute <= when
            && self.expires_minute.is_none_or(|t| when < t)
            && (1..=MAX_MINUTES).contains(&self.cost_minutes)
    }
}

#[derive(Clone, Copy)]
pub struct Slot {
    pub reader: u32,
    pub week: SimTime,
    pub start: SimTime,
    pub policy: Policy,
}

/// A private, world-local summary, not another journal. At most one entry per
/// reader/account and at most 52 recent weeks per reader. The host checkpoints
/// it alongside the decision or rebuilds it; do not expose it to a viewer.
#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct Memory {
    principal: Option<(u64, u32)>,
    last: Option<SimTime>,
    seen: BTreeMap<u64, (u32, SimTime)>,
}

/// Private observations for a synthetic experiment, not an event or an API.
/// An intent to follow is not a successful subscription. The caller must use
/// the ordinary validator and charge two minutes only for a confirmed follow.
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct Choice {
    pub budget: i64,
    pub offered: Vec<u32>,
    pub recommendation: Option<u32>,
    pub opened: bool,
    pub read: Option<Read>,
}
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct Read {
    pub post_id: u32,
    pub app_id: u64,
    pub account_id: u64,
    pub cost_minutes: i64,
    pub following: bool,
    pub prior_post: Option<u32>,
    pub request_follow: bool,
}

fn spare(w: &World, r: &Resident, week: SimTime, start: SimTime) -> i64 {
    if start < week || start >= week.plus_days(1) || start.minute_of_day() < 360 {
        return 0;
    }
    let family = if !r.children.is_empty() {
        90
    } else if r.partner.is_some() {
        30
    } else {
        0
    };
    // Reserve before #80 clips to the 8 minute cap, not after. Check the
    // actual meeting interval at start too; family time is a daily reserve.
    let work = r.occupation.as_ref().map_or_else(
        || {
            if week.weekday() < 5 && r.profession.is_some() {
                480
            } else {
                0
            }
        },
        |o| o.schedule.minutes(week),
    );
    let study = if week.weekday() < 5 && r.studying.is_some() {
        150
    } else {
        0
    };
    let remaining = MIN_PER_DAY - 480 - work - study - family - (start.0 - week.0);
    spare_minutes(w, r, week, start).min(remaining.max(0))
}

/// Claim a weekly decision once across all apps, including a decision not to
/// read. The caller supplies *one* Memory per (world, resident), never per app.
/// No memory lookup or post content escapes the simulation. The grant callback
/// must be a point-in-time projection, not a list of cached recommendations.
pub fn choose(
    w: &World,
    slot: Slot,
    memory: &mut Memory,
    grant: impl Fn(&PostRec, SimTime) -> Option<Grant>,
) -> Option<Choice> {
    let Slot {
        reader,
        week,
        start,
        policy,
    } = slot;
    let r = w.residents.get(&reader)?;
    if r.real
        || !life::available(r, start)
        || week.0 < 0
        || w.paths.get(&reader).and_then(|p| p.last_week) != Some(week)
        || memory.principal.is_some_and(|id| id != (w.seed, reader))
        || memory.last.is_some_and(|t| week < t.plus_days(7))
        || start < week
        || start >= week.plus_days(1)
    {
        return None;
    }
    memory.principal = Some((w.seed, reader));
    memory.last = Some(week);
    memory.seen.retain(|_, (_, at)| *at > week.plus_days(-364));
    let budget = spare(w, r, week, start);
    let mut result = Choice {
        budget,
        offered: vec![],
        recommendation: None,
        opened: false,
        read: None,
    };
    if budget < 1 {
        return Some(result);
    }
    let mut followed = BTreeMap::<u64, (&PostRec, Grant)>::new();
    let mut new = BTreeMap::<u32, (&PostRec, Grant)>::new();
    let mut ids = BTreeSet::new();
    for p in w.posts.iter().rev().take(400) {
        if p.at > week
            || p.at <= week.plus_days(-7)
            || p.author == reader
            || p.id == 0
            || !w
                .residents
                .get(&p.author)
                .is_some_and(|a| a.alive && !a.real)
        {
            continue;
        }
        let Some(g) = grant(p, start).filter(|g| g.valid(p, start)) else {
            continue;
        };
        if !ids.insert(p.id) {
            return None;
        }
        if g.cost_minutes > budget {
            continue;
        }
        if g.following {
            let old = followed.entry(g.account_id).or_insert((p, g));
            if (p.at, p.id) > (old.0.at, old.0.id) {
                *old = (p, g)
            }
        } else {
            let old = new.entry(p.author).or_insert((p, g));
            let better = if policy == Policy::Popular {
                (p.likes, p.id) > (old.0.likes, old.0.id)
            } else {
                (p.at, p.id) > (old.0.at, old.0.id)
            };
            if better {
                *old = (p, g)
            }
        }
    }
    let key = rng_key(w, r, week);
    let offset = mix(w.seed, reader as u64).wrapping_add((week.0 / MIN_PER_WEEK) as u64);
    let rotate = |cold: bool| {
        let pool: Vec<_> = new
            .values()
            .copied()
            .filter(|(_, g)| !cold || g.followers_known == Some(0))
            .collect();
        pool.get((offset % pool.len().max(1) as u64) as usize)
            .copied()
    };
    let explore = Rng::keyed(w.seed, &[0xE808, reader as u64, week.0 as u64]).chance(0.125);
    let pick = match policy {
        Policy::Popular => new.values().copied().max_by_key(|(p, _)| (p.likes, p.id)),
        Policy::Rotate => rotate(false),
        Policy::FirstAudience if explore => rotate(true).or_else(|| rotate(false)),
        Policy::Personal | Policy::SecondRead if explore => rotate(false),
        _ => new.values().copied().max_by_key(|(p, _)| {
            let age = (week.0 - p.at.0) / 60;
            (interest(w, r, p, week) * 8 - age, mix(key, p.author as u64))
        }),
    };
    result.recommendation = pick.map(|(p, _)| p.id);
    let mut menu: Vec<_> = followed.into_values().collect();
    menu.sort_unstable_by_key(|(p, _)| std::cmp::Reverse((p.at, p.id)));
    menu.truncate(4);
    menu.extend(pick);
    result.offered = menu.iter().map(|(p, _)| p.id).collect();
    let mut rng = Rng::keyed(w.seed, &[0xDEC180, reader as u64, week.0 as u64]);
    if menu.is_empty()
        || !rng.chance(0.42 + 0.30 * r.traits.openness as f64 + 0.20 * r.traits.extraversion as f64)
    {
        return Some(result);
    }
    result.opened = true;
    let mut best = 40;
    let mut winner = None;
    for (p, g) in menu {
        let affinity = interest(w, r, p, week);
        let mut draw = Rng::keyed(key, &[0x5CA1, p.author as u64, p.id as u64]);
        let score = affinity + draw.range(-42, 43) + if g.following { 12 } else { 0 };
        if score > best {
            best = score;
            winner = Some((p, g, affinity));
        }
    }
    let Some((p, g, affinity)) = winner else {
        return Some(result);
    };
    let end = start.plus_minutes(g.cost_minutes);
    if !g.valid(p, end) || grant(p, end) != Some(g) {
        return Some(result);
    }
    let prior = memory
        .seen
        .insert(g.account_id, (p.id, week))
        .map(|(pid, _)| pid);
    let probability =
        ((affinity - 28) as f64 / 90.0).clamp(0.02, 0.72) / (1.0 + r.following.len() as f64 * 0.16);
    let finish = end.plus_minutes(FOLLOW_COST);
    let request_follow = !g.following
        && g.can_follow
        && g.cost_minutes + FOLLOW_COST <= budget
        && (policy != Policy::SecondRead || prior.is_some_and(|pid| pid != p.id))
        && rng.chance(probability)
        && g.valid(p, finish)
        && grant(p, finish) == Some(g);
    result.read = Some(Read {
        app_id: g.app_id,
        account_id: g.account_id,
        post_id: p.id,
        cost_minutes: g.cost_minutes,
        following: g.following,
        prior_post: prior,
        request_follow,
    });
    Some(result)
}

#[cfg(test)]
mod tests;
