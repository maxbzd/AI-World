use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::{path::Path, time::Instant};

pub fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let dir = args.next().expect("fresh directory");
    let seed: u64 = args.next().expect("seed").parse()?;
    std::fs::create_dir(&dir)?;
    let pack =
        || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"));
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    for variant in ["a", "aa"] {
        let file = Path::new(&dir).join(format!("{variant}.db"));
        let mut s = Sim::create(&file, pack()?, seed, 16, brain())?;
        let authors: Vec<_> = s
            .world
            .residents
            .values()
            .filter(|r| (20..=55).contains(&r.age(s.world.now)) && r.cash_minor >= 1000)
            .map(|r| r.id)
            .take(3)
            .collect();
        ensure!(authors.len() == 3);
        let mut minutes = 0;
        for &id in &authors {
            let a = s.act_now(
                id,
                "Кружок",
                vec![Primitive::Post {
                    text: "Кружок".into(),
                    topic: "встреча".into(),
                }],
                s.world.now,
            )?;
            ensure!(a.len() == 1 && a[0].ok);
            minutes += a[0].minutes;
        }
        ensure!(s.world.posts.len() == 3 && s.world.posts.iter().all(|p| p.text == "Кружок"));
        let digest = s.world.digest();
        drop(s);
        let mut s = Sim::open_saved(&file, pack()?, brain())?;
        ensure!(digest == s.world.digest());
        let t = Instant::now();
        s.run_until(s.world.now.plus_days(1))?;
        let day = t.elapsed().as_micros();
        println!(
            "seed={seed} variant={variant} actors={authors:?} titles=1 post_ids=3 post_mins={minutes} initial={digest:016x} day1={:016x} step_us={day}",
            s.world.digest()
        );
    }
    Ok(())
}
