//! Optional resident decision at a spare weekly fork. Replay uses only native R6
//! actions. Model input is numeric and restricted to this resident; no network.
use crate::{
    events::Event,
    life,
    model::{Delta, Primitive},
    store::Store,
    time::SimTime,
    world::{Resident, World},
};
use anyhow::Result;
use serde::Serialize;
use std::{cmp::Reverse, collections::BTreeMap};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum Mode {
    Rules,
    Model,
    Hybrid,
}
impl Mode {
    pub(crate) fn from_env() -> Option<Self> {
        match std::env::var("AIWORLD_NET_CHOICE").as_deref() {
            Ok("rules") => Some(Self::Rules),
            Ok("model") => Some(Self::Model),
            Ok("hybrid") => Some(Self::Hybrid),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
pub enum Target {
    Reply(u32),
    Follow(u32),
    Join(u32),
}
pub const INTENT: &str = "Выбор жителя в сети";
const REPLIES: [&str; 2] = [
    "Спасибо, я получил сообщение.",
    "Понял, благодарю за новости.",
];
fn acknowledgement(s: &str) -> bool {
    REPLIES.contains(&s)
}
impl Target {
    fn kind(self) -> usize {
        match self {
            Self::Reply(_) => 0,
            Self::Follow(_) => 1,
            Self::Join(_) => 2,
        }
    }
    pub fn primitive_for(self, w: &World, actor: u32, at: SimTime) -> Primitive {
        match self {
            Self::Follow(who) => Primitive::Follow { who },
            Self::Join(group) => Primitive::JoinGroup { group },
            Self::Reply(to) => Primitive::Message {
                to,
                // Native Judge rejects a duplicate recent utterance. Only change
                // acknowledgement after a *new* non-ack incoming turn was projected.
                text: if w
                    .residents
                    .get(&actor)
                    .and_then(|r| r.threads.get(&to))
                    .and_then(|th| th.iter().rev().find(|l| l.out && l.at <= at))
                    .is_some_and(|l| l.text == REPLIES[0])
                {
                    REPLIES[1]
                } else {
                    REPLIES[0]
                }
                .into(),
            },
        }
    }
    fn minutes(self) -> i64 {
        match self {
            Self::Reply(_) => 3, // both acknowledgements have fewer than 30 characters
            Self::Follow(_) => 2,
            Self::Join(_) => 60,
        }
    }
    pub fn seen(self, w: &World, who: u32) -> bool {
        // actual application effect, not accepted intent
        match self {
            Self::Reply(to) => w
                .residents
                .get(&to)
                .and_then(|r| r.threads.get(&who))
                .and_then(|th| th.last())
                .is_some_and(|m| !m.out && acknowledgement(&m.text)),
            Self::Follow(x) => w
                .residents
                .get(&who)
                .is_some_and(|r| r.following.contains(&x)),
            Self::Join(x) => w.groups.get(&x).is_some_and(|g| g.members.contains(&who)),
        }
    }
    pub fn matches(self, who: u32, effects: &[(u32, Delta)]) -> bool {
        effects.iter().any(|(id, d)| {
            *id == who
                && match (self, d) {
                    (Self::Reply(peer), Delta::Message { to, text }) => {
                        peer == *to && acknowledgement(text)
                    }
                    (Self::Follow(peer), Delta::Follow { target }) => peer == *target,
                    (Self::Join(group), Delta::GroupJoin { id }) => group == *id,
                    _ => false,
                }
        })
    }
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum Outcome {
    Offline,
    Defer,
    Refuse,
    Use(Target),
}
#[derive(Debug, Serialize)]
pub struct Decision {
    pub outcome: Outcome,
    pub minutes: i64,
    pub shortlist: Vec<Target>,
    pub model_asked: bool,
    /// Distinguish rejected returned advice from cold-start abstention.
    pub model_answered: bool,
    pub fallback: bool,
    pub samples: u16,
}
// Host can only remove opportunities or reduce available minutes. Advice is
// always rechecked against the bounded eligible set, whichever model supplied it.
#[derive(Default, Clone, Copy)]
pub struct Limits {
    pub hide: Option<Target>,
    pub cap: Option<u16>,
    pub busy: bool,
    pub reverse: bool,
    pub advice: Option<Target>,
}

fn has(r: &Resident, ids: &[&str], t: SimTime, end: SimTime) -> bool {
    r.items.iter().any(|i| {
        ids.contains(&i.category.as_str())
            && i.bought_at <= t
            && (i.valid_days == 0
                || i.valid_days > 0
                    && end.0.saturating_sub(i.bought_at.0) <= i.valid_days.saturating_mul(1440))
    })
}
fn connected(r: &Resident, t: SimTime, end: SimTime) -> bool {
    (has(r, &["smartphone"], t, end) && has(r, &["mobile_plan_month"], t, end))
        || (r.away_now(t).is_none()
            && has(r, &["laptop", "desktop_pc"], t, end)
            && has(r, &["internet_home_month"], t, end))
}
fn time(w: &World, r: &Resident, t: SimTime) -> i64 {
    let tod = t.minute_of_day();
    if !(420..1380).contains(&tod) || r.body.energy < 24.0 {
        return 0;
    }
    let job = r.occupation.as_ref().map_or_else(
        || {
            if r.profession.is_some() && t.weekday() < 5 {
                480
            } else {
                0
            }
        },
        |o| o.schedule.minutes(t),
    );
    let shift_end = 540
        + job
        + if t.weekday() < 5 && r.studying.is_some() {
            150
        } else {
            0
        };
    if shift_end > 540 && (540..shift_end).contains(&tod) {
        return 0;
    }
    let mut left = (1380 - tod).min(60);
    if shift_end > 540 && tod < 540 {
        left = left.min(540 - tod);
    }
    if let Some(p) = w.paths.get(&r.id) {
        if p.fatigue > 80.0 {
            return 0;
        }
        if let Some(b) = &p.booking {
            if t >= b.when && t < b.when.plus_minutes(120) {
                return 0;
            }
            if b.when > t {
                left = left.min(b.when.0 - t.0);
            }
        }
    }
    left
}
// Finite family of native capabilities, not a list of product/brand names. The
// slot IDs point into the trusted world projection; strings never become commands.
fn offers(w: &World, r: &Resident, t: SimTime) -> BTreeMap<Target, i32> {
    let mut out = BTreeMap::new();
    let path = w.paths.get(&r.id);
    let habit = |k: &str| {
        path.and_then(|p| p.habits.get(k))
            .copied()
            .unwrap_or(0.)
            .clamp(0., 20.) as i32
    };
    let goals = w.agendas.get(&r.id);
    let peer_goal = |who| goals.is_some_and(|a| a.active.iter().any(|g| g.to == Some(who)));
    let peer = |id: &u32| *id != r.id && w.residents.get(id).is_some_and(|p| p.alive && !p.real);
    // A real incoming conversation (not someone else's inbox or text from an
    // aggregate). Ignore a line if our most recent turn already answered it.
    for m in r
        .inbox
        .iter()
        .filter(|m| m.at <= t && m.at >= t.plus_days(-7) && peer(&m.from))
    {
        let round = r
            .threads
            .get(&m.from)
            .and_then(|th| th.iter().rev().find(|l| l.at <= t));
        // Match the latest delivered line including contents (two different
        // incoming messages may share a simulated minute). After our outgoing
        // turn it is no longer actionable. Neither protocol ack starts a loop.
        if !round.is_some_and(|l| {
            !l.out && l.at == m.at && l.text == m.text && !acknowledgement(&l.text)
        }) {
            continue;
        }
        let closeness = r
            .relations
            .get(&m.from)
            .copied()
            .unwrap_or(0.)
            .clamp(-1., 1.);
        out.insert(
            Target::Reply(m.from),
            55 + (closeness * 25.) as i32 + habit("phone") + 25 * i32::from(peer_goal(m.from)),
        );
    }
    // Public discovery: only the currently visible trending post, never all
    // products or unrestricted service inventory. No hidden text leaves this layer.
    let view = w.view_at(r.id, t, true);
    if let Some(post) = view.feed.iter().find(|p| {
        p.trending
            && peer(&p.author_id)
            && !r.following.contains(&p.author_id)
            && w.residents[&p.author_id].followers < u32::MAX
    }) && let Some(p) = w
        .posts
        .iter()
        .filter(|p| p.at <= t && p.at >= t.plus_days(-7) && p.author == post.author_id)
        .max_by_key(|p| (p.likes, p.id))
    {
        let fit = goals.is_some_and(|a| {
            a.active.iter().any(|g| {
                p.topic
                    .split_whitespace()
                    .filter(|s| s.len() >= 3)
                    .any(|s| {
                        g.goal
                            .to_lowercase()
                            .split_whitespace()
                            .any(|term| term == s.to_lowercase())
                    })
            })
        });
        out.insert(
            Target::Follow(p.author),
            34 + (r.traits.openness * 25.) as i32 + habit("phone") + 30 * i32::from(fit),
        );
    }
    if w.groups
        .values()
        .filter(|g| g.members.contains(&r.id))
        .take(4)
        .count()
        < 4
    {
        for i in w
            .society
            .invites(r.id, t)
            .filter(|i| i.expires > t && peer(&i.from) && w.society.may_join(r.id, i.group, t))
        {
            if w.groups.get(&i.group).is_some_and(|g| {
                g.founded <= t && g.members.len() < 40 && !g.members.contains(&r.id)
            }) {
                out.insert(
                    Target::Join(i.group),
                    47 + habit("party") + 30 * i32::from(peer_goal(i.from)),
                );
            }
        }
    }
    out
}
// Personal posterior-predictive model: empirical success by action family with
// Laplace prior. Rebuilt from at most 32 recent actor events, never from test labels.
fn history(who: u32, t: SimTime, store: &Store) -> Result<[(u16, u16); 3]> {
    let mut counts = [(0u16, 0u16); 3];
    for (at, e) in store.events_of(who, false, 32)? {
        let Event::ActionResolved { id, actions, .. } = e else {
            continue;
        };
        if id != who || at > t {
            continue;
        }
        for a in actions {
            let (k, confirmed) = match a.primitive {
                Primitive::Message { to, ref text } => (
                    0,
                    a.effects.iter().any(|(id, d)| {
                        *id == who && matches!(d,Delta::Message{to:b,text:m} if *b==to && m==text)
                    }),
                ),
                Primitive::Follow { who: peer } => {
                    (1, Target::Follow(peer).matches(who, &a.effects))
                }
                Primitive::JoinGroup { group } => (2, Target::Join(group).matches(who, &a.effects)),
                _ => continue,
            };
            // Only a bounded number of recent outcomes per actor enters the estimator.
            if counts[k].1 < 512 {
                counts[k].1 += 1;
                if a.ok && confirmed {
                    counts[k].0 += 1;
                }
            }
        }
    }
    Ok(counts)
}
pub fn decide(
    w: &World,
    store: &Store,
    id: u32,
    t: SimTime,
    mode: Mode,
    limits: Limits,
) -> Result<Decision> {
    let mut d = Decision {
        outcome: Outcome::Offline,
        minutes: 0,
        shortlist: vec![],
        model_asked: false,
        model_answered: false,
        fallback: false,
        samples: 0,
    };
    // Match the saved-game calendar and leave room for bounded lookahead.
    if !(0..=SimTime::from_ymd(9999, 12, 31).0).contains(&t.0) {
        return Ok(d);
    }
    let Some(r) = w.residents.get(&id) else {
        return Ok(d);
    };
    if r.real
        || !life::available(r, t)
        || r.attention == Some(0)
        || !connected(r, t, t.plus_minutes(1))
    {
        return Ok(d);
    }
    let mut rows: Vec<_> = offers(w, r, t)
        .into_iter()
        .filter(|(k, _)| Some(*k) != limits.hide)
        .collect();
    if rows.is_empty() {
        return Ok(d);
    }
    let free = if limits.busy {
        0
    } else {
        time(w, r, t).min(i64::from(limits.cap.unwrap_or(u16::MAX)))
    };
    rows.retain(|(k, _)| k.minutes() <= free && connected(r, t, t.plus_minutes(k.minutes())));
    if rows.is_empty() {
        d.outcome = Outcome::Defer;
        return Ok(d);
    }
    if limits.reverse {
        rows.reverse();
    }
    rows.sort_by_key(|(target, score)| (Reverse(*score), *target));
    rows.truncate(3);
    d.shortlist = rows.iter().map(|(k, _)| *k).collect();
    // Strongly negative relationship, or little personal interest: explicit refusal.
    const FLOOR: i32 = 41;
    let rule = (rows[0].1 >= FLOOR).then_some(rows[0].0);
    let pick = if mode == Mode::Rules {
        rule
    } else {
        d.model_asked = true;
        let h = history(id, t, store)?;
        d.samples = h.iter().map(|(_, n)| *n).sum();
        // Compare exact fractions, using canonical tie breaks (not feed position).
        let cmp = |a: Target, b: Target| {
            let (sa, na) = h[a.kind()];
            let (sb, nb) = h[b.kind()];
            (u32::from(sa + 1) * u32::from(nb + 2))
                .cmp(&(u32::from(sb + 1) * u32::from(na + 2)))
                .then_with(|| b.cmp(&a))
        };
        let learned = rows
            .iter()
            .map(|(k, _)| *k)
            .filter(|k| h[k.kind()].1 > 0)
            .max_by(|a, b| cmp(*a, *b));
        let prop = limits.advice.or(learned);
        d.model_answered = prop.is_some();
        let safe = prop.filter(|p| rows.iter().any(|(k, _)| k == p));
        if mode == Mode::Model {
            safe
        } else {
            let reliable = safe.filter(|k| {
                let (s, n) = h[k.kind()];
                n >= 2
                    && s * 2 >= n
                    && rows
                        .iter()
                        .any(|(q, v)| q == k && *v >= FLOOR && *v >= rows[0].1 - 12)
            });
            if reliable.is_none() {
                d.fallback = true;
            }
            reliable.or(rule)
        }
    };
    d.outcome = pick.map_or(Outcome::Refuse, Outcome::Use);
    d.minutes = pick.map_or(0, Target::minutes);
    Ok(d)
}
