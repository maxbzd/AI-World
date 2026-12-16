//! Copy alone into base core/examples/ to measure the unmodified engine.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::{path::Path, time::Instant};

fn main() -> Result<()> {
    let out = std::env::args().nth(1).expect("new output directory");
    std::fs::create_dir(&out)?;
    let pack =
        || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"));
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    for seed in std::env::args().skip(2) {
        let seed: u64 = seed.parse()?;
        let file = Path::new(&out).join(format!("{seed}.db"));
        let mut s = Sim::create(&file, pack()?, seed, 24, brain())?;
        let start = Instant::now();
        for minute in [480, 490, 1920, 1925, 4320] {
            s.run_until(aiworld_core::time::SimTime(minute))?;
        }
        let micros = start.elapsed().as_micros();
        let digest = s.world.digest();
        drop(s);
        let s = Sim::open_saved(&file, pack()?, brain())?;
        ensure!(digest == s.world.digest());
        let events = s.store.load_events()?;
        let hosting = events
            .iter()
            .filter(|(_, ev)| ev.kind() == "hosting")
            .count();
        ensure!(hosting == 0);
        println!(
            "{} {digest:016x} {} {} {} {micros}",
            seed,
            events.len(),
            hosting,
            s.world
                .residents
                .values()
                .map(|r| r.cash_minor)
                .sum::<i64>()
        );
    }
    Ok(())
}
