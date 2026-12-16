//! Standalone legacy R6 source. Confirm exact effects of successful actions,
//! not intentions or every record that happens to mention the same post ID.
use aiworld_core::{events::Event, model::Delta, sim::Sim, world::PostRec};
use std::collections::BTreeMap;

pub(super) const NAME: &str = "r6";

pub(super) fn confirm(
    sim: &Sim,
    _world: &str,
    _revision: i64,
    posts: &[&PostRec],
) -> Option<BTreeMap<u32, i64>> {
    if posts.is_empty() {
        return Some(BTreeMap::new());
    }
    let pending: BTreeMap<_, _> = posts.iter().map(|p| (p.id, p)).collect();
    let mut seqs = BTreeMap::new();
    for (seq, at, event) in sim.store.news_events(2048).ok()? {
        let Event::ActionResolved {
            id: author,
            actions,
            ..
        } = event
        else {
            continue;
        };
        for action in actions.into_iter().filter(|a| a.ok) {
            for (who, effect) in action.effects {
                let Delta::Post {
                    id, text, topic, ..
                } = effect
                else {
                    continue;
                };
                let Some(p) = pending.get(&id) else { continue };
                if who != author
                    || p.author != author
                    || p.at != at
                    || p.text != text
                    || p.topic != topic
                    || seqs.insert(id, seq).is_some()
                {
                    return None;
                }
            }
        }
    }
    // No partial success if the bounded event window could not confirm an edition.
    (seqs.len() == pending.len()).then_some(seqs)
}
