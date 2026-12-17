//! Test driver for a copy with MockMind. Advances only via the standard R6 scheduler.
//! The owner CLI never advances time implicitly.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::path::Path;

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(
        args.len() == 3,
        "Usage: freelance_clock COPY.db ABSOLUTE_MINUTE"
    );
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let mut sim = Sim::open_saved(
        Path::new(&args[1]),
        pack,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let target = SimTime(args[2].parse()?);
    ensure!(
        target >= sim.world.now && target <= sim.world.now.plus_days(31),
        "clock range"
    );
    sim.run_until(target)?;
    let w = &sim.world;
    let workers: Vec<_> = w
        .paths
        .iter()
        .flat_map(|(&id, p)| {
            p.history
                .iter()
                .filter(|e| e.activity == "freelance")
                .map(move |e| json!([id, e.at, e.minutes]))
        })
        .collect();
    println!(
        "{}",
        json!({"now":w.now,"digest":format!("{:016x}",w.digest()),"work":workers})
    );
    Ok(())
}
