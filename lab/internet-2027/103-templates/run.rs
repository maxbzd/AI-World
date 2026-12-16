// Assigned trials, not evidence of autonomous adoption.
#[path = "worlds.rs"]
mod worlds;
use aiworld_core::{
    model::Traits,
    rng::fnv1a,
    sim::Sim,
    templates::{Decline, Mode, propose},
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{env, fs, path::PathBuf, time::Instant};

fn journal(s: &Sim) -> Result<u64> {
    Ok(fnv1a(&serde_json::to_vec(&s.store.load_events()?)?))
}
fn main() -> Result<()> {
    let dir = PathBuf::from(env::args().nth(1).expect("empty directory"));
    for seed in env::args().skip(2) {
        let base = dir.join(format!("{seed}.base.db"));
        let control = Sim::open_saved(&base, worlds::pack()?, worlds::mind())?;
        let original = journal(&control)?;
        let candidate = dir.join(format!("{seed}.preview.db"));
        let mut s = worlds::create(&candidate, seed.parse()?)?;
        let ids = worlds::sample(&s.world)?;
        let before = journal(&s)?;
        let digest = s.world.digest();
        for &id in &ids {
            ensure!(propose(&s.world, id, Mode::Off, &[]) == Err(Decline::Disabled));
        }
        let start = Instant::now();
        let plans: Vec<_> = ids
            .iter()
            .map(|&id| {
                propose(&s.world, id, Mode::WithCards, &[])
                    .map_err(|why| anyhow::anyhow!("resident {id} declined: {why:?}"))
            })
            .collect::<Result<_>>()?;
        let elapsed = start.elapsed().as_nanos();
        let mut rows = vec![];
        for (&id, plan) in ids.iter().zip(&plans) {
            let w = &mut s.world;
            ensure!(propose(w, id, Mode::WithCards, &[]).unwrap() == *plan);
            let backup = w.residents[&id].clone();
            // Controls in memory only. Same language for all three policies.
            let r = w.residents.get_mut(&id).unwrap();
            r.body.energy = 58.0;
            r.skill = 20.0;
            r.traits = Traits {
                openness: 0.5,
                extraversion: 0.5,
                conscientiousness: 0.5,
                agreeableness: 0.5,
                neuroticism: 0.5,
            };
            let b = propose(w, id, Mode::WithCards, &[]).unwrap();
            let r = w.residents.get_mut(&id).unwrap();
            r.profession = None;
            r.occupation = None;
            let a = propose(w, id, Mode::WithCards, &[]).unwrap();
            ensure!(a.language == plan.language && b.language == plan.language);
            rows.push(json!({"id":id,"profession":backup.profession,"A":a,"B":b,"C":plan}));
            w.residents.insert(id, backup);
        }
        ensure!(s.world.digest() == digest && journal(&s)? == before);
        let encoded = serde_json::to_vec(&plans)?;
        fs::write(
            dir.join(format!("{seed}.plans.json")),
            serde_json::to_vec(&rows)?,
        )?;
        drop(s);
        let mut s = Sim::open_saved(&candidate, worlds::pack()?, worlds::mind())?;
        for (&id, plan) in ids.iter().zip(&plans) {
            ensure!(propose(&s.world, id, Mode::WithCards, &[]).unwrap() == *plan);
        }
        let start = Instant::now();
        s.run_until(SimTime(s.world.now.0 + 7 * 1440))?;
        let step = start.elapsed().as_micros();
        ensure!(s.world.digest() == control.world.digest() && journal(&s)? == original);
        println!(
            "{}",
            json!({"seed":seed,"pages":plans.len(),"plan_bytes":encoded.len(),"preview_ns":elapsed,
            "step_us":step,"plan_hash":format!("{:016x}",fnv1a(&encoded)),"base_journal":format!("{original:016x}"),"exact_match":true})
        );
    }
    Ok(())
}
