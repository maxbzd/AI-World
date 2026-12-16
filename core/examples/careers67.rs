//! Synthetic, isolated career owner path. No production DB or model connection.
use aiworld_core::{
    casting::CastBrief,
    events::Event,
    life::Change,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Occupation, WakeReason, WorkSchedule},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    studio::Founder,
    time::SimTime,
    vocation::{
        careers::{self, Step},
        *,
    },
    world::World,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn setup(path: &Path, seed: u64, arm: &str) -> Result<Sim> {
    let demo = seed == 67999;
    ensure!(!path.try_exists()?, "Нужен новый путь");
    let mut pack = pack()?;
    if demo {
        pack.start_cities.clear();
    }
    let mut s = Sim::create_studio(path, pack, seed, 24, brain())?;
    s.store.meta_set("studio", "pending")?;
    s.cast_batch(CastBrief::Realistic, None, true, |_, _, _| {})?;
    let mut roster: Vec<_> = s
        .world
        .residents
        .values()
        .map(|r| Founder::from_resident(r, s.world.start))
        .collect();
    if demo {
        for (i, f) in roster.iter_mut().enumerate() {
            f.age = 28 + i as u32;
            f.wage = 12_000.;
            f.cash = 41_000.;
            f.body.energy = 85.;
            f.profession = Some("cashier".into());
            f.occupation = None;
            f.portrait.daily_life.habits = vec!["после дела разбирает ошибки".into()];
            let hobby = match i {
                0 => {
                    f.portrait.daily_life.habits.push(careers::UNPAID.into());
                    "личный канал о городе"
                }
                1 => "позирование для фото",
                2 => "игра на гитаре",
                3 => "личный канал о городе",
                4 => {
                    f.occupation = Some(Occupation {
                        field: "acting".into(),
                        schedule: WorkSchedule::PartTime,
                    });
                    f.profession = Some("Актёр".into());
                    "шахматы"
                }
                _ => "старые винилы",
            };
            f.portrait.daily_life.hobbies = vec![hobby.into(), "кино и разбор фильмов".into()];
            f.validate(&s)?;
        }
    }
    let rev = format!("{:016x}", s.world.digest());
    s.start_cast(roster, &rev)?;
    s.store.meta_set("vocation.careers", arm)?;
    Ok(s)
}

fn signature(s: &Sim) -> Result<(u64, u64)> {
    Ok((
        s.world.digest(),
        fnv1a(&serde_json::to_vec(&s.store.load_events()?)?),
    ))
}

