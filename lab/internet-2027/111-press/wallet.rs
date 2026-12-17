//! One post-hoc probe: re-issue accepted requests, never substitute journal rows.
//! The Python wrapper compares both complete logs with the frozen CLI pair.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    press::{Access, Request},
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;

fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn main() -> Result<()> {
    let file = std::env::args().nth(1).expect("temporary location");
    let db = Path::new(&file);
    ensure!(!db.exists(), "probe requires a new synthetic world");
    let commands: Vec<Request> = serde_json::from_reader(std::io::stdin())?;
    drop(Sim::create(db, pack()?, 111015, 16, brain())?);
    let mut sim = Sim::open_saved(db, pack()?, brain())?;
    for i in 1..=2 {
        let actions = sim.act_now(
            2,
            "Открыть мастерскую",
            vec![Primitive::StartBusiness {
                name: format!("Пробная мастерская {i}"),
                archetype: "consulting".into(),
                pitch: "Помогаем выбрать материалы для ремонта.".into(),
                capital_uah: 5500.,
            }],
            sim.world.now,
        )?;
        ensure!(actions.len() == 1 && actions[0].ok);
    }
    drop(sim);
    let mut issued = 0;
    for days in [1, 7] {
        let mut sim = Sim::open_saved(db, pack()?, brain())?;
        let now = sim.world.now;
        for c in commands.iter().filter(|c| c.expected_minute == now.0) {
            let receipt = sim.press_command(
                Access::Enabled {
                    world_id: "probe-111015",
                    actor: Some(c.actor),
                },
                c.clone(),
            )?;
            ensure!(
                receipt.accepted
                    && receipt.reason == "applied"
                    && receipt.event_refs == [c.expected_revision + 1]
                    && receipt.amount_minor == 0
            );
            issued += 1;
        }
        drop(sim);
        let mut sim = Sim::open(db, pack()?, brain())?;
        sim.chunk_days = Some(7);
        sim.prefetch = 0;
        sim.run_until(now.plus_days(days))?;
    }
    ensure!(issued == commands.len());
    let sim = Sim::open_saved(db, pack()?, brain())?;
    let balances = [1, 3, 4, 5].map(|id| {
        let p = &sim.world.residents[&id];
        [i64::from(id), p.cash_minor, p.deposit_minor]
    });
    println!("{}", serde_json::to_string(&balances)?);
    Ok(())
}
