//! №18. Frozen-prefix counterfactuals and genuinely diverging worlds.
//! Temporary invented residents only. Run the three arms as separate processes.
use aiworld_core::{
    events::Event,
    initiatives::{Action, Record, Stage, workshop},
    mind::{
        Brain, BusinessRequest, CacheMode, DecomposeRequest, Mind, ReflectRequest, ReflectResponse,
        SocialRequest,
    },
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
    time::{MIN_PER_WEEK, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
use clap::{Parser, ValueEnum};
use serde::Serialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, path::Path};

#[path = "../../lab/invention/demo.rs"]
mod demo;
#[allow(dead_code)]
#[path = "idea_diversity.rs"]
mod reference;

#[derive(Clone, Copy, PartialEq, ValueEnum, Serialize)]
enum Arm {
    A,
    B2,
    C,
}

#[derive(Parser)]
struct Args {
    #[arg(long, value_enum, default_value = "a")]
    arm: Arm,
    #[arg(long, default_value_t = 183001)]
    seed: u64,
    #[arg(long, default_value_t=3, value_parser=clap::value_parser!(u32).range(1..=100))]
    worlds: u32,
    #[arg(long)]
    demo: bool,
    /// Read one free model response from stdin and try this work note on day 2.
    #[arg(long, conflicts_with = "demo", value_name = "NOTE")]
    try_reply: Option<String>,
}

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}

// Preserve the original simulator hook for local minds, including Work plans,
// refusals, science and spontaneous adoptions. B2 sees only a ResidentView
// (date without the minute, no private skill history) on the live path.
struct Balanced(u64);
impl Mind for Balanced {
    fn name(&self) -> &str {
        MockMind.name()
    }
    fn cacheable(&self) -> bool {
        false
    }
    fn reflect(&self, req: &ReflectRequest) -> Result<ReflectResponse> {
        let mut r = MockMind.reflect(req)?;
        if let [group] = r.actions.as_mut_slice()
            && let [
                Primitive::Initiative {
                    action: a @ Action::Propose { .. },
                },
            ] = group.as_mut_slice()
        {
            let at = SimTime::parse(&req.view.date).ok_or_else(|| anyhow::anyhow!("date"))?;
            match reference::b2(None, &req.view, at, self.0, a) {
                Ok(next) => *a = next,
                Err(_) => {
                    r.actions.clear();
                    r.intents.clear();
                    r.thought = "Пока отложу замысел.".into();
                }
            }
        }
        Ok(r)
    }
    fn decompose(&self, req: &DecomposeRequest) -> Result<Vec<Primitive>> {
        MockMind.decompose(req)
    }
    fn social(&self, req: &SocialRequest) -> Result<f64> {
        MockMind.social(req)
    }
    fn assess_business(&self, req: &BusinessRequest) -> Result<f64> {
        MockMind.assess_business(req)
    }
}

fn shadow(w: &World, id: u32, at: SimTime, a: &Action, ok: bool) -> Result<Value> {
    let mut v = w.view(id, at);
    // Match #16's two private memories and its usual (minute-level) re-judgement.
    v.initiatives.extend(
        w.initiatives
            .personal(id)
            .map(|i| &i.card)
            .filter(|c| {
                matches!(c.stage, Stage::Published | Stage::Stopped)
                    && c.updated <= at
                    && (c.owner == id || c.partner == Some(id))
            })
            .take(2)
            .cloned(),
    );
    let check = |r: Result<Action, &'static str>| -> Result<Value> {
        let b = match r {
            Err(reason) => return Ok(json!({"pass":reason})),
            Ok(b) => b,
        };
        let Action::Propose {
            need,
            track,
            parent,
            invite,
            ..
        } = a
        else {
            unreachable!()
        };
        ensure!(
            matches!(&b, Action::Propose {need:n,track:t,parent:p,invite:i,..}
            if n==need && t==track && i==invite && (parent.is_none() || parent==p))
        );
        let error = reference::judge(w, id, at, &b)?;
        Ok(json!({"action": b, "error":error}))
    };
    let baseline = check(Ok(a.clone()))?;
    ensure!(baseline["error"].is_null() == ok);
    Ok(
        json!({"A":baseline, "B2":check(reference::b2(Some(w), &v, at, w.seed, a))?,
        "C":check(workshop::candidate(&v,a))?, "city":v.city,"year":at.ymd().0}),
    )
}

#[derive(Serialize)]
struct Observation {
    action: Action,
    born: SimTime,
    owner: u32,
    fit: bool,
    steps: u32,
    failures: u32,
    retries: u32,
    cost_minor: i64,
    work_minutes: i64,
    consent: Option<bool>,
    stopped: bool,
    published: bool,
    used: bool,
    #[serde(skip)]
    failed: bool,
}

