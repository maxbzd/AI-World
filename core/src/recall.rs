//! Optional one-turn lookup. Only the actor's own past actions and memories are searchable.
//! Never search raw event JSON: it includes effects and other people's private data.
use crate::{events::Event, mind::ResidentView, store::Store, time::SimTime, world::World};
use anyhow::Result;
use std::collections::BTreeSet;

pub fn search(
    store: &Store,
    world: &World,
    view: &ResidentView,
    now: SimTime,
    query: &str,
) -> Result<Vec<String>> {
    let query = query.to_lowercase();
    let keys: BTreeSet<_> = query
        .split(|c: char| !c.is_alphanumeric())
        .filter(|s| s.chars().count() >= 2)
        .take(8)
        .collect();
    if keys.is_empty() {
        return Ok(vec![]);
    }
    let mut hits = Vec::new();
    let mut consider = |source: &str, s: &str| {
        let lower = s.to_lowercase();
        let score = keys.iter().filter(|k| lower.contains(**k)).count();
        if score > 0 {
            hits.push((
                score,
                format!("{} · {}", source, s.chars().take(400).collect::<String>()),
            ));
        }
    };
    let r = &world.residents[&view.id];
    if let Some(p) = &r.portrait {
        for s in &p.memories {
            consider("Личное воспоминание", s);
        }
    }
    for (&with, thread) in &r.threads {
        for m in thread.iter().rev().filter(|m| m.at <= now) {
            consider(
                &m.at.date_string(),
                &format!(
                    "{} #{} · {}",
                    if m.out { "Кому" } else { "От" },
                    with,
                    m.text
                ),
            );
        }
    }
    for (at, ev) in store.events_of(view.id, false, 512)?.into_iter().rev() {
        if at > now {
            continue;
        }
        if let Event::ActionResolved {
            id,
            intent,
            actions,
        } = ev
        {
            // One intent is shared by the complete resolution. Its private receipt
            // must never become a quoted source in a later *ordinary* reflection.
            if id != view.id || crate::society::institutions::internal_receipt(&actions) {
                continue;
            }
            for a in &actions {
                consider(
                    &at.date_string(),
                    &format!(
                        "{} · {} · {}",
                        if a.ok {
                            "Действие"
                        } else {
                            "Отказ"
                        },
                        intent,
                        a.note
                    ),
                );
            }
        }
    }
    hits.sort_by_key(|x| std::cmp::Reverse(x.0));
    let mut seen = BTreeSet::new();
    Ok(hits
        .into_iter()
        .map(|(_, s)| s)
        .filter(|s| seen.insert(s.clone()))
        .take(5)
        .collect())
}
