//! Only disposable synthetic worlds. Private choices go to this process's
//! stdout, never into a world, export or player-facing API.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    social::reading::Delivery,
    time::SimTime,
};
use anyhow::Result;
use std::path::Path;

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let db = Path::new(&args[1]);
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    if args[2] == "validate" {
        Sim::open_saved(db, pack, brain())?;
        return Ok(());
    }
    let seed = args[2].parse()?;
    let n = args[3].parse()?;
    let days = args[4].parse()?;
    let mut sim = Sim::create(db, pack, seed, n, brain())?;
    let end = sim.world.now.plus_days(days);
    let observe = |o: &aiworld_core::social::reading::Observation| {
        println!("{}", serde_json::to_string(o).unwrap())
    };
    sim.reading.observe = Some(observe);
    if args.len() == 8 {
        sim.reading.omit = Some(Delivery {
            reader: args[5].parse()?,
            week: SimTime(args[6].parse()?),
            post: args[7].parse()?,
        });
    }
    if args.get(5).map(String::as_str) == Some("split") {
        sim.run_until(sim.world.now.plus_days(days / 2))?;
        drop(sim);
        sim = Sim::open_saved(db, Pack::load(Path::new("data/world/kyiv-2019"))?, brain())?;
        sim.reading.observe = Some(observe);
    }
    sim.run_until(end)?;
    Ok(())
}
