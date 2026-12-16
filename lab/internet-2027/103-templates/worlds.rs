use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    world::World,
};
use anyhow::{Result, ensure};
use std::{collections::BTreeMap, path::Path};

pub fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
pub fn mind() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
pub fn create(path: &Path, seed: u64) -> Result<Sim> {
    ensure!(!path.exists(), "use an empty directory");
    Sim::create(path, pack()?, seed, 150, mind())
}
pub fn sample(w: &World) -> Result<Vec<u32>> {
    let mut ids = vec![];
    let mut waiting = BTreeMap::new();
    for r in w.residents.values().filter(|r| {
        r.alive && !r.real && r.age(w.now) >= 18 && !w.businesses.values().any(|b| b.owner == r.id)
    }) {
        if ids.len() < 40 {
            ids.push(r.id);
            continue;
        }
        let Some(key) = r.profession.as_deref() else {
            continue;
        };
        if matches!(key, "student" | "pensioner" | "unemployed" | "") {
            continue;
        }
        if let Some(first) = waiting.remove(key) {
            ids.extend([first, r.id]);
        } else {
            waiting.insert(key, r.id);
        }
        if ids.len() == 60 {
            break;
        }
    }
    ensure!(ids.len() == 60, "insufficient sample: {}", ids.len());
    Ok(ids)
}
