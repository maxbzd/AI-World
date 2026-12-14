//! Offline paired lab. No player data, API keys, or changes to Sim's policy.
use aiworld_core::{
    ambitions::{Ambitions, MOTIVES, Motive::Security, Slot},
    events::Event,
    life,
    mind::{Brain, CacheMode, ResidentView},
    mock::MockMind,
    model::{Activity, Delta, Primitive, ResolvedAction, Stat, Traits},
    pack::Pack,
    rng::Rng,
    sim::Sim,
    time::{MIN_PER_DAY, SimTime},
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::path::Path;

fn sim(seed: u64) -> Result<Sim> {
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    Sim::create(
        Path::new(":memory:"),
        Pack::load(&pack)?,
        seed,
        16,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}

fn menu() -> [Primitive; 5] {
    let time = |activity| Primitive::SpendTime {
        activity,
        minutes: 60,
    };
    [
        time(Activity::Study),
        time(Activity::Socialize),
        time(Activity::JobSearch),
        Primitive::CreateWork {
            work: "poem".into(),
            title: "После дождя".into(),
        },
        time(Activity::Relax),
    ]
}

fn pair(v: &ResidentView, now: SimTime, events: &[(SimTime, Event)]) -> Result<Value> {
    let mut a = Ambitions::new(v, now).map_err(anyhow::Error::msg)?;
    let mut path = vec![];
    for (i, (at, e)) in events.iter().enumerate() {
        let t = at.plus_days(1);
        let seq = i as u64 + 1;
        ensure!(a.observe(seq, *at, e, t));
        let saved = serde_json::to_vec(&a)?;
        let mut copy: Ambitions = serde_json::from_slice(&saved)?;
        ensure!(!copy.observe(seq, *at, e, t) && copy == a);
        a = copy;
        let mut snapshot = v.clone();
        snapshot.date = t.date_string();
        let o = a.outlook(&snapshot, t).map_err(anyhow::Error::msg)?;
        path.push(json!({
            "date":t.date_string(),
            "focus":o.focus.as_ref().map(|f|f.motive),
            "reason":o.reason,
            "weights":menu().map(|p|o.weight(Slot::Optional,&p,1.))
        }));
    }
    Ok(Value::Array(path))
}

/// Synthetic counterfactuals, not economic forecasts. Identical failed job
/// searches and subsequent paychecks; only one extra distress signal differs.
fn recovery_pair(v: &ResidentView, start: SimTime) -> Result<Value> {
    let branch = |relapse: bool| -> Result<Vec<Value>> {
        let mut a = Ambitions::new(v, start).map_err(anyhow::Error::msg)?;
        let mut view = v.clone();
        let mut path = vec![];
        let id = v.id;
        for d in [
            5, 65, 66, 73, 80, 110, 140, 170, 180, 185, 200, 210, 230, 240,
        ] {
            let event = match d {
                185 if !relapse => continue,
                5 | 65 | 185 => Event::Distress { id },
                66 | 73 | 80 => {
                    let mut search = ResolvedAction::new(Primitive::SpendTime {
                        activity: Activity::JobSearch,
                        minutes: 60,
                    });
                    search.ok = true;
                    search.minutes = 60;
                    search.effects.push((
                        id,
                        Delta::Stat {
                            stat: Stat::Energy,
                            d: -2.,
                        },
                    ));
                    Event::ActionResolved {
                        id,
                        intent: String::new(),
                        actions: vec![search],
                    }
                }
                180 | 210 | 240 => Event::StudyMonthly {
                    id,
                    tuition_minor: 5000,
                },
                _ => Event::Payday {
                    id,
                    amount_minor: 1_000_000,
                },
            };
            let at = start.plus_days(d);
            let now = at.plus_minutes(60);
            let used = a.observe(d as u64, at, &event, now);
            // The old version ignores paydays. Keep the same probe executable
            // against both revisions, without duplicating either policy.
            ensure!(used || matches!(event, Event::Payday { .. }));
            if matches!(d, 65 | 80 | 240) {
                view.date = now.date_string();
                let o = a.outlook(&view, now).map_err(anyhow::Error::msg)?;
                let weights = menu().map(|p| o.weight(Slot::Optional, &p, 1.));
                path.push(json!({"day":d, "goal":o.focus.map(|f|f.motive),
                    "p_search":weights[Security as usize]/weights.iter().sum::<f64>()}));
            }
        }
        Ok(path)
    };
    Ok(json!({"steady_income":branch(false)?, "renewed_pressure":branch(true)?, "p_base":0.2}))
}

fn controlled_pairs() -> Result<()> {
    let mut s = sim(41001)?;
    let t = s.world.start;
    let mut a = s.world.view(1, t);
    a.traits = Traits {
        openness: 0.95,
        conscientiousness: 0.85,
        extraversion: 0.1,
        agreeableness: 0.2,
        neuroticism: 0.6,
    };
    let mut b = a.clone();
    b.traits = Traits {
        openness: 0.1,
        conscientiousness: 0.4,
        extraversion: 0.99,
        agreeableness: 0.99,
        neuroticism: 0.3,
    };
    // The very same action result from the judge is replayed to both profiles.
    let action = menu()[0].clone();
    let result = s.act_now(1, "Час за книгой", vec![action], t)?;
    ensure!(result.len() == 1 && result[0].ok);
    let mut events = vec![s.store.load_events()?.pop().unwrap()];
    // Counterfactual financial stress: same spacing as the engine's cooldown.
    events.push((t.plus_days(5), Event::Distress { id: 1 }));
    events.push((t.plus_days(65), Event::Distress { id: 1 }));
    let pressure = pair(&a, t, &events)?;
    let social = pair(&b, t, &events)?;
    events[2].1 = Event::StudyMonthly {
        id: 1,
        tuition_minor: 5000,
    };
    let steady = pair(&a, t, &events)?;
    ensure!(pressure[0]["focus"] != social[0]["focus"]);
    ensure!(pressure[2]["focus"] != steady[2]["focus"]);
    println!(
        "{}",
        json!({"profiles_and_streams": {
            "learner_stress":pressure,"social_stress":social,"learner_study":steady,
            "order":MOTIVES,"base":[1,1,1,1,1],
            "job_search":recovery_pair(&a,t)?
        }})
    );
    Ok(())
}

fn holdout() -> Result<()> {
    let mut goals = [0u32; 6];
    let mut plain = [0u32; 5];
    let mut adjusted = [0u32; 5];
    let mut changed = 0;
    let mut plain_match = 0;
    let mut adjusted_match = 0;
    let mut example = None;
    // All five actions are available at the beginning in this pack for
    // eligible residents. This gate belongs to the lab, not to motivation.
    let choices = menu();
    for seed in 61001..=61032 {
        let s = sim(seed)?;
        let t = s.world.start;
        for id in s.world.alive_ids() {
            let v = s.world.view(id, t);
            if !life::available(&s.world.residents[&id], t) {
                continue;
            }
            let a = Ambitions::new(&v, t).map_err(anyhow::Error::msg)?;
            let o = a.outlook(&v, t).map_err(anyhow::Error::msg)?;
            let active = o.focus.as_ref().map(|f| f.motive as usize);
            goals[active.unwrap_or(5)] += 1;
            let weights = choices.each_ref().map(|p| o.weight(Slot::Optional, p, 1.));
            ensure!(weights.iter().all(|x| (0.8..=1.35).contains(x)));
            let pick = |w: &[f64]| Rng::keyed(seed, &[id.into(), 71]).weighted(w);
            let before = pick(&[1.; 5]);
            let after = pick(&weights);
            plain[before] += 1;
            adjusted[after] += 1;
            plain_match += u32::from(active == Some(before));
            adjusted_match += u32::from(active == Some(after));
            if before != after {
                changed += 1;
                if example.is_none() && active == Some(after) {
                    // Verify the selected pair through the judge, on two
                    // pristine copies. Never feed these outcomes into ranking.
                    for i in [before, after] {
                        let result =
                            sim(seed)?.act_now(id, "Лаборатория", vec![choices[i].clone()], t)?;
                        ensure!(result.len() == 1 && result[0].ok);
                    }
                    example = Some(
                        json!({"seed":seed,"id":id,"before":MOTIVES[before],"after":MOTIVES[after],"weights":weights}),
                    );
                }
            }
        }
    }
    let n = plain.iter().sum::<u32>();
    ensure!(adjusted.iter().all(|&v| v > 0) && changed > 0 && changed < n);
    println!(
        "{}",
        json!({
            "holdout":[61001,61032],"residents":n,"order":MOTIVES,
            "goals_then_none":goals,"base":plain,"weighted":adjusted,"changed":changed,
            "with_goal":n-goals[5],"matching_base":plain_match,"matching_weighted":adjusted_match,
            "example":example
        })
    );
    Ok(())
}

/// Re-read real journals. No feedback into the game and no hindsight from
/// the final world: only advance the date on the initial view (no custom
/// Agenda is selected in this lab). Observe results at bundle completion.
fn replay(seed: u64, years: i32) -> Result<()> {
    let mut s = sim(seed)?;
    let start = s.world.start;
    let end = SimTime::from_ymd(2019 + years, 1, 1);
    let residents: Vec<_> = s
        .world
        .alive_ids()
        .into_iter()
        .map(|id| s.world.view(id, start))
        .collect();
    s.run_until(end)?;
    let digest = s.world.digest();
    let rows = s.store.load_events()?;
    let journal = aiworld_core::rng::fnv1a(&serde_json::to_vec(&rows)?);
    let (mut applied, mut changed, mut max_bytes) = (0, 0, 0);
    let (mut transitions, mut returns, mut money_returns) = (0, 0, 0);
    let (mut probes, mut focused, mut search_ppm) = (0, 0, 0u64);
    let mut final_goals = [0; 6];
    let mut first = None;
    let mut bounce = None;
    let mut resumed = None;
    let choices = menu();
    for mut v in residents {
        let id = v.id;
        let mut a = Ambitions::new(&v, start).map_err(anyhow::Error::msg)?;
        let mut checkpoint = a.clone();
        let before = a
            .outlook(&v, start)
            .map_err(anyhow::Error::msg)?
            .focus
            .map(|f| f.motive);
        let mut current = before;
        let mut last_switch = None;
        let mut now = start;
        let mut alerts = Vec::new();
        let mut crisis = None;
        let mut accepted = 0;
        for (i, (at, event)) in rows.iter().enumerate() {
            if event.subject() != Some(id) {
                continue;
            }
            let minutes = match event {
                Event::ActionResolved { actions, .. } => actions.iter().map(|a| a.minutes).sum(),
                _ => 0,
            };
            let finish = at.plus_minutes(minutes);
            if finish > end {
                break;
            }
            now = now.max(finish);
            v.date = now.date_string();
            let day = now.0.div_euclid(MIN_PER_DAY);
            // Label the probe from the input stream, not the model. A crisis
            // needs two alerts 28–100 days apart, or a default. Probe only
            // at the next monthly cost records, before any new distress.
            if matches!(event, Event::Distress { .. })
                || matches!(event, Event::BankMonthly { missed, .. } if !missed.is_empty())
            {
                if alerts
                    .iter()
                    .rev()
                    .take_while(|&&d| day - d <= 100)
                    .any(|&d| day - d >= 28)
                {
                    crisis = Some(day);
                }
                alerts.push(day);
            }
            if matches!(event, Event::Defaulted { .. }) {
                crisis = Some(day);
            }
            if matches!(event, Event::LivingCosts { .. })
                && crisis.is_some_and(|d| (1..=90).contains(&(day - d)))
            {
                let o = a.outlook(&v, now).map_err(anyhow::Error::msg)?;
                // Hypothetical five-way probe, never scheduled. Use exact
                // probabilities, not a noisy estimate from a single draw.
                let w = choices.each_ref().map(|p| o.weight(Slot::Optional, p, 1.));
                search_ppm += (1e6 * w[Security as usize] / w.iter().sum::<f64>()).round() as u64;
                probes += 1;
                focused += i32::from(current == Some(Security));
            }
            let seq = i as u64 + 1;
            let used = a.observe(seq, *at, event, now);
            ensure!(used == checkpoint.observe(seq, *at, event, now));
            if !used {
                continue;
            }
            applied += 1;
            accepted += 1;
            if accepted % 13 == 0 {
                checkpoint = serde_json::from_slice(&serde_json::to_vec(&checkpoint)?)?;
            }
            ensure!(!checkpoint.observe(seq, *at, event, now) && a == checkpoint);
            max_bytes = max_bytes.max(serde_json::to_vec(&a)?.len());
            let o = a.outlook(&v, now).map_err(anyhow::Error::msg)?;
            let next = o.focus.map(|f| f.motive);
            if current != next {
                transitions += 1;
                if let Some((prior, d)) = last_switch
                    && prior == next
                    && day - d <= 60
                {
                    returns += 1;
                    money_returns += i32::from(next == Some(Security));
                    bounce.get_or_insert(
                        json!({"id":id,"from":d,"to":day,"during":current,"returned":next}),
                    );
                }
                if current == Some(Security) && crisis.is_some_and(|d| day - d > 100) {
                    resumed.get_or_insert(json!({"id":id,"day":day,"to":next,"reason":o.reason}));
                }
                last_switch = Some((current, day));
                current = next;
            }
        }
        ensure!(a == checkpoint);
        final_goals[current.map_or(5, |m| m as usize)] += 1;
        if before != current {
            changed += 1;
            first.get_or_insert(json!({"id":id,"from":before,"to":current,
               "reason":a.outlook(&v,now).map_err(anyhow::Error::msg)?.reason}));
        }
    }
    ensure!(s.world.digest() == digest && applied > 0);
    println!(
        "{}",
        json!({
            "replay":seed, "from":start.date_string(), "to":end.date_string(),
            "journal_fnv64":format!("{journal:016x}"), "initial":16, "applied":applied,
            "different_final_focus":changed, "final_goals_then_none": final_goals, "example":first,
            "transitions":transitions, "returns_60d":returns, "security_returns_60d":money_returns,
            "example_return":bounce, "example_after_pressure":resumed,
            "probes":probes, "security_focus":focused, "search_ppm_sum":search_ppm,
            "base_ppm":200000, "max_state_bytes":max_bytes, "checkpoint_and_duplicate_match":true,
        })
    );
    Ok(())
}

fn main() -> Result<()> {
    match std::env::args().nth(1).as_deref() {
        Some("--long") => {
            for seed in [41002, 41003].into_iter().chain(72001..=72008) {
                replay(seed, 5)?;
            }
        }
        // Fresh worlds after debugging a delayed monthly row on 72005.
        Some("--confirm") => {
            for seed in 73001..=73004 {
                replay(seed, 5)?;
            }
        }
        None => {
            controlled_pairs()?;
            holdout()?;
            replay(41002, 2)?;
        }
        _ => anyhow::bail!("usage: ambitions [--long | --confirm]"),
    }
    Ok(())
}
