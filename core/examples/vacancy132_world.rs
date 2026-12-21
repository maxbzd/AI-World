//! Test driver only. All companies are founded through Judge, all time via the real scheduler.
//! No direct insertion of jobs, employees, wages, clocks or balances.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::path::Path;
fn main() -> Result<()> {
    let a: Vec<_> = std::env::args().collect();
    let cmd = a.get(1).context("setup/populate/advance/snapshot")?;
    let db = Path::new(a.get(2).context("db")?);
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut sim = if cmd == "setup" {
        Sim::create(db, pack, a[3].parse()?, 24, brain)?
    } else {
        Sim::open_saved(db, pack, brain)?
    };
    sim.prefetch = 0;
    if cmd == "setup" || cmd == "populate" {
        let ids = sim
            .world
            .residents
            .values()
            .filter(|r| r.alive && !r.real && r.age(sim.world.now) >= 20)
            .map(|r| r.id)
            .take(6)
            .collect::<Vec<_>>();
        ensure!(ids.len() == 6);
        for (i, id) in ids[..3].iter().enumerate() {
            sim.god(
                vec![*id],
                vec![GodOp::AddCash { uah: 400000.0 }],
                "Fixture: capital grant, not natural demand",
            )?;
            if i == 1 {
                sim.god(
                    vec![*id],
                    vec![GodOp::MoveCity {
                        city: "lviv".into(),
                        district: "center".into(),
                    }],
                    "Fixture: remote employer",
                )?;
            }
            let out = sim.act_now(
                *id,
                "Открыть мастерскую",
                vec![Primitive::StartBusiness {
                    name: format!("Workshop {}", i + 1),
                    archetype: "consulting".into(),
                    pitch: "Услуги для вымышленных жителей".into(),
                    capital_uah: 250000.0,
                }],
                sim.world.now,
            )?;
            ensure!(out.iter().any(|x| x.ok), "native founding refused {out:?}");
        }
        println!(
            "{}",
            json!({"ids":ids,"companies":sim.world.businesses.values().map(|b|json!({"id":b.id,"owner":b.owner,"city":b.city})).collect::<Vec<_>>() })
        );
        return Ok(());
    }
    if cmd == "advance" {
        let d: i64 = a[3].parse()?;
        ensure!((1..=100000).contains(&d));
        sim.run_until(SimTime(sim.world.now.0 + d))?;
    } else {
        ensure!(cmd == "snapshot", "unrecognized command")
    }
    println!(
        "{}",
        json!({"now":sim.world.now.0,"residents":sim.world.residents.values().map(|r|json!({"id":r.id,"employer":r.employer,"wage":r.wage_minor,"cash":r.cash_minor,"city":r.city})).collect::<Vec<_>>(),"companies":sim.world.businesses.values().map(|b|json!({"id":b.id,"owner":b.owner,"open":b.open,"staff":b.employees,"cash":b.cash_minor,"city":b.city})).collect::<Vec<_>>() })
    );
    Ok(())
}
