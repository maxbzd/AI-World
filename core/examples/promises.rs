//! Natural, synthetic runs only. The caller supplies a new DB path, never a save.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    promises::Mode,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn reopen(sim: Sim, db: &Path) -> Result<Sim> {
    let digest = sim.world.digest();
    let now = sim.world.now;
    let pack = sim.pack;
    drop(sim.store);
    let sim = Sim::open_saved(db, pack, brain())?;
    ensure!(
        sim.world.now == now && sim.world.digest() == digest,
        "reload mismatch"
    );
    Ok(sim)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(
        args.len() == 7,
        "NEW_DB MODE SEED RESIDENTS DAYS RESTART_DAY_OR_ZERO"
    );
    let db = Path::new(&args[1]);
    ensure!(!db.exists(), "refuse existing file");
    let mode = match args[2].as_str() {
        "off" => Mode::Off,
        "strict" => Mode::Strict,
        "scoped" => Mode::Scoped,
        _ => anyhow::bail!("choose off, strict or scoped"),
    };
    let days: i64 = args[5].parse()?;
    let split: i64 = args[6].parse()?;
    ensure!((0..days).contains(&split));
    let pack = Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?;
    let mut sim = Sim::create(db, pack, args[3].parse()?, args[4].parse()?, brain())?;
    sim.promise_mode = mode;
    let start = sim.world.now;
    if split != 0 {
        sim.run_until(start.plus_days(split))?;
        sim = reopen(sim, db)?;
        sim.promise_mode = mode;
    }
    sim.run_until(start.plus_days(days))?;
    let sim = reopen(sim, db)?;
    println!("{:016x}", sim.world.digest());
    Ok(())
}
