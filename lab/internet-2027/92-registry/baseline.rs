//! This example also runs on unmodified 5f3e190d by copying just these two files.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::{collections::BTreeSet, path::Path, time::Instant};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

pub fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let out = args
        .next()
        .ok_or_else(|| anyhow::anyhow!("new output directory required"))?;
    let seed: u64 = args.next().unwrap_or("92001".into()).parse()?;
    std::fs::create_dir(&out)?;
    let pack =
        || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"));
    for run in ["a", "repeat"] {
        let file = Path::new(&out).join(format!("{run}.db"));
        let mut s = Sim::create(&file, pack()?, seed, 12, brain())?;
        let authors: Vec<_> = s
            .world
            .residents
            .values()
            .filter(|r| (18..=50).contains(&r.age(s.world.now)))
            .map(|r| r.id)
            .take(2)
            .collect();
        ensure!(authors.len() == 2, "not enough adults");
        let mut minutes = 0;
        for &id in &authors {
            let a = s.act_now(
                id,
                "Мастерская",
                vec![Primitive::CreateWork {
                    work: "app".into(),
                    title: "Мастерская".into(),
                }],
                s.world.now,
            )?;
            ensure!(a.len() == 1 && a[0].ok, "{id}: {a:?}");
            minutes += a[0].minutes;
        }
        let t = Instant::now();
        s.run_until(s.world.now.plus_days(200))?;
        let elapsed = t.elapsed().as_millis();
        let digest = s.world.digest();
        drop(s);
        let s = Sim::open_saved(&file, pack()?, brain())?;
        ensure!(digest == s.world.digest());
        let mut title = BTreeSet::new();
        let mut local = BTreeSet::new();
        let mut pair = BTreeSet::new();
        for &a in &authors {
            let w = &s.world.residents[&a].works[0];
            ensure!(w.kind == "app" && w.published.is_some());
            title.insert(&w.title);
            local.insert(w.id);
            pair.insert((a, w.id));
        }
        ensure!((title.len(), local.len(), pair.len()) == (1, 1, 2));
        println!(
            "{seed} {run} {authors:?} keys={}/{}/{} min={minutes} now={} firms={} digest={digest:016x} elapsed_ms={elapsed}",
            title.len(),
            local.len(),
            pair.len(),
            s.world.now.0,
            s.world.businesses.len()
        );
    }
    Ok(())
}
