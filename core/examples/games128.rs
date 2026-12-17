//! #128 experiment only. No game logic here: set up a normal creative Work
//! or advance a test copy via R6. Commands and pages go through aiworld-games.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::{env, path::Path};

fn main() -> Result<()> {
    let args = env::args().collect::<Vec<_>>();
    ensure!(
        args.len() >= 3,
        "games128 new|advance|stats DB [seed or minutes]"
    );
    let path = Path::new(&args[2]);
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let arg = || args.get(3).context("missing number");
    let mut sim = if args[1] == "new" {
        let mut s = Sim::create(path, pack, arg()?.parse()?, 8, brain)?;
        let at = s.world.now;
        let author = s
            .world
            .residents
            .values()
            .find(|r| r.age(at) >= 18 && r.alive)
            .context("no author")?
            .id;
        let v = s.act_now(
            author,
            "Придумать игру о приливах",
            vec![Primitive::CreateWork {
                work: "game".into(),
                title: "Три огня отлива".into(),
            }],
            at,
        )?;
        ensure!(
            v.len() == 1 && v[0].ok && v[0].minutes == 240,
            "R6 refused start"
        );
        let mut release = at;
        for _ in 0..9 {
            release = release.next_monthly(1, 0)
        }
        s.run_until(release.plus_minutes(20 * 60))?;
        ensure!(
            s.world.residents[&author]
                .works
                .iter()
                .any(|a| a.id == 1 && a.published.is_some()),
            "R6 did not finish"
        );
        let ids = s.world.alive_ids();
        s.god(
            ids,
            vec![GodOp::SetCash { uah: 5000.0 }],
            "№128 · одинаковый бюджет на копиях",
        )?;
        s
    } else {
        Sim::open_saved(path, pack, brain)?
    };
    if args[1] == "advance" {
        let n: i64 = arg()?.parse()?;
        ensure!((1..=1440 * 60).contains(&n), "out of range");
        sim.run_until(sim.world.now.plus_minutes(n))?;
    }
    let w = &sim.world;
    let people = w
        .residents
        .values()
        .filter(|r| r.alive && r.age(w.now) >= 18 && !r.real)
        .map(|r| {
            let p = w.paths.get(&r.id);
            json!({"id":r.id,"cash":r.cash_minor,"works":r.works,
            "recent":p.map(|p|&p.history),"last":p.and_then(|p|p.last_session)})
        })
        .collect::<Vec<_>>();
    println!(
        "{}",
        json!({"now":w.now.0,"digest":format!("{:016x}",w.digest()),"people":people})
    );
    Ok(())
}
