//! Opt-in replacement for #80's one recommendation, not its reader/judge.
//! Native R6 has a single public history. Never dereference text as a URL.
//! [[post:12:1]] is an explicit, current-world citation to immutable post 12.
use super::{
    Order,
    graph::{Graph, Node},
    number,
};
use crate::{
    rng::mix,
    time::{MIN_PER_WEEK, SimTime},
    world::{PostRec, Resident, World},
};
use std::collections::BTreeMap;

pub(super) fn citation(word: &str) -> Option<u32> {
    let id = word.strip_prefix("[[post:")?.strip_suffix(":1]]")?;
    u32::try_from(number(id)?).ok()
}

pub(crate) fn select<'a>(
    w: &'a World,
    r: &Resident,
    week: SimTime,
    rotate: bool,
    omit: Option<u32>,
) -> Option<&'a PostRec> {
    // Allow no mixed profiles, no outside authority and no interaction
    // with historical posts no longer in this simulation's bounded cache.
    if w.residents.values().any(|person| person.real) {
        return None;
    }
    let mut docs = BTreeMap::new();
    let mut published = BTreeMap::new();
    for p in &w.posts {
        if p.at > week
            || p.at <= week.plus_days(-7)
            || omit == Some(p.id)
            || !w
                .residents
                .get(&p.author)
                .is_some_and(|a| a.alive && a.followers < u32::MAX)
        {
            continue;
        }
        let node = Node {
            site: p.author,
            likes: p.likes,
            links: p
                .text
                .split_whitespace()
                .filter_map(citation)
                // Require both an earlier journal position and non-future
                // publication time. Turns can log times out of order.
                .filter(|id| published.get(id).is_some_and(|at| *at <= p.at))
                .take(32)
                .collect(),
        };
        published.insert(p.id, p.at);
        if p.id == 0 || docs.insert(p.id, node).is_some() {
            return None;
        }
    }
    let order = if rotate {
        Order::Rotate(mix(w.seed, r.id as u64).wrapping_add((week.0 / MIN_PER_WEEK) as u64))
    } else {
        Order::Popular
    };
    let eligible = |id: &u32| {
        let author = docs[id].site;
        author != r.id && !r.following.contains(&author)
    };
    let id = Graph::build(&docs).rank(&docs, eligible, order, 1).pop()?;
    w.posts.iter().find(|p| p.id == id)
}
