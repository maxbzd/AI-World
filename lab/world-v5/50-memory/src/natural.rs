//! Negative transfer check on untouched MockMind play. Never inject a plan,
//! health event or utterance, never execute advice. Only emit aggregate counts.
use crate::{
    choice::Query,
    memory::{self, Kind},
    stage,
};
use aiworld_core::{pack::Pack, sim::Sim};
use anyhow::{Result, ensure};
use std::path::Path;

pub fn run() -> Result<()> {
    println!(
        "seed,events,cards,opened,changed,closed,active,supported_now,scoped_replies,tagged_attempts"
    );
    let mut pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../data/world/kyiv-2019"))?;
    for seed in 50501..=50508 {
        let db = stage::Scratch::new()?;
        let mut s = Sim::create(&db.db(), pack, seed, 12, stage::brain())?;
        s.run_until(s.world.now.plus_days(30))?;
        let digest = s.world.digest();
        let s = stage::reload(s, &db.db())?;
        ensure!(s.world.digest() == digest);
        let log = s.store.load_events()?;
        let at = s.world.now;
        let (
            mut opened,
            mut changed,
            mut closed,
            mut active,
            mut supported,
            mut replies,
            mut attempts,
            mut total,
        ) = (0, 0, 0, 0, 0, 0, 0, 0);
        for &owner in s.world.residents.keys() {
            let v = s.world.view(owner, at);
            active += v.plans.len();
            supported += v
                .plans
                .iter()
                .filter(|p| Query::from_view(&v, at, p.id).supported)
                .count();
            let mut live = std::collections::BTreeSet::new();
            for c in memory::read(&log, owner, at).cards {
                total += 1;
                match c.kind {
                    Kind::Open => {
                        opened += 1;
                        live.insert(c.key.unwrap().0);
                    }
                    Kind::Closed => {
                        closed += 1;
                        ensure!(live.remove(&c.key.unwrap().0));
                    }
                    Kind::Changed => changed += 1,
                    Kind::Received(_) => replies += 1,
                    Kind::Attempt(_) => attempts += 1,
                    _ => {}
                }
            }
            ensure!(
                live == v.plans.iter().map(|p| p.id).collect(),
                "plan reconstruction failed: {seed} #{owner}"
            );
        }
        println!(
            "{seed},{},{total},{opened},{changed},{closed},{active},{supported},{replies},{attempts}",
            log.len()
        );
        pack = s.pack;
    }
    Ok(())
}
