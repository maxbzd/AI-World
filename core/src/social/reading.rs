//! A bounded, opt-in weekly decision for the offline mind. It never calls the
//! language model or interprets user text. Only a real public Follow is logged.
use crate::{
    events::Event,
    judge::Judge,
    life,
    mind::DecisionContext,
    model::{Delta, Primitive, ResolvedAction},
    rng::{Rng, fnv1a, mix},
    time::{MIN_PER_DAY, MIN_PER_WEEK, SimTime},
    world::{PostRec, Resident, World},
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const INTENT: &str = "Подписаться из публикации";
const MAX_MINUTES: i64 = 8;
const FOLLOW_COST: i64 = 2;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rule {
    Popular,
    Rotate,
    Personal,
    DirectoryPopular,
    DirectoryRotate,
}

#[derive(Default)]
pub struct Reading {
    pub rule: Option<Rule>,
    /// Opt-in observer for synthetic experiments. Never kept in World, the
    /// journal, a model prompt or the server. No pending state to recover.
    pub observe: Option<fn(&Observation)>,
    /// Counterfactual: suppress exactly one delivery, not the author forever.
    pub omit: Option<Delivery>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Delivery {
    pub reader: u32,
    pub week: SimTime,
    pub post: u32,
}

#[derive(Debug, Serialize)]
pub struct Observation {
    pub reader: u32,
    pub week: SimTime,
    pub start: SimTime,
    pub following: Vec<u32>,
    pub recommendation: Option<u32>,
    pub alternatives: usize,
    pub opened: bool,
    pub read: Option<u32>,
    pub minutes: i64,
    pub requested: bool,
}

/// Public provenance on a single ordinary Follow, not a second effect.
/// Redundant decision key binds reader, source and time. This checks mixed-up
/// records, not adversarial rewriting of every field in an unsigned database.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Origin {
    pub reader: u32,
    pub author: u32,
    pub post: u32,
    pub published: SimTime,
    pub week: SimTime,
    pub decision: String,
}

impl Origin {
    fn new(reader: u32, p: &PostRec, week: SimTime, at: SimTime) -> Self {
        let decision = format!(
            "follow:{}:{}:{}:{}:{}:{}",
            reader, p.author, p.id, p.at.0, week.0, at.0
        );
        Self {
            reader,
            author: p.author,
            post: p.id,
            published: p.at,
            week,
            decision,
        }
    }
}

/// Validate before changing the audience, both live and on saved-game replay.
pub(crate) fn check(w: &World, reader: u32, at: SimTime, actions: &[ResolvedAction]) -> Result<()> {
    let Some(src) = actions.iter().find_map(|a| a.follow_origin.as_ref()) else {
        return Ok(());
    };
    let a = &actions[0];
    let owned = w.posts.iter().find(|p| p.id == src.post);
    ensure!(
        actions.len() == 1
            && a.ok
            && a.minutes == FOLLOW_COST
            && a.price.is_none()
            && a.primitive == Primitive::Follow { who: src.author }
            && matches!(&a.effects[..], [(id,Delta::Follow{target})] if *id==reader && *target==src.author)
            && reader != src.author
            && w.residents
                .get(&reader)
                .is_some_and(|r| r.alive && !r.real && !r.following.contains(&src.author))
            && w.residents
                .get(&src.author)
                .is_some_and(|r| r.alive && !r.real && r.followers < u32::MAX)
            && w.paths.get(&reader).and_then(|p| p.last_week) == Some(src.week)
            && src.week.0 >= 0
            && src.week < at
            && at.0 - src.week.0 < MIN_PER_DAY
            && owned.is_some_and(|p| p.at <= src.week
                && p.at > src.week.plus_days(-7)
                && *src == Origin::new(reader, p, src.week, at)),
        "Не подтверждён источник подписки"
    );
    Ok(())
}

impl Reading {
    pub(crate) fn from_env() -> Self {
        let rule = match std::env::var("AIWORLD_SOCIAL").as_deref() {
            Ok("A") => Some(Rule::Popular),
            Ok("B") => Some(Rule::Rotate),
            Ok("C") => Some(Rule::Personal),
            Ok("D") => Some(Rule::DirectoryPopular),
            Ok("E") => Some(Rule::DirectoryRotate),
            _ => None,
        };
        Self {
            rule,
            ..Self::default()
        }
    }

    pub(crate) fn after_plans(
        &self,
        w: &World,
        reader: u32,
        week: SimTime,
        start: SimTime,
        judge: Judge<'_>,
        context: &DecisionContext,
    ) -> Result<Option<(SimTime, Event)>> {
        let Some(rule) = self.rule else {
            return Ok(None);
        };
        if matches!(rule, Rule::DirectoryPopular | Rule::DirectoryRotate)
            && w.residents.values().any(|person| person.real)
        {
            return Ok(None);
        }
        let r = &w.residents[&reader];
        if r.real || !life::available(r, start) {
            return Ok(None);
        }
        let omit = self
            .omit
            .filter(|x| x.reader == reader && x.week == week)
            .map(|x| x.post);
        let feed = Feed::new(w, r, week, rule, omit);
        let mut obs = Observation {
            reader,
            week,
            start,
            following: feed.follows.iter().map(|p| p.id).collect(),
            recommendation: feed.new.map(|p| p.id),
            alternatives: feed.authors.saturating_sub(1),
            opened: false,
            read: None,
            minutes: 0,
            requested: false,
        };
        let next = feed.choose(w, r, &mut obs);
        if let Some(report) = self.observe {
            report(&obs);
        }
        let Some(post) = next else { return Ok(None) };
        let at = start.plus_minutes(obs.minutes);
        let mut actions = judge.resolve(
            w,
            reader,
            INTENT,
            &[Primitive::Follow { who: post.author }],
            at,
            context,
        )?;
        let [action] = &mut actions[..] else {
            return Ok(None);
        };
        if !action.ok {
            return Ok(None);
        }
        action.follow_origin = Some(Origin::new(reader, post, week, at));
        check(w, reader, at, &actions)?;
        Ok(Some((
            at,
            Event::ActionResolved {
                id: reader,
                intent: INTENT.into(),
                actions,
            },
        )))
    }
}

struct Feed<'a> {
    follows: Vec<&'a PostRec>,
    new: Option<&'a PostRec>,
    authors: usize,
}

