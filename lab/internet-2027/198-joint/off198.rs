use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use std::path::{Path, PathBuf};
fn main() -> Result<()> {
    let path = PathBuf::from(std::env::args().nth(1).context("new lab save")?);
    let seed = std::env::args().nth(2).context("seed")?.parse()?;
    ensure!(!path.exists(), "only fresh lab saves");
    let pack =
        || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"));
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(&path, pack()?, seed, 12, brain())?;
    let id = s
        .world
        .residents
        .values()
        .find(|r| (18..=50).contains(&r.age(s.world.now)))
        .context("founder")?
        .id;
    let act = s.act_now(
        id,
        "Мастерская",
        vec![Primitive::CreateWork {
            work: "app".into(),
            title: "Мастерская".into(),
        }],
        s.world.now,
    )?;
    ensure!(act.len() == 1 && act[0].ok, "real work creation");
    s.run_until(s.world.now.plus_days(200))?;
    ensure!(
        s.world.residents[&id]
            .works
            .iter()
            .any(|w| w.kind == "app" && w.published.is_some()),
        "work not published"
    );
    let digest = s.world.digest();
    drop(s);
    let s = Sim::open_saved(&path, pack()?, brain())?;
    ensure!(s.world.digest() == digest);
    println!(
        "{}",
        serde_json::json!({"seed":seed,"creator":id,"digest":format!("{digest:016x}"),"minute":s.world.now.0})
    );
    Ok(())
}
