//! Lab only: create two *actual* founding events in a copy of a synthetic R6 world.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;
fn main() -> Result<()> {
    let file = std::env::args()
        .nth(1)
        .ok_or_else(|| anyhow::anyhow!("expected synthetic copy"))?;
    let mut sim = Sim::open_saved(
        Path::new(&file),
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let w = &sim.world;
    if std::env::args().nth(2).as_deref() == Some("--measure") {
        let now = w.now.0;
        let wallet: std::collections::BTreeMap<_, _> = w
            .residents
            .iter()
            .map(|(id, r)| (*id, r.cash_minor))
            .collect();
        let work: Vec<_> = w
            .paths
            .iter()
            .flat_map(|(who, p)| {
                p.history.iter().filter_map(move |e| {
                    (e.activity == "press").then_some((*who, e.at.0, e.minutes))
                })
            })
            .collect();
        println!(
            "{}",
            serde_json::json!({"now":now,"wallet":wallet,"work":work,
            "digest":format!("{:016x}",w.digest())})
        );
        return Ok(());
    }
    ensure!(
        w.now == w.start && w.businesses.is_empty() && w.residents.values().all(|p| !p.real),
        "expected new synthetic world"
    );
    let adult: Vec<_> = w
        .residents
        .values()
        .filter(|p| p.age(w.now) >= 18 && p.alive)
        .map(|p| p.id)
        .collect();
    let founder = *adult
        .iter()
        .max_by_key(|id| w.residents[id].cash_minor)
        .ok_or_else(|| anyhow::anyhow!("no adult founder"))?;
    let others: Vec<_> = adult.into_iter().filter(|a| *a != founder).collect();
    ensure!(others.len() >= 6, "insufficient cast");
    let mut ids = Vec::new();
    for i in 0..2 {
        let actions = sim.act_now(
            founder,
            "Открыть мастерскую",
            vec![Primitive::StartBusiness {
                name: format!("Пробная мастерская {}", i + 1),
                archetype: "consulting".into(),
                pitch: "Помогаем выбрать материалы для ремонта.".into(),
                capital_uah: 5500.,
            }],
            sim.world.now,
        )?;
        ensure!(
            actions.len() == 1 && actions[0].ok,
            "founder refused: {:?}",
            actions[0].note
        );
        ids.push(*sim.world.businesses.last_key_value().unwrap().0);
    }
    println!(
        "{}",
        serde_json::json!({"founder":founder,"staff":others,"firms":ids})
    );
    Ok(())
}
