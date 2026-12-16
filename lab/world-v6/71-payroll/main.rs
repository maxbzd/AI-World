//! Command-line probe for disposable lab-created worlds only.
mod audit;
mod cases;

use aiworld_core::{
    casting::CastBrief,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    studio::Founder,
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::{env, path::Path};

fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(db: &Path) -> Result<Sim> {
    Sim::open_saved(db, pack()?, brain())
}

fn new(db: &Path, seed: u64, n: u32, mode: &str) -> Result<Sim> {
    ensure!(!db.exists(), "never replace a file");
    let mut s = Sim::create_studio(db, pack()?, seed, n, brain())?;
    s.store.meta_set("studio", "pending")?;
    for _ in 0..n.div_ceil(100) {
        s.cast_batch(CastBrief::Realistic, Some(100), true, |_, _, _| {})?;
    }
    let rev = format!("{:016x}", s.world.digest());
    let people = s
        .world
        .residents
        .values()
        .map(|p| Founder::from_resident(p, s.world.now))
        .collect();
    s.start_cast(people, &rev)?;
    if mode == "B" {
        ensure!(cfg!(feature = "period71"));
        s.store.meta_set("payroll71", "calendar-v1")?;
    } else {
        ensure!(mode == "A");
    }
    Ok(s)
}

fn stamp(s: &Sim) -> Value {
    json!({"digest":format!("{:016x}",s.world.digest()), "now":s.world.now})
}

fn main() -> Result<()> {
    let a = env::args().collect::<Vec<_>>();
    let db = Path::new(&a[2]);
    let mut s = match a[1].as_str() {
        "new" => new(db, a[3].parse()?, a[4].parse()?, &a[5])?,
        "cases" => cases::boundaries(db, &a[3])?,
        "read" => {
            let v = match open(db) {
                Ok(s) => stamp(&s),
                Err(e) => json!({"error":format!("{e:#}")}),
            };
            println!("{v}");
            return Ok(());
        }
        "resume" => open(db)?,
        "stop" => {
            let s = open(db)?;
            s.store.meta_set("payroll71", "off")?;
            s
        }
        _ => anyhow::bail!("unknown action"),
    };
    if a[1] != "cases" {
        s.run_until(SimTime(a.last().unwrap().parse()?))?;
    }
    let checkpoint = stamp(&s);
    drop(s);
    let s = open(db)?;
    ensure!(stamp(&s) == checkpoint, "live vs saved");
    let data = audit::run(&s, db)?;
    println!("{data}");
    Ok(())
}
