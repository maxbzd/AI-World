//! Offline paired lab. No player data, API keys, or changes to Sim's policy.
use aiworld_core::{
    ambitions::{Ambitions, MOTIVES, Slot},
    events::Event,
    life,
    mind::{Brain, CacheMode, ResidentView},
    mock::MockMind,
    model::{Activity, Primitive, Traits},
    pack::Pack,
    rng::Rng,
    sim::Sim,
    time::SimTime,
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
            "order":MOTIVES,"base":[1,1,1,1,1]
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

/// Two years of actual journal rows. State is read only after the run:
/// no feedback into the world, and no retrospective personality regeneration.
fn replay() -> Result<()> {
    let mut s = sim(41002)?;
    let start = s.world.start;
    let end = SimTime::from_ymd(2021, 1, 1);
    let states = s
        .world
        .alive_ids()
        .into_iter()
        .map(|id| {
            let v = s.world.view(id, start);
            let a = Ambitions::new(&v, start).map_err(anyhow::Error::msg)?;
            let before = a
                .outlook(&v, start)
                .map_err(anyhow::Error::msg)?
                .focus
                .map(|f| f.motive);
            Ok((id, a, before))
        })
        .collect::<Result<Vec<_>>>()?;
    s.run_until(end)?;
    let digest = s.world.digest();
    let rows = s.store.load_events()?;
    let mut applied = 0;
    let mut changed = 0;
    let mut max_bytes = 0;
    let mut first = None;
    for (id, mut a, before) in states {
        let mut checkpoint = a.clone();
        let v = s.world.view(id, end);
        for (i, (at, event)) in rows.iter().enumerate() {
            if i == rows.len() / 2 {
                checkpoint = serde_json::from_slice(&serde_json::to_vec(&checkpoint)?)?;
            }
            if event.subject() != Some(id) {
                continue;
            }
            let seq = i as u64 + 1;
            let used = a.observe(seq, *at, event, end);
            ensure!(used == checkpoint.observe(seq, *at, event, end));
            if used {
                applied += 1;
                ensure!(!checkpoint.observe(seq, *at, event, end));
            }
        }
        ensure!(a == checkpoint);
        max_bytes = max_bytes.max(serde_json::to_vec(&a)?.len());
        let o = a.outlook(&v, end).map_err(anyhow::Error::msg)?;
        let after = o.focus.map(|f| f.motive);
        if before != after {
            changed += 1;
            first.get_or_insert(json!({"id":id,"from":before,"to":after,"reason":o.reason}));
        }
    }
    ensure!(s.world.digest() == digest && applied > 0);
    println!(
        "{}",
        json!({
            "replay":41002,"from":start.date_string(),"to":end.date_string(),"initial":16,
            "applied":applied,"different_final_focus":changed,"example":first,
            "max_state_bytes":max_bytes,"checkpoint_and_duplicate_match":true,
        })
    );
    Ok(())
}

fn main() -> Result<()> {
    controlled_pairs()?;
    holdout()?;
    replay()
}
