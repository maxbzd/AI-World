//! Headless lab. Only generated worlds, no player saves, network or API keys.
use aiworld_core::{
    lab, life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, ResolvedAction},
    pack::Pack,
    rng::Rng,
    sim::Sim,
    world::World,
};
use anyhow::{Result, ensure};
use clap::Parser;
use std::{
    io::{self, Write},
    path::Path,
};

#[derive(Parser)]
struct Args {
    #[arg(long, default_value_t = 1001)]
    seed: u64,
    #[arg(long, default_value_t = 40)]
    worlds: u32,
    #[arg(long, default_value_t = 14)]
    people: u32,
    #[arg(long, default_value_t = 28)]
    weeks: u32,
}

// Compare alternative lessons from exactly the same state. Only the normal
// simulator advances time. Rejected or unaffordable actions are not failures.
fn sample(w: &World, out: &mut impl Write) -> Result<()> {
    let t = w.now;
    for r in w.residents.values().filter(|r| life::available(r, t)) {
        let mut rng = Rng::keyed(w.seed, &[t.0 as u64, r.id as u64, 0x1ab]);
        let mut topics = vec![
            life::field(r),
            life::SUBJECTS[rng.next_u64() as usize % life::SUBJECTS.len()].0,
        ];
        if let Some(p) = w.paths.get(&r.id) {
            if let Some(e) = p
                .history
                .iter()
                .rev()
                .find(|e| lab::FORMATS.contains(&e.activity.as_str()))
            {
                topics.push(&e.subject);
            }
        }
        topics.sort_unstable();
        topics.dedup();
        for key in topics {
            for (idx, k) in lab::FORMATS.iter().enumerate() {
                let c = life::Choice {
                    activity: k.to_string(),
                    subject: key.into(),
                    ..Default::default()
                };
                let x = lab::features(w, r, t, key, idx);
                let mut a = ResolvedAction::new(c.primitive());
                life::resolve(w, r, t, r.cash_minor, &c, &mut a);
                if !a.ok {
                    continue;
                }
                let entry = a
                    .effects
                    .iter()
                    .find_map(|(_, d)| match d {
                        Delta::Life { record } => match record.as_ref() {
                            life::Change::Session { entry, .. } => Some(entry),
                            _ => None,
                        },
                        _ => None,
                    })
                    .expect("completed lesson");
                let row = serde_json::json!([
                    w.seed,
                    r.id,
                    t.0,
                    key,
                    x,
                    entry.change,
                    entry.minutes,
                    a.cash_delta_for(r.id)
                ]);
                writeln!(out, "{row}")?;
            }
        }
    }
    Ok(())
}
fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(args.worlds > 0 && args.weeks > 0 && args.people > 0);
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let mut out = io::BufWriter::new(io::stdout().lock());
    for i in 0..args.worlds {
        let seed = args.seed.checked_add(i as u64).unwrap();
        let mut s = Sim::create(
            Path::new(":memory:"),
            Pack::load(&pack)?,
            seed,
            args.people,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        for _ in 0..args.weeks {
            s.run_until(s.world.now.plus_days(7))?;
            sample(&s.world, &mut out)?;
        }
        out.flush()?;
        eprintln!("world {seed} complete");
    }
    Ok(())
}
