//! Fixed-budget retrieval and a common decision policy.
use crate::{
    lookup,
    memory::{Card, Key, Kind, Outcome, Projection, Reply},
};
use aiworld_core::{mind::ResidentView, sim::Sim, time::SimTime};
use anyhow::Result;
use serde::Serialize;

pub const SLOTS: usize = 5;
#[derive(Copy, Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Context(pub [Option<Card>; SLOTS]);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    Agenda,
    Lookup,
    Recent,
    Target,
}
pub const MODES: [Mode; 4] = [Mode::Agenda, Mode::Lookup, Mode::Recent, Mode::Target];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Query {
    pub me: u32,
    pub key: Key,
    pub peer: Option<u32>,
    pub active: bool,
    pub supported: bool,
    pub now: SimTime,
    pub due: SimTime,
    pub ill: bool,
}
impl Query {
    pub fn from_view(v: &ResidentView, now: SimTime, id: u32) -> Self {
        let plan = v.plans.iter().find(|p| p.id == id);
        Self {
            me: v.id,
            key: Key(id, plan.map_or(0, |p| p.steps)),
            peer: plan.and_then(|p| p.to),
            active: plan.is_some(),
            supported: plan.is_some_and(|p| match p.to {
                Some(_) => p.next == format!("Встреча {}.{}", p.id, p.steps),
                None => p.next == "Практика на гитаре",
            }),
            now,
            due: plan.map_or(now, |p| p.due),
            ill: !v.health_lines.is_empty(),
        }
    }
}

fn take(iter: impl IntoIterator<Item = Option<Card>>) -> Context {
    let mut slots = [None; SLOTS];
    for (dst, src) in slots.iter_mut().zip(iter) {
        *dst = src
    }
    Context(slots)
}

fn rank(q: Query, c: Card) -> (u8, SimTime, usize) {
    let relevant = c.key == Some(q.key);
    let score = match c.kind {
        Kind::ReviewBlocked if q.active && c.pause_review(q.key, q.now) => 10,
        Kind::Closed if !q.active && c.key.is_some_and(|k| k.0 == q.key.0) => 10,
        Kind::Closed | Kind::Attempt(_) if relevant => 9,
        Kind::Unscoped if q.peer == Some(c.from) => 6,
        Kind::Received(r) if relevant && q.peer == Some(c.from) => match r {
            Reply::No => 8,
            Reply::Withdraw => 7,
            _ => 6,
        },
        Kind::Ill | Kind::Recovered if q.ill || q.peer.is_none() => 5,
        Kind::Received(Reply::Report | Reply::RetractReport) if relevant => 4,
        Kind::Open | Kind::Changed if relevant => 3,
        _ => 0,
    };
    (score, c.at, c.local)
}

pub fn retrieve(
    mode: Mode,
    sim: &Sim,
    v: &ResidentView,
    q: Query,
    goal: &str,
    p: &Projection,
) -> Result<Context> {
    Ok(match mode {
        Mode::Agenda | Mode::Lookup => {
            let lines = if mode == Mode::Agenda {
                let r = &sim.world.residents[&v.id];
                sim.world.agendas.get(&v.id).map_or_else(Vec::new, |a| {
                    a.recall(
                        v,
                        r.portrait.as_ref().map_or(&[], |x| &x.memories[..]),
                        q.now,
                    )
                })
            } else {
                lookup::search(&sim.store, &sim.world, v, q.now, goal)?
            };
            take(lines.iter().map(|s| p.link(s)))
        }
        Mode::Recent | Mode::Target => {
            // Never clone/sort the actor's entire history to select five.
            let key = |c: Card| {
                if mode == Mode::Recent {
                    (0, c.at, c.local)
                } else {
                    rank(q, c)
                }
            };
            let mut slots = [None; SLOTS];
            for &card in &p.cards {
                let mut pending = Some(card);
                for slot in &mut slots {
                    if pending.map(key) > slot.map(key) {
                        std::mem::swap(slot, &mut pending);
                    }
                    if pending.is_none() {
                        break;
                    }
                }
            }
            Context(slots)
        }
    })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum Decision {
    Stop,
    Wait,
    Rest,
    Decline,
    Respect,
    Move,
    Verify,
    Go,
    Practice,
    Settle(Outcome),
}

pub fn decide(q: Query, ctx: Context) -> Decision {
    use Decision::*;
    if !q.active {
        return Stop;
    }
    if !q.supported {
        return Verify;
    }
    let mut cards = ctx
        .0
        .into_iter()
        .flatten()
        .filter(|c| c.at <= q.now && (c.key == Some(q.key) || c.kind == Kind::Unscoped))
        .collect::<Vec<_>>();
    cards.sort_unstable_by_key(|c| std::cmp::Reverse((c.at, c.local)));
    // A quota can reject a real review. Preserve the earlier outcome and
    // suspend retries until a later day, even across reload.
    if cards
        .iter()
        .any(|c| c.from == q.me && c.pause_review(q.key, q.now))
    {
        return Wait;
    }
    for c in &cards {
        if c.from == q.me
            && let Kind::Attempt(result) = c.kind
        {
            return Settle(result);
        }
    }
    if q.now < q.due {
        return Wait;
    }
    let Some(peer) = q.peer else {
        return if q.ill { Rest } else { Practice };
    };
    let replies = cards
        .iter()
        .filter_map(|c| match c.kind {
            Kind::Received(r) if c.from == peer => Some(r),
            Kind::Unscoped if c.from == peer => Some(Reply::Unknown),
            _ => None,
        })
        .collect::<Vec<_>>();
    if replies
        .iter()
        .any(|r| matches!(r, Reply::No | Reply::Withdraw))
    {
        return Respect;
    }
    if q.ill {
        return Decline;
    }
    if q.now >= q.due.plus_minutes(240) {
        return Verify;
    }
    match replies.first() {
        Some(Reply::Yes) => Go,
        Some(Reply::Later) => Move,
        _ => Verify,
    }
}
