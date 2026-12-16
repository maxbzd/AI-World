//! Only fresh, disposable Kyiv worlds. No user saves, remote models or signed-in services.
use aiworld_core::{
    founders::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, bail};
use serde_json::json;
use std::path::Path;
fn mind() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, mind())
}
// Test-only clock formatter; redaction and SQLite read path are the real server.
mod adapter {
    pub fn format_time(t: i64) -> String {
        t.to_string()
    }
}
#[path = "../../server/src/events_db.rs"]
mod events_db;
include!("../../lab/world-v7-social/85-founders/manual.rs");
include!("../../lab/world-v7-social/85-founders/compose.rs");
fn main() -> Result<()> {
    let a: Vec<_> = std::env::args().collect();
    let db = Path::new(&a[1]);
    if a[2] == "validate" {
        open(db)?;
        return Ok(());
    }
    let seed: u64 = a[3].parse()?;
    if a[2] == "compose" {
        return compose(db, seed, &a[4]);
    }
    if a[2] == "manual" {
        return manual(db, seed, &a[4]);
    }
    let mode = match a[2].as_str() {
        "off" => None,
        "reuse" => Some(Policy::Reuse),
        "parallel" => Some(Policy::Parallel),
        _ => bail!("mode"),
    };
    let world = format!("fresh:{seed}");
    let mut sim = Sim::create(db, pack()?, seed, 20, mind())?;
    let end = sim.world.now.plus_days(365);
    sim.configure_founders(mode.map(|p| (world.as_str(), p)))?;
    if a.len() > 4 {
        sim.run_until(sim.world.now.plus_days(170))?;
        drop(sim);
        sim = open(db)?;
        sim.configure_founders(mode.map(|p| (world.as_str(), p)))?;
    }
    sim.run_until(end)?;
    drop(sim);
    let sim = open(db)?;
    let mut cards = vec![];
    for id in FIRST..sim.world.founders.next_id() {
        let v = sim.world.product_view(id, None).unwrap();
        let work = sim.world.residents[&v.card.founder]
            .works
            .iter()
            .find(|w| w.id == v.card.work_id)
            .unwrap();
        assert_eq!(work.income_minor, 0);
        cards.push(v.card);
    }
    println!(
        "{}",
        json!({"seed":seed,"mode":a[2],"events":sim.world.founders.revision(),"apps":cards})
    );
    Ok(())
}