impl<'a> Feed<'a> {
    fn new(w: &'a World, r: &Resident, t: SimTime, rule: Rule, omit: Option<u32>) -> Self {
        let mut follows: Vec<&PostRec> = Vec::with_capacity(4);
        let mut new = BTreeMap::<u32, &PostRec>::new();
        // Same bounded 400-post cache as World::view. Never break on an old
        // timestamp: steps of earlier turns can have non-monotone timestamps.
        for p in w.posts.iter().rev() {
            if p.at > t || p.at < t.plus_days(-21) || p.author == r.id {
                continue;
            }
            if r.following.contains(&p.author) {
                if follows.len() < 4 && !follows.iter().any(|x| x.author == p.author) {
                    follows.push(p);
                }
            } else if p.at > t.plus_days(-7)
                && omit != Some(p.id)
                && w.residents
                    .get(&p.author)
                    .is_some_and(|a| a.alive && !a.real && a.followers < u32::MAX)
            {
                let chosen = new.entry(p.author).or_insert(p);
                let better = match rule {
                    Rule::Popular => (p.likes, p.id) > (chosen.likes, chosen.id),
                    _ => (p.at, p.id) > (chosen.at, chosen.id),
                };
                if better {
                    *chosen = p;
                }
            }
        }
        let authors = new.len();
        // Rotate author slots, not posts; posting 100 times buys no extra ticket.
        let rotate = || {
            let offset = mix(w.seed, r.id as u64).wrapping_add((t.0 / MIN_PER_WEEK) as u64);
            new.values()
                .nth((offset % authors.max(1) as u64) as usize)
                .copied()
        };
        let selected = match rule {
            Rule::Popular => new.values().copied().max_by_key(|p| (p.likes, p.id)),
            Rule::Rotate => rotate(),
            Rule::DirectoryPopular | Rule::DirectoryRotate => crate::discovery::web::r6::select(
                w, r, t, rule == Rule::DirectoryRotate, omit,
            ),
            Rule::Personal => {
                let mut rng = Rng::keyed(w.seed, &[0xE808, r.id as u64, t.0 as u64]);
                if rng.chance(0.125) {
                    rotate()
                } else {
                    new.values().copied().max_by_key(|p| {
                        let age = (t.0 - p.at.0) / 60;
                        let score = interest(w, r, p, t) * 8 - age;
                        (score, mix(rng_key(w, r, t), p.author as u64))
                    })
                }
            }
        };
        Self {
            follows,
            new: selected,
            authors,
        }
    }

