// Run unchanged against ff81a74 and the connected build with the experiment off.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::Result;
use std::path::Path;
fn stock() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let path = Path::new(&args[1]);
    let seed: u64 = args.get(2).map(|x| x.parse().unwrap()).unwrap_or(85000);
    let mut sim = Sim::create(path, pack()?, seed, 16, stock())?;
    let founder = sim
        .world
        .residents
        .values()
        .find(|r| r.age(sim.world.now) >= 18)
        .unwrap()
        .id;
    let a = sim.act_now(
        founder,
        "legacy app",
        vec![Primitive::CreateWork {
            work: "app".into(),
            title: "Лист".into(),
        }],
        sim.world.now,
    )?;
    assert!(a[0].ok);
    let end = sim.world.now.plus_days(280);
    sim.run_until(sim.world.now.plus_days(160))?;
    drop(sim);
    let mut sim = Sim::open_saved(path, pack()?, stock())?;
    sim.run_until(end)?;
    drop(sim);
    let sim = Sim::open_saved(path, pack()?, stock())?;
    println!(
        "{}",
        serde_json::json!({"founder":founder,"work":sim.world.residents[&founder].works[0],"cost_minutes":a[0].minutes,"events":sim.store.load_events()?.len()})
    );
    Ok(())
}
