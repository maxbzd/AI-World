//! Disposable, fictional R6 worlds only. Example of a host opening a hit
//! through #96. No output of resident names, text or model decisions.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Delta,
    pack::Pack,
    policy::{
        Action, Policy, Target, Viewer,
        r6::{Archive, HISTORY},
    },
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{path::Path, time::Instant};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn balances(s: &Sim) -> Vec<(u32, i64)> {
    s.world
        .residents
        .iter()
        .map(|(&id, r)| (id, r.cash_minor))
        .collect()
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(args.len() == 4, "policy96 NEW_DIR seed new|off|copy");
    let dir = Path::new(&args[1]);
    let seed: u64 = args[2].parse()?;
    let mode = &args[3];
    let path = dir.join("world.db");
    ensure!(!dir.exists(), "use a new temporary directory");
    std::fs::create_dir(dir)?;
    let start = Instant::now();
    let s = match mode.as_str() {
        "new" | "off" => {
            let mut sim = Sim::create(&path, pack()?, seed, 24, brain())?;
            sim.run_until(sim.world.now.plus_days(14))?;
            sim
        }
        "copy" => {
            // Only the disposable lab baseline next to this run.
            std::fs::copy(dir.parent().unwrap().join("stock.db"), &path)?;
            Sim::open_saved(&path, pack()?, brain())?
        }
        _ => anyhow::bail!("unknown mode"),
    };
    let game_us = start.elapsed().as_micros();
    ensure!(s.world.seed == seed);
    let snapshot = (s.world.digest(), s.world.now, balances(&s));
    let rows = s.store.load_events()?;
    let revision = rows.len() as u64;
    let world = format!("lab96.{seed}.{mode}");
    let mut opened = 0;
    let mut first = None;
    let mut lookup_us = 0;
    let mut reads = 0;
    {
        let source = Archive {
            sim: &s,
            world_id: &world,
            revision,
        };
        let viewer = Viewer::Resident(1);
        let policy = Policy::new((mode != "off").then_some(&source as _), viewer);
        for (i, (t, event)) in rows.iter().enumerate() {
            let Event::ActionResolved {
                id: actor, actions, ..
            } = event
            else {
                continue;
            };
            for a in actions {
                for (_, delta) in &a.effects {
                    let Delta::Post {
                        id, text, likes, ..
                    } = delta
                    else {
                        continue;
                    };
                    let key = Target::post(&world, HISTORY, *id);
                    let item = policy.open(&key);
                    if mode == "off" || t.0 > s.world.now.0 {
                        ensure!(item.is_none());
                        continue;
                    }
                    let item = item.expect("actual public post");
                    ensure!(item.text == *text && item.card.count == Some((*likes).into()));
                    ensure!(policy.refresh_hit(&item.card.target) == Some(item.card.clone()));
                    ensure!(
                        policy.search(
                            &[key.clone(), key.clone()],
                            text.split_whitespace().next().unwrap()
                        ) == vec![item.card]
                    );
                    ensure!(!policy.decide(Action::Publish, &key).allowed);
                    ensure!(
                        policy
                            .open(&Target::post("different", HISTORY, *id))
                            .is_none()
                    );
                    ensure!(policy.open(&Target::post(&world, 1, *id)).is_none());
                    first.get_or_insert(json!({"source_seq":i+1,"actor":actor,"at_minute":t.0,
                      "post_id":id,"minutes":a.minutes,"amount_minor":a.cash_delta_for(*actor),
                      "likes":likes,"resolution_ok":a.ok}));
                    opened += 1;
                }
            }
        }
        if mode != "off" {
            ensure!(opened > 0);
            let target = Target::post(
                &world,
                HISTORY,
                s.world
                    .posts
                    .iter()
                    .find(|p| p.at <= s.world.now)
                    .unwrap()
                    .id,
            );
            let stale = Archive {
                revision: revision - 1,
                ..source
            };
            ensure!(Policy::new(Some(&stale), viewer).open(&target).is_none());
            reads = 1000;
            let start = Instant::now();
            for _ in 0..reads {
                ensure!(policy.open(&target).is_some());
            }
            lookup_us = start.elapsed().as_micros();
        }
    }
    ensure!(snapshot == (s.world.digest(), s.world.now, balances(&s)));
    ensure!(serde_json::to_vec(&rows)? == serde_json::to_vec(&s.store.load_events()?)?);
    drop(s);
    let restored = Sim::open_saved(&path, pack()?, brain())?;
    ensure!(
        snapshot
            == (
                restored.world.digest(),
                restored.world.now,
                balances(&restored)
            )
    );
    let source = Archive {
        sim: &restored,
        world_id: &world,
        revision,
    };
    let recovered = Policy::new((mode != "off").then_some(&source as _), Viewer::Observer);
    ensure!(
        restored
            .world
            .posts
            .iter()
            .filter(|p| recovered
                .open(&Target::post(&world, HISTORY, p.id))
                .is_some())
            .count()
            == opened
    );
    println!(
        "{}",
        json!({"mode":mode,"seed":seed,"world_id":world,"revision":revision,"now":snapshot.1.0,
        "digest":format!("{:016x}",snapshot.0),"residents":snapshot.2.len(),
        "wallet_sum":snapshot.2.iter().map(|(_,m)|*m).sum::<i64>(),
        "game_us":game_us,"opened":opened,"first":first,"reads":reads,"lookup_us":lookup_us})
    );
    Ok(())
}