fn run(path: &Path, seed: u64, arm: &str, reload: bool, trace: bool) -> Result<Value> {
    let mut s = setup(path, seed, arm)?;
    let initial = s.world.clone();
    let t = initial.start;
    let end = t.plus_days(180);
    if reload {
        s.run_until(t.plus_days(90))?;
        let half = signature(&s)?;
        drop(s);
        s = Sim::open_saved(path, pack()?, brain())?;
        ensure!(signature(&s)? == half, "день 90: {seed}/{arm}");
    }
    s.run_until(end)?;
    let sig = signature(&s)?;
    if reload {
        drop(s);
        s = Sim::open_saved(path, pack()?, brain())?;
        ensure!(signature(&s)? == sig, "день 180: {seed}/{arm}");
        let mut direct = setup(Path::new(":memory:"), seed, arm)?;
        direct.run_until(end)?;
        ensure!(
            signature(&direct)? == sig,
            "расхождение с непрерывным прогоном: {seed}/{arm}"
        );
    }
    let cohort: BTreeSet<_> = initial
        .residents
        .values()
        .filter(|r| careers::in_cohort(&initial, r, t))
        .map(|r| r.id)
        .collect();
    let mut w = World::default();
    let (mut active, mut portfolio, mut switches) =
        (BTreeSet::new(), BTreeSet::new(), BTreeSet::new());
    let (mut held, mut paid, mut returned) = (0i64, 0i64, 0i64);
    let mut earnings = BTreeMap::<u32, i64>::new();
    let mut orders = BTreeMap::new();
    let mut stages = BTreeMap::new();
    let mut events = Vec::new();
    let mut first_hobby_posts = 0;
    let mut examples = BTreeMap::new();
    let mut creative_steps = 0;
    let mut creative_over = 0;
    let mut weekly = BTreeMap::<u32, (SimTime, i64, i64)>::new();
    let (mut turns, mut over, mut career_steps, mut career_over) = (0, 0, 0, 0);
    let logs = s.store.load_events()?;
    for (seq, (at, e)) in logs.iter().enumerate() {
        let at = *at;
        let mut step = None;
        match e {
            Event::Reflected { id, reason, .. } => {
                weekly.remove(id);
                if *reason == WakeReason::Weekly {
                    turns += 1;
                    weekly.insert(*id, (at, 0, careers::budget(&w.residents[id], at)));
                }
            }
            Event::ActionResolved { id, actions, .. } => {
                for a in actions {
                    if let Some((_, spent, limit)) = weekly.get_mut(id) {
                        if *spent <= *limit && *spent + a.minutes > *limit {
                            over += 1;
                        }
                        *spent += a.minutes;
                    }
                    if !a.ok {
                        continue;
                    }
                    for (who, d) in &a.effects {
                        match d {
                            Delta::Life { record } => {
                                if let Change::Session { entry, .. } = record.as_ref()
                                    && careers::creative(&entry.subject)
                                    && matches!(
                                        entry.activity.as_str(),
                                        PREPARE
                                            | RESULT
                                            | REFUSAL
                                            | HOBBY_PREPARE
                                            | HOBBY_RESULT
                                            | HOBBY_REFUSAL
                                    )
                                {
                                    if *who == 1
                                        && entry.activity == HOBBY_RESULT
                                        && entry.subject == "writing"
                                    {
                                        first_hobby_posts += 1;
                                    }
                                    active.insert(*who);
                                    let (start, spent, limit) = weekly[id];
                                    creative_steps += 1;
                                    if spent > limit
                                        || at.0 - start.0 + a.minutes
                                            > careers::budget(&w.residents[id], start)
                                    {
                                        creative_over += 1;
                                    }
                                    if matches!(entry.activity.as_str(), RESULT | HOBBY_RESULT) {
                                        portfolio.insert(*who);
                                        examples.insert((*who, at, entry.subject.clone()),
                                            json!({"event":seq+1,"at":at.to_string(),"evidence":entry.note}));
                                    }
                                }
                            }
                            Delta::Career { record } => {
                                let (start, spent, limit) = weekly[id];
                                career_steps += 1;
                                if spent > limit
                                    || at.0 - start.0 + a.minutes
                                        > careers::budget(&w.residents[id], start)
                                {
                                    career_over += 1;
                                }
                                step = Some((*id, record.as_ref(), a.note.as_str()));
                            }
                            Delta::ResumeTrade { .. } if a.note.starts_with(careers::SWITCH) => {
                                let (start, spent, limit) = weekly[id];
                                career_steps += 1;
                                if spent > limit
                                    || at.0 - start.0 + a.minutes
                                        > careers::budget(&w.residents[id], start)
                                {
                                    career_over += 1;
                                }
                                switches.insert(*who);
                            }
                            _ => {}
                        }
                    }
                }
            }
            Event::Effects { id, effects, cause } => {
                for (_, d) in effects {
                    if let Delta::Career { record } = d {
                        step = Some((*id, record.as_ref(), cause.as_str()));
                    }
                }
            }
            _ => {}
        }
        if let Some((actor, record, note)) = step {
            let id = record.order;
            let terms = match &record.step {
                Step::Offer { terms } => terms.clone(),
                _ => w.careers.active[&id].terms.clone(),
            };
            let (b, p, fee) = (terms.client, terms.worker, terms.fee);
            let (client, worker) = (w.residents[&b].cash_minor, w.residents[&p].cash_minor);
            let (name, dc, dw) = match &record.step {
                Step::Offer { .. } => {
                    ensure!(
                        orders.insert(id, "offered").is_none()
                            && actor == b
                            && b != p
                            && fee > 0
                            && fee <= client
                    );
                    ensure!(
                        terms.sample < at
                            && w.paths[&p]
                                .history
                                .iter()
                                .any(|entry| entry.at == terms.sample
                                    && entry.subject == terms.field
                                    && matches!(entry.activity.as_str(), RESULT | HOBBY_RESULT))
                    );
                    held += fee;
                    ("offer", -fee, 0)
                }
                Step::Agree => {
                    ensure!(actor == p && orders.insert(id, "working") == Some("offered"));
                    ("agree", 0, 0)
                }
                Step::Deliver { .. } => {
                    ensure!(actor == p && orders.insert(id, "delivered") == Some("working"));
                    ("deliver", 0, 0)
                }
                Step::Accept => {
                    ensure!(actor == b && orders.remove(&id) == Some("delivered"));
                    *earnings.entry(p).or_default() += fee;
                    paid += fee;
                    ("pay", 0, fee)
                }
                Step::Cancel { .. } => {
                    ensure!(orders.remove(&id).is_some());
                    returned += fee;
                    ("refund", fee, 0)
                }
            };
            w.apply(at, e);
            ensure!(
                w.residents[&b].cash_minor == client + dc
                    && w.residents[&p].cash_minor == worker + dw,
                "Деньги: {seed}/{id}/{seq}"
            );
            *stages.entry(name).or_insert(0) += 1;
            if trace {
                events.push(json!({"event":seq+1,"at":at.to_string(),"actor":actor,
                "order":id,"action":name,"client":b,"worker":p,"field":terms.field,
                "portfolio":if name=="offer" {examples[&(p,terms.sample,terms.field.clone())].clone()}else{Value::Null},
                "before":[client,worker],"delta":[dc,dw],"note":note}));
            }
        } else {
            w.apply(at, e);
        }
    }
    let reserved: i64 = w.careers.active.values().map(|o| o.terms.fee).sum();
    ensure!(
        w.digest() == sig.0
            && held == paid + returned + reserved
            && orders.len() == w.careers.active.len()
    );
    ensure!(
        career_over == 0,
        "Превышен бюджет: {seed}/{arm} x {career_over}"
    );
    let keep: BTreeSet<_> = earnings
        .keys()
        .copied()
        .filter(|id| {
            let a = &initial.residents[id];
            let b = &w.residents[id];
            a.wage_minor > 0
                && b.wage_minor > 0
                && a.profession == b.profession
                && a.employer == b.employer
                && a.occupation == b.occupation
                && !switches.contains(id)
        })
        .collect();
    let sponsors: i64 = cohort
        .iter()
        .map(|id| w.residents[id].life.earned_creator)
        .sum();
    let first = &w.residents[&1];
    Ok(
        json!({"seed":seed,"mode":arm,"initial": format!("{:016x}",initial.digest()),
            "cohort":cohort,"active":active,"portfolio":portfolio,"switched":switches,
            "paid_minor":earnings,"kept":keep,"sponsor_minor":sponsors,"stages":stages,
            "escrow":[held,paid,returned,reserved],"weekly":[turns,over],"steps":[career_steps,career_over],"creative_steps":[creative_steps,creative_over],
            "log":format!("{:016x}",sig.1),"state":format!("{:016x}",sig.0),"events":logs.len(),
            "trace":events,"first":if trace{json!({"hobby_posts":first_hobby_posts,"posts":first.life.posts,"sponsor":first.life.earned_creator})}else{Value::Null}
        }),
    )
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let cmd = args.first().map_or("owner", String::as_str);
    let mode = args.get(1).map_or("one", String::as_str);
    ensure!(matches!(mode, "one" | "two"));
    let (range, modes) = match cmd {
        "dev" => (67001..=67004, vec!["off", "one", "two"]),
        "check" => (67101..=67120, vec!["off", mode]),
        "owner" => (67201..=67201, vec!["off", mode]),
        "demo" => (67999..=67999, vec![mode]),
        _ => anyhow::bail!("dev|check|owner|demo [one|two]"),
    };
    let dir = std::env::temp_dir().join(format!("career67-{}", std::process::id()));
    fs::create_dir(&dir)?;
    for seed in range {
        let mut start = None;
        for &arm in &modes {
            let reload = cmd == "owner";
            let file = dir.join(format!("{seed}-{arm}.db"));
            let path = if reload {
                &file as &Path
            } else {
                Path::new(":memory:")
            };
            let result = run(path, seed, arm, reload, arm != "off")?;
            if reload {
                fs::remove_file(&file)?;
            }
            ensure!(start.get_or_insert(result["initial"].clone()) == &result["initial"]);
            println!("{result}");
        }
    }
    fs::remove_dir(dir)?;
    Ok(())
}
