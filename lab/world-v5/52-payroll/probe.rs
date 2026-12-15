//! Disposable R6 Studio; never call providers or open a player profile.
use aiworld_core::{
    casting::CastBrief,
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    studio::Founder,
};
use anyhow::{Result, ensure};
use serde_json::json;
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

fn game(db: &Path, seed: u64, n: u32, days: i64) -> Result<Sim> {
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
    s.run_until(s.world.start.plus_days(days))?;
    let stamp = (s.world.digest(), s.world.now);
    drop(s);
    let s = open(db)?;
    ensure!(stamp == (s.world.digest(), s.world.now), "reopen");
    Ok(s)
}

fn baseline(dir: &Path) -> Result<()> {
    let s = game(&dir.join("normal.db"), 43011, 24, 40)?;
    let rid = 14;
    let r = &s.world.residents[&rid];
    let mut hits = vec![];
    for (i, (at, e)) in s.store.load_events()?.into_iter().enumerate() {
        let amount = match &e {
            Event::Payday { id, amount_minor } if *id == rid => *amount_minor,
            Event::BusinessMonthly { wages, .. } => match wages.iter().find(|(id, _)| *id == rid) {
                Some((_, v)) => *v,
                None => continue,
            },
            _ => continue,
        };
        hits.push((at, e, amount));
        let (t, ev, _) = hits.last().unwrap();
        let db = dir.join(format!("dup{i}.db"));
        s.fork(&db, None)?;
        let copy = open(&db)?;
        copy.store.append(*t, ev)?;
        drop(copy);
        let change = open(&db).map(|x| x.world.residents[&rid].cash_minor - r.cash_minor);
        println!(
            "{}",
            json!({"seq":i+1,"date":t.date_string(),"event":ev.kind(),"paid":amount,"extra":change.ok()})
        );
    }
    ensure!(
        hits.len() == 2 && hits[0].2 == 1301070 && hits[1].2 == 2082722,
        "#42 changed"
    );
    Ok(())
}

mod contracts;
mod ledger;
fn main() -> Result<()> {
    let args = env::args().collect::<Vec<_>>();
    if args.len() == 2 {
        return baseline(Path::new(&args[1]));
    }
    let db = Path::new(&args[2]);
    match args[1].as_str() {
        "contracts" => println!("{}", contracts::check(db)?),
        "boundaries" => println!("{}", contracts::boundaries(db)?),
        "reopen" => match open(db) {
            Ok(s) => println!(
                "{}",
                json!({"digest":format!("{:016x}",s.world.digest()),"clock":s.world.now.0})
            ),
            Err(err) => println!("{}", json!({"error":format!("{err:#}")})),
        },
        "new" => {
            let s = game(db, args[3].parse()?, args[4].parse()?, args[5].parse()?)?;
            println!("{}", ledger::audit(&s)?);
        }
        "resume" => {
            let mut s = open(db)?;
            s.run_until(s.world.start.plus_days(args[3].parse()?))?;
            println!("{}", ledger::audit(&s)?);
        }
        _ => anyhow::bail!("unknown mode"),
    }
    Ok(())
}
