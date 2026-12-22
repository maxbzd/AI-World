//! Проверка контракта на настоящем движке, без включения ещё одной цели в workspace.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    studio::Founder,
};
use std::{io, path::Path};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let cases: Vec<(String, Founder)> = serde_json::from_reader(io::stdin())?;
    assert!(!cases.is_empty());
    for (id, person) in &cases {
        assert!(!person.real && person.age >= 18, "{id}");
        let mut sim = Sim::create(
            Path::new(":memory:"),
            Pack::load(Path::new("data/world/kyiv-2019"))?,
            13,
            0,
            Brain::new(Box::new(MockMind), CacheMode::Replay),
        )?;
        sim.store.meta_set("studio", "pending")?;
        person.validate(&sim)?;
        let revision = format!("{:016x}", sim.world.digest());
        sim.start_cast(vec![person.clone()], &revision)?;
        let stored = Founder::from_resident(&sim.world.residents[&person.id], sim.world.now);
        assert_eq!(person, &stored, "{id}: данные изменились при старте");
    }
    println!("Founder → start_cast → Founder: {}/{}", cases.len(), cases.len());
    Ok(())
}