    /// The reader is not the recommender: a separately keyed attention draw
    /// also competes with new posts from actual subscriptions and doing nothing.
    /// This week's exclusive interval avoids any private seen-post ledger.
    fn choose(&self, w: &World, r: &Resident, obs: &mut Observation) -> Option<&'a PostRec> {
        let t = obs.week;
        let budget = spare_minutes(w, r, t, obs.start);
        if budget < 2 || self.new.is_none() && self.follows.is_empty() {
            return None;
        }
        let mut choice = Rng::keyed(w.seed, &[0xDEC180, r.id as u64, t.0 as u64]);
        if !choice
            .chance(0.42 + 0.30 * r.traits.openness as f64 + 0.20 * r.traits.extraversion as f64)
        {
            return None;
        }
        obs.opened = true;
        let mut best = 40;
        let mut read = None;
        for p in self.follows.iter().copied().chain(self.new) {
            if p.at <= t.plus_days(-7) {
                continue;
            }
            let minutes = 2 + (p.text.chars().take(400).count() / 100) as i64;
            if minutes > budget {
                continue;
            }
            let mut draw = Rng::keyed(rng_key(w, r, t), &[0x5CA1, p.author as u64, p.id as u64]);
            let affinity = interest(w, r, p, t);
            let score = affinity
                + draw.range(-42, 43)
                + if r.following.contains(&p.author) {
                    12
                } else {
                    0
                };
            if score > best {
                best = score;
                read = Some((p, affinity, minutes));
            }
        }
        let (p, affinity, minutes) = read?;
        obs.read = Some(p.id);
        obs.minutes = minutes;
        if r.following.contains(&p.author) || minutes + FOLLOW_COST > budget {
            return None;
        }
        let probability = ((affinity - 28) as f64 / 90.0).clamp(0.02, 0.72)
            / (1.0 + r.following.len() as f64 * 0.16);
        obs.requested = choice.chance(probability);
        obs.requested.then_some(p)
    }
}

fn rng_key(w: &World, r: &Resident, t: SimTime) -> u64 {
    mix(mix(w.seed, r.id as u64), t.0 as u64)
}

fn interest(w: &World, r: &Resident, p: &PostRec, now: SimTime) -> i64 {
    let topic = p.topic.as_str();
    let (inclination, activity, skill) = match topic {
        "work" => (r.traits.conscientiousness, "practice", life::field(r)),
        "fitness" => (r.body.fitness / 100.0, "sport", "fitness"),
        "food" => (r.traits.agreeableness, "chores", "hospitality"),
        "the city" => (r.traits.openness, "walk", "networking"),
        "humor" => (r.traits.extraversion, "party", "writing"),
        "daily life" => (r.traits.agreeableness, "phone", "listening"),
        _ => (r.traits.openness * 0.6, "", ""),
    };
    let practice = !activity.is_empty()
        && w.paths.get(&r.id).is_some_and(|path| {
            path.history
                .iter()
                .rev()
                .take(16)
                .any(|e| e.at <= now && (e.activity == activity || e.subject == skill))
        });
    // Stable idiosyncratic taste independent of name, audience and popularity.
    let taste = Rng::keyed(w.seed, &[0x1A80, r.id as u64, fnv1a(topic.as_bytes())]).range(0, 51);
    taste + (inclination * 40.0) as i64 + if practice { 18 } else { 0 }
}

/// Reserve sleep, paid work and study before offering a small part of the
/// remaining day. Never move an existing plan to make the social slot fit.
fn spare_minutes(w: &World, r: &Resident, week: SimTime, start: SimTime) -> i64 {
    if r.body.energy < 24.0
        || r.cash_minor < 0
        || start < week
        || w.paths.get(&r.id).is_some_and(|p| {
            p.fatigue > 80.0
                || p.booking.as_ref().is_some_and(|b| {
                    b.when >= start.plus_minutes(-120) && b.when < start.plus_minutes(MAX_MINUTES)
                })
        })
    {
        return 0;
    }
    let job = r.occupation.as_ref().map_or_else(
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
    let used = start.0 - week.0;
    (MIN_PER_DAY - 480 - job - study - used)
        .min(22 * 60 - week.minute_of_day() - used)
        .clamp(0, MAX_MINUTES)
}

#[cfg(test)]
mod tests;