fn run(arm: Arm, seed: u64, people: u32) -> Result<Value> {
    const WINDOW: i64 = 26 * MIN_PER_WEEK;
    ensure!(
        workshop::enabled() == (arm == Arm::C),
        "AIWORLD_INVENTIONS=open required for C only"
    );
    let mind: Box<dyn Mind> = if arm == Arm::B2 {
        Box::new(Balanced(seed))
    } else {
        Box::new(MockMind)
    };
    let mut sim = Sim::create(
        Path::new(":memory:"),
        pack()?,
        seed,
        people,
        Brain::new(mind, CacheMode::Record),
    )?;
    let initial = sim.world.digest();
    let close = sim.world.start.plus_minutes(52 * MIN_PER_WEEK);
    let end = close.plus_minutes(WINDOW);
    sim.run_until(end)?;
    let mut replay = World::default();
    let mut cohort = BTreeMap::new();
    let mut shadow_rows = vec![];
    let mut errors = vec![];
    for (at, event) in sim.store.load_events()? {
        if let Event::ActionResolved { id, actions, .. } = &event {
            for a in actions {
                let Primitive::Initiative { action } = &a.primitive else {
                    continue;
                };
                if let Action::Propose { field, .. } = action
                    && at < close
                {
                    if arm == Arm::A {
                        shadow_rows.push(shadow(&replay, *id, at, action, a.ok)?);
                    }
                    if !a.ok {
                        errors.push(a.note.clone());
                        continue;
                    }
                    let v = replay.view(*id, at);
                    let selected = a
                        .effects
                        .iter()
                        .find_map(|(_, d)| match d {
                            Delta::Initiative { record } => match record.as_ref() {
                                Record::Save { card, step: None } => Some(card),
                                _ => None,
                            },
                            _ => None,
                        })
                        .ok_or_else(|| anyhow::anyhow!("missing draft"))?;
                    ensure!(
                        selected.created == at
                            && selected.owner == *id
                            && selected.stage == Stage::Draft
                            && selected.partner.is_none()
                    );
                    let role = v
                        .occupation
                        .as_ref()
                        .map(|j| j.field.as_str())
                        .or_else(|| v.job.as_deref().map(aiworld_core::life::profession_field));
                    let fit = role == Some(field.as_str())
                        || v.initiatives.iter().any(|c| {
                            c.updated <= at
                                && c.stage == Stage::Published
                                && c.field == *field
                                && (c.owner == *id
                                    || c.partner == Some(*id)
                                    || v.sources.contains(&c.id))
                        });
                    ensure!(
                        cohort
                            .insert(
                                selected.id,
                                Observation {
                                    action: action.clone(),
                                    born: at,
                                    owner: *id,
                                    fit,
                                    steps: 0,
                                    failures: 0,
                                    retries: 0,
                                    cost_minor: 0,
                                    work_minutes: 0,
                                    consent: None,
                                    stopped: false,
                                    published: false,
                                    used: false,
                                    failed: false
                                }
                            )
                            .is_none()
                    );
                    continue;
                }
                if !a.ok {
                    continue;
                }
                for (_, delta) in &a.effects {
                    let Delta::Initiative { record } = delta else {
                        continue;
                    };
                    let key = match record.as_ref() {
                        Record::Use { id } => *id,
                        Record::Save { card, .. } => card.id,
                    };
                    let Some(o) = cohort.get_mut(&key) else {
                        continue;
                    };
                    if at > o.born.plus_minutes(WINDOW) {
                        continue;
                    }
                    match record.as_ref() {
                        Record::Use { .. } => {
                            let c = &replay.initiatives.items[&key].card;
                            ensure!(o.published && *id != o.owner && Some(*id) != c.partner);
                            o.used = true;
                        }
                        Record::Save { card, step } => {
                            ensure!(o.owner == card.owner);
                            if let Action::Reply { accept, .. } = action {
                                ensure!(
                                    o.consent.is_none() && *accept == (card.partner == Some(*id))
                                );
                                o.consent = Some(*accept);
                            }
                            if let Some(step) = step {
                                o.steps += 1;
                                o.retries += u32::from(o.failed);
                                o.failed = !step.passed;
                                o.failures += u32::from(o.failed);
                                o.cost_minor += step.cost_minor;
                                o.work_minutes += a.minutes;
                                ensure!(step.cost_minor == -a.cash_delta_for(*id));
                            }
                            o.published |= card.stage == Stage::Published;
                            o.stopped |= card.stage == Stage::Stopped;
                        }
                    }
                }
            }
        }
        replay.apply(at, &event);
    }
    ensure!(replay.digest() == sim.world.digest());
    ensure!(
        cohort.len()
            == sim
                .world
                .initiatives
                .items
                .values()
                .filter(|i| i.card.created < close)
                .count()
    );
    ensure!(cohort.values().all(|o| o.born.plus_minutes(WINDOW) <= end));
    Ok(
        json!({"seed":seed,"people":people,"arm":arm,"initial":initial,"end":end,"digest":replay.digest(),
        "cohort":cohort.into_values().collect::<Vec<_>>(),"rejections":errors,"shadow":shadow_rows}),
    )
}

fn main() -> Result<()> {
    let args = Args::parse();
    if let Some(note) = args.try_reply {
        use std::io::Read;
        let mut input = String::new();
        std::io::stdin().take(65537).read_to_string(&mut input)?;
        println!("{}", demo::try_reply(&input, note)?);
        return Ok(());
    }
    if args.demo {
        println!("{}", demo::play()?);
        return Ok(());
    }
    for n in 0..args.worlds {
        let seed = args
            .seed
            .checked_add(n.into())
            .ok_or_else(|| anyhow::anyhow!("seed overflow"))?;
        println!("{}", run(args.arm, seed, [12, 24, 48][n as usize % 3])?);
    }
    Ok(())
}
