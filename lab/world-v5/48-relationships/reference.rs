//! No policy module, no patch. Generate a synthetic R6 save and clock/digest controls.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;

fn main() -> Result<()> {
    let db = Path::new("r6-lab48.db");
    ensure!(!db.exists(), "use an empty working directory");
    for seed in 480001..=480008 {
        let n = [16, 48, 16, 48][(seed - 480001) as usize % 4];
        let days = if (seed - 480001) % 4 < 2 { 90 } else { 180 };
        let mut s = Sim::create_studio(
            if seed == 480001 {
                db
            } else {
                Path::new(":memory:")
            },
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?,
            seed,
            n,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        s.run_until(s.world.start.plus_days(days))?;
        let journal = serde_json::to_vec(&s.store.load_events()?)?;
        println!(
            "{} {:016x} {:016x}",
            seed,
            s.world.digest(),
            fnv1a(&journal)
        );
    }
    Ok(())
}
