//! Private, immutable, laboratory-only receipts, not game objects.
//! Only an already selected, successfully delivered message can add one.
use crate::search::Op;
use aiworld_core::{
    rng::Rng,
    society::{Goal, Metric},
    time::{MIN_PER_WEEK, SimTime},
};
use serde::Serialize;

#[derive(Clone, Copy, Serialize, Debug, PartialEq)]
pub struct Step {
    pub seq: usize,
    pub at: i64,
    pub op: Op,
    pub minutes: i64,
    pub cash_before: i64,
    pub delta: i64,
}
#[derive(Clone, Serialize, Debug, PartialEq)]
pub struct Practice {
    pub author: u32,
    pub goal_event: usize,
    pub metric: Metric,
    pub threshold: i64,
    pub before: i64,
    pub after: i64,
    pub steps: [Step; 2],
}
impl Practice {
    pub fn version(&self) -> usize {
        self.steps[1].seq
    }
    pub fn class(&self) -> [Op; 2] {
        self.steps.map(|s| s.op)
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct Receipt {
    pub seq: usize,
    pub at: i64,
    pub to: u32,
    pub record: Practice,
    pub goal_at_delivery: Option<usize>,
}
#[derive(Debug, Default)]
pub struct Inbox(pub Vec<Receipt>);

pub fn agrees(seed: u64, seq: usize, from: u32, to: u32, p: f64) -> bool {
    Rng::keyed(seed, &[0x38, seq as u64, from.into(), to.into()]).chance(p)
}

impl Inbox {
    pub fn deliver(&mut self, r: Receipt) -> bool {
        let seen = |o: &Receipt| o.to == r.to;
        if r.record.author == r.to
            || r.record.version() >= r.seq
            || r.record.steps[1].at > r.at
            || self.personal(r.to).count() >= 3
            || self
                .0
                .iter()
                .any(|o| seen(o) && o.record.version() == r.record.version())
        {
            return false;
        }
        self.0.push(r);
        true
    }
    pub fn personal(&self, id: u32) -> impl Iterator<Item = &Receipt> {
        self.0.iter().filter(move |r| r.to == id)
    }
}

// Censor at the fork; do not replace the recipient's earlier goal with a
// similar one. A past crossing disqualifies even if money was later spent.
pub fn reason(
    r: &Receipt,
    goal: Option<(usize, &Goal, bool)>,
    alive: bool,
    prior: bool,
) -> Option<&'static str> {
    let Some((seq, g, hit)) = goal else {
        return Some("no_goal");
    };
    if !alive {
        return Some("absent");
    }
    if r.goal_at_delivery != Some(seq) || g.since > SimTime(r.at) {
        return Some("new_goal");
    }
    if g.metric == r.record.metric {
        return Some("same_goal");
    }
    if hit {
        return Some("already_hit");
    }
    if g.due < SimTime(52 * MIN_PER_WEEK) {
        return Some("too_early");
    }
    if prior {
        return Some("known");
    }
    None
}
