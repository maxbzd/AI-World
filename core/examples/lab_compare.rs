//! Paired fresh runs, measuring the sessions that actually happened.
use aiworld_core::{
    events::Event,
    lab, life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Delta,
    pack::Pack,
    sim::Sim,
};
use anyhow::Result;
use clap::Parser;
use std::path::Path;

#[derive(Parser)]
struct Args {
    #[arg(long, default_value_t = 3001)]
    seed: u64,
    #[arg(long, default_value_t = 30)]
    worlds: u32,
    #[arg(long, default_value_t = 12)]
    people: u32,
    #[arg(long, default_value_t = 26)]
    weeks: u32,
}

fn main() -> Result<()> {
    let args = Args::parse();
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    for i in 0..args.worlds {
        let seed = args.seed.checked_add(i as u64).unwrap();
        for enabled in [false, true] {
            let mut s = Sim::create(
                Path::new(":memory:"),
                Pack::load(&pack)?,
                seed,
                args.people,
                Brain::new(Box::new(MockMind), CacheMode::Record),
            )?;
            let start = s.world.digest();
            if enabled {
                for id in 1..=args.people {
                    s.set_study_model(id, true)?;
                }
            }
            s.run_until(s.world.now.plus_days(7 * i64::from(args.weeks)))?;
            let mut formats = [0; 6];
            let (mut improved, mut lost, mut minutes, mut change) = (0, 0, 0i64, 0f64);
            for (_, ev) in s.store.load_events()? {
                let Event::ActionResolved { actions, id, .. } = ev else {
                    continue;
                };
                if id > args.people {
                    continue;
                }
                for a in actions.iter().filter(|a| a.ok) {
                    for (person, d) in &a.effects {
                        if *person != id {
                            continue;
                        }
                        let Delta::Life { record } = d else { continue };
                        let life::Change::Session { entry, .. } = record.as_ref() else {
                            continue;
                        };
                        if let Some(idx) = lab::FORMATS.iter().position(|k| *k == entry.activity) {
                            formats[idx] += 1;
                            minutes += entry.minutes;
                            change += entry.change as f64;
                            improved += (entry.change > 0.01) as usize;
                            lost += (entry.change < -0.01) as usize;
                        }
                    }
                }
            }
            println!(
                "{}",
                serde_json::json!({"seed":seed,"start":format!("{start:016x}"),"enabled":enabled,"formats":formats,"improved":improved,"lost":lost,"minutes":minutes,"gain":change})
            );
        }
    }
    Ok(())
}
