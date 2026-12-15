//! Read-only lab over the World V5 base. Only disposable worlds can be created.
use aiworld_core::{events, mind, store, time, world};
// Compile the actual optional second-pass search. Its module in core is private.
mod cases;
mod choice;
mod demo;
mod execute;
#[path = "../../../../core/src/recall.rs"]
mod lookup;
mod measure;
mod memory;
mod natural;
mod stage;

use aiworld_core::{
    mind::{Mind, ReflectRequest},
    mock::MockMind,
    model::{Primitive, WakeReason},
};
use anyhow::Result;

fn baseline() -> Result<()> {
    let tmp = stage::Scratch::new()?;
    let mut s = stage::create(&tmp.db(), 50001)?;
    let start = s.world.now;
    stage::plan(&mut s, 7, true)?;
    stage::say(&mut s, 2, 1, "Встреча 1.0: отказываюсь")?;
    for n in [0, 1, 2] {
        stage::clock(&mut s, start.plus_days(n + 1))?;
        for i in 0..3 {
            stage::say(
                &mut s,
                2,
                1,
                &format!("Встреча {n}{i}: {n}{i}афиша {i}нота{n}"),
            )?;
        }
    }
    let t = start.plus_days(7);
    stage::clock(&mut s, t)?;
    let mut v = s.world.view(1, t);
    let agenda = &s.world.agendas[&1];
    v.recalled = agenda.recall(&v, &[], t);
    let hits = lookup::search(&s.store, &s.world, &v, t, &v.plans[0].goal)?;
    let refusal = |xs: &[String]| xs.iter().filter(|x| x.contains("отказываюсь")).count();
    println!(
        "seed 50001, day 7: refusal found: agenda@8={} agenda@5={} lookup@5={}; active={}",
        refusal(&v.recalled),
        refusal(&v.recalled[..5]),
        refusal(&hits),
        v.plans.len()
    );
    let r = MockMind.reflect(&ReflectRequest {
        view: v,
        reason: WakeReason::Deadline,
    })?;
    for (intent, actions) in r.intents.iter().zip(r.actions) {
        for a in s.act_now(1, intent, actions, t)? {
            if let Primitive::Review { id, next, days, .. } = a.primitive {
                println!(
                    "MockMind + judge: plan={id} ok={} new step={next:?} days={days}",
                    a.ok
                );
            }
        }
    }
    Ok(())
}

fn main() -> Result<()> {
    match std::env::args().nth(1).as_deref() {
        Some("baseline") => baseline(),
        Some("demo") => demo::run(),
        Some("natural") => natural::run(),
        Some("dev") => measure::series(50001, 4),
        Some("holdout") => measure::series(50101, 12),
        Some("transfer") => measure::series(50201, 12),
        _ => anyhow::bail!("usage: memory-lab baseline|demo|natural|dev|holdout|transfer"),
    }
}

#[cfg(test)]
mod tests;
