//! Offline acceptance experiment. No player data or provider calls.
use aiworld_core::{
    initiatives::Stage,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use clap::Parser;
use serde_json::json;
use std::{collections::BTreeSet, path::Path};

#[derive(Parser)]
struct Args {
    #[arg(long, default_value_t = 7101)]
    seed: u64,
    #[arg(long, default_value_t = 8)]
    worlds: u32,
    #[arg(long, default_value_t = 16)]
    people: u32,
    #[arg(long, default_value_t = 52)]
    weeks: u32,
}

fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(args.worlds > 0 && args.people > 0 && args.weeks > 0);
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    for offset in 0..args.worlds {
        let seed = args
            .seed
            .checked_add(u64::from(offset))
            .expect("seed overflow");
        let mut sim = Sim::create(
            Path::new(":memory:"),
            Pack::load(&pack)?,
            seed,
            args.people,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        let until = sim.world.now.plus_days(i64::from(args.weeks) * 7);
        sim.run_until(until)?;
        let registry = &sim.world.initiatives;
        let mut published = 0;
        let mut stopped = 0;
        let mut derivatives = 0;
        let mut transfers = 0;
        let mut published_teams = 0;
        let mut sample = None;
        let mut collaborations = 0;
        let mut trials = 0;
        let mut failed_trials = 0;
        let mut uses = 0;
        let mut paid = 0;
        let mut fields = BTreeSet::new();
        let mut needs = BTreeSet::new();
        let mut pairs = BTreeSet::new();
        let mut tracks = BTreeSet::new();
        for idea in registry.items.values() {
            let c = &idea.card;
            fields.insert(&c.field);
            needs.insert(&c.need);
            pairs.insert((&c.need, &c.method));
            tracks.insert(format!("{:?}", c.track));
            ensure!(c.attempts as usize == idea.steps.len() && c.attempts <= 9);
            trials += idea.steps.len();
            failed_trials += idea.steps.iter().filter(|s| !s.passed).count();
            if c.stage == Stage::Stopped {
                stopped += 1;
            }
            if c.stage == Stage::Published {
                published += 1;
                if c.partner.is_some() {
                    published_teams += 1;
                }
                ensure!(c.owner_work && (c.partner.is_none() || c.partner_work));
                ensure!(idea.steps.iter().filter(|s| s.passed).count() == 3);
                uses += c.users;
                if c.fee_uah > 0 {
                    paid += c.users;
                }
            } else {
                ensure!(c.users == 0);
            }
            if c.partner.is_some() {
                collaborations += 1;
            }
            if let Some(parent) = c.parent {
                let src = &registry.items[&parent].card;
                ensure!(parent < c.id && src.stage == Stage::Published && src.updated <= c.created);
                ensure!(
                    registry.used(c.owner, parent)
                        || src.owner == c.owner
                        || src.partner == Some(c.owner)
                );
                derivatives += 1;
                if c.need != src.need {
                    transfers += 1;
                    if sample.is_none() {
                        sample = Some(json!({
                            "from": src.title, "source_method": src.method,
                            "to": c.title, "method": c.method, "stage": c.stage,
                        }));
                    }
                }
            }
        }
        println!(
            "{}",
            json!({
                "seed":seed,"weeks":args.weeks,"people":args.people,"digest":format!("{:016x}",sim.world.digest()),
                "proposals":registry.items.len(),"published":published,"stopped":stopped,"uses":uses,
                "paid":paid,"derivatives":derivatives,"teams":collaborations,"trials":trials,
                "failed_trials":failed_trials,"fields":fields.len(),"needs":needs.len(),
                "transfers":transfers,"published_teams":published_teams,"example":sample,
                "distinct_pairs":pairs.len(),"tracks":tracks,
            })
        );
    }
    Ok(())
}
