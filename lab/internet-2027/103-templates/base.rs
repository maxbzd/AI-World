#[path = "worlds.rs"]
mod worlds;
use aiworld_core::time::SimTime;
use anyhow::{Result, ensure};
use serde_json::json;
use std::{env, path::PathBuf, time::Instant};

fn main() -> Result<()> {
    let dir = PathBuf::from(env::args().nth(1).expect("empty directory"));
    for seed in env::args().skip(2) {
        let mut s = worlds::create(&dir.join(format!("{seed}.base.db")), seed.parse()?)?;
        let ids = worlds::sample(&s.world)?;
        let start = s.world.now;
        let now = Instant::now();
        s.run_until(SimTime(start.0 + 7 * 1440))?;
        let step = now.elapsed().as_micros();
        let counts = s.store.event_counts()?;
        ensure!(
            !counts
                .iter()
                .any(|(k, _)| k.contains("builder") || k.contains("site"))
        );
        println!(
            "{}",
            json!({"seed":seed,"sample":ids,"events":counts,"step_us":step})
        );
    }
    Ok(())
}
