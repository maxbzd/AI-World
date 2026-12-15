//! Paired observations; timings are descriptive, never a pass/fail gate.
use crate::{
    cases::{self, Truth},
    choice::{self, Context, Decision, Mode, Query},
    execute::{self, Proposal},
    memory, stage,
};
use aiworld_core::{events::Event, model::Delta, sim::Sim};
use anyhow::{Context as _, Result, ensure};
use serde_json::{Value, json};
use std::{hint::black_box, time::Instant};

#[derive(PartialEq, Eq, Debug)]
struct Point {
    mode: Mode,
    context: Context,
    proposal: Proposal,
    hit: bool,
}

// Removing an unseen row must not change even a source ordinal.
fn snapshot(s: &Sim, truth: &Truth, timed: bool) -> Result<(Vec<Point>, Vec<Value>)> {
    let at = s.world.now;
    let v = s.world.view(1, at);
    let q = Query::from_view(&v, at, 1);
    let start = Instant::now();
    let mut log = s.store.load_events()?;
    let loaded = start.elapsed();
    let start = Instant::now();
    let private = memory::read(&log, 1, at);
    let projected = start.elapsed();
    let projection = memory::with_labels(&log, 1, at);
    ensure!(
        private.cards == projection.cards,
        "label bridge changed index"
    );
    ensure!(projection.cards.iter().all(|c| c.at <= at));
    let count = log.len();
    log.retain(|(t,e)|*t<=at && !matches!(e,Event::ActionResolved{id,actions,..}
        if *id!=1 && !actions.iter().any(|a|a.effects.iter().any(|(_,d)|matches!(d,Delta::Message{to:1,..})))));
    ensure!(log.len() < count, "missing hidden control");
    ensure!(
        memory::read(&log, 1, at).cards == projection.cards,
        "invisible input affected projection"
    );
    let expected = projection
        .cards
        .iter()
        .filter(|&&c| truth.matches(c))
        .count();
    ensure!(
        expected == 1,
        "gold event missing/ambiguous ({expected}): {:?} at {} by {} key {:?} in {:?}",
        truth.kind,
        truth.at,
        truth.from,
        truth.key,
        projection.cards
    );
    let mut modes = choice::MODES;
    let n = (s.world.seed % 4) as usize;
    modes.rotate_left(n);
    let mut points = Vec::new();
    let mut stats = Vec::new();
    for mode in modes {
        let run = || -> Result<_> {
            let context = choice::retrieve(mode, s, &v, q, &truth.goal, &projection)?;
            let action = choice::decide(q, context);
            Ok((context, action))
        };
        let (context, action) = run()?;
        let hit = context.0.iter().flatten().any(|&c| truth.matches(c));
        if timed {
            let start = Instant::now();
            for _ in 0..5 {
                ensure!(black_box(run()?) == (context, action), "repeat mismatch")
            }
            let ns = start.elapsed().as_nanos() / 5;
            let expected = truth.decision;
            use Decision::*;
            let stale = matches!(action, Go | Practice | Move) && action != expected;
            let false_yes = action == Go && expected != Go;
            let duplicate =
                matches!(expected, Settle(_) | Stop) && matches!(action, Go | Practice | Move);
            let eligible = matches!(expected, Go | Practice | Move);
            let record = json!({
                "mode":format!("{mode:?}"),"action":action,"hit":hit,
                "right":action==expected,"eligible":eligible,"stale":stale,
                "false_yes":false_yes,"repeat_proposal":duplicate,
                "ctx_bytes":size_of::<Context>(),"index_bytes":size_of_val(&projection.cards[..]),
                "index_cards":projection.cards.len(),"ns":ns,"load_ns":loaded.as_nanos(),
                "project_ns":projected.as_nanos(),"ctx_json":serde_json::to_vec(&context)?.len(),
                "returned":context.0.iter().flatten().count(),
                "first":context.0[0].is_some_and(|c|truth.matches(c))
            });
            stats.push(record);
        }
        points.push(Point {
            mode,
            context,
            proposal: Proposal {
                q,
                decision: action,
            },
            hit,
        });
    }
    Ok((points, stats))
}

fn apply_twice(
    mut copy: Sim,
    path: &std::path::Path,
    p: Proposal,
    record: &mut Value,
) -> Result<Sim> {
    let result = execute::apply(&mut copy, p)?;
    record["attempt"] = json!(result.is_some());
    record["accepted"] = json!(result.as_ref().is_some_and(|a| a.ok));
    record["minutes"] = json!(result.as_ref().map_or(0, |a| a.minutes));
    let digest = copy.world.digest();
    let mut copy = stage::reload(copy, path)?;
    ensure!(
        copy.world.digest() == digest,
        "result changed after restart"
    );
    if matches!(p.decision, Decision::Go | Decision::Practice) && result.is_some() {
        let after = execute::suggest(&copy, 1, 1)?.0;
        let Decision::Settle(outcome) = after.decision else {
            anyhow::bail!("missing receipt")
        };
        record["receipt"] = json!(outcome);
    }
    let before = copy.store.event_counts()?;
    let duplicate = execute::apply(&mut copy, p)?;
    ensure!(
        duplicate.is_none() && before == copy.store.event_counts()?,
        "duplicate after restart"
    );
    ensure!(
        record["stale"] != true || result.is_none(),
        "execution guard missed stale proposal"
    );
    Ok(copy)
}

pub fn series(start: u64, n: u64) -> Result<()> {
    let mut pack = stage::pack()?;
    let mut fork_pack = stage::pack()?;
    for seed in start..start + n {
        for days in [1, 7, 30] {
            for case in cases::ALL {
                let tmp = stage::Scratch::new()?;
                let mut s = stage::build(&tmp.db(), seed, pack)?;
                let truth = cases::arrange(&mut s, case, days)
                    .with_context(|| format!("{case:?}, seed {seed}, {days} d"))?;
                let (before, mut stats) = snapshot(&s, &truth, true)?;
                let digest = s.world.digest();
                let s = stage::reload(s, &tmp.db())?;
                ensure!(digest == s.world.digest(), "world changed on restart");
                ensure!(
                    before == snapshot(&s, &truth, false)?.0,
                    "retrieval changed on restart"
                );
                for (point, record) in before.iter().zip(&mut stats) {
                    let fork = stage::Scratch::new()?;
                    s.fork(&fork.db(), None)?;
                    let copy = Sim::open_saved(&fork.db(), fork_pack, stage::brain())?;
                    ensure!(copy.world.digest() == digest, "different input");
                    fork_pack = apply_twice(copy, &fork.db(), point.proposal, record)?.pack;
                }
                println!(
                    "{}",
                    json!({"seed":seed,"days":days,"case":format!("{case:?}"),"gold":truth.decision,"rows":stats})
                );
                pack = s.pack;
            }
        }
    }
    Ok(())
}
