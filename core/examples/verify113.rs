//! Independently reopen a synthetic R6 save, not the observer trace.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::{collections::BTreeSet, path::Path};
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let sim = Sim::open_saved(
        Path::new(&args[1]),
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        Brain::new(Box::new(MockMind), CacheMode::Replay),
    )?;
    ensure!(sim.world.residents.values().all(|r| !r.real));
    let mut pairs = BTreeSet::new();
    for (_, event) in sim.store.load_events()? {
        if let Event::ActionResolved { id, actions, .. } = event {
            for step in actions {
                if let Some(origin) = step.follow_origin {
                    ensure!(
                        pairs.insert((id, origin.author))
                            && sim.world.residents[&id].following.contains(&origin.author)
                    );
                }
            }
        }
    }
    println!("{}", serde_json::json!({"confirmed":pairs.len()}));
    Ok(())
}
