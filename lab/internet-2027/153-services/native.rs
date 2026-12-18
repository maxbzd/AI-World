// Controlled intervention, not organic development. Run only on a new synthetic world.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use std::path::Path;
fn main() -> Result<()> {
    let raw = std::env::args().nth(1).context("fresh world")?;
    let db = Path::new(&raw);
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let mut sim = Sim::open_saved(db, pack, Brain::new(Box::new(MockMind), CacheMode::Record))?;
    ensure!(
        sim.world.seed == 153024 && sim.world.now == sim.world.start,
        "only untouched synthetic seed 153024"
    );
    let i = sim
        .world
        .alive_ids()
        .into_iter()
        .find(|i| sim.world.residents[i].age(sim.world.now) >= 18 && !sim.world.residents[i].real)
        .context("adult")?;
    let a = sim.act_now(
        i,
        "Сделать игру для владельца",
        vec![Primitive::CreateWork {
            work: "game".into(),
            title: "Двор созвездий".into(),
        }],
        sim.world.now,
    )?;
    ensure!(a.len() == 1 && a[0].ok, "no game: {a:?}");
    let work = sim.world.residents[&i]
        .works
        .iter()
        .find(|x| x.kind == "game" && x.title == "Двор созвездий")
        .context("no work")?;
    println!(
        "{}",
        serde_json::json!({"assigned_author":i,"work":work.id,"kind":work.kind,"published":work.published,"creation_minutes":a[0].minutes})
    );
    Ok(())
}
