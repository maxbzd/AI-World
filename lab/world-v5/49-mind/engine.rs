// Standalone example for synthetic worlds. One temporary DB at a time.
use aiworld_core::{
    events::Event,
    lab49::{emit, input},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Occupation, WorkSchedule},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{path::Path, time::Instant};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

#[derive(Deserialize)]
struct Card {
    brief: String,
    job: Option<String>,
    wage: f64,
    cash: f64,
    energy: f32,
    skill: f32,
    fitness: f32,
    mood: f32,
    contact: bool,
}
#[derive(Deserialize)]
struct Trial {
    seed: u64,
    card: Option<Card>,
    days: i64,
}

fn state(s: &Sim) -> Value {
    let r = &s.world.residents[&1];
    json!({"cash":r.cash_minor,"energy":r.body.energy,"skill":r.skill,"job":r.profession,
           "fitness":r.body.fitness,"mood":r.body.mood})
}

fn card(sim: &mut Sim, c: Card) -> Result<Value> {
    sim.store.meta_set("studio", "pending")?;
    let mut first = sim.blank_founder();
    first.name = "Олена Лабораторна".into();
    first.age = 33;
    first.profession = c.job;
    first.occupation = first
        .profession
        .as_ref()
        .filter(|p| sim.pack.profession(p).is_none())
        .map(|_| Occupation {
            field: "design".into(),
            schedule: if c.wage == 0.0 {
                WorkSchedule::Freelance
            } else {
                WorkSchedule::Shifts
            },
        });
    first.cash = c.cash;
    first.wage = c.wage;
    first.skill = c.skill;
    first.body.energy = c.energy;
    first.body.fitness = c.fitness;
    first.body.mood = c.mood;
    first.portrait.essence = c.brief;
    let mut people = vec![first];
    if c.contact {
        let mut peer = sim.blank_founder();
        peer.id = 2;
        peer.age = 30;
        peer.name = "Денис Пример".into();
        people.push(peer);
    }
    sim.start_cast(people, &format!("{:016x}", sim.world.digest()))?;
    let before = state(sim);
    let (response, source) = sim.lab49_card()?;
    let wish = response.intents.first();
    let actions = if let Some(w) = wish {
        sim.act_now(
            1,
            w,
            response.actions.first().cloned().unwrap_or_default(),
            sim.world.now,
        )?
    } else {
        vec![]
    };
    let entries = sim.store.load_events()?;
    ensure!(
        entries
            .iter()
            .filter(|(_, e)| matches!(e, Event::ActionResolved { .. }))
            .count()
            == usize::from(wish.is_some())
    );
    Ok(json!({"before":before,"after":state(sim),"source":source,"intent":wish,"actions":actions}))
}

fn run(t: Trial, path: &Path) -> Result<Value> {
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let start = Instant::now();
    let mut sim = if t.card.is_some() {
        Sim::create_studio(path, pack, t.seed, 1, brain())?
    } else {
        Sim::create(path, pack, t.seed, 8, brain())?
    };
    let mut out = if let Some(c) = t.card {
        card(&mut sim, c)?
    } else {
        let stats = sim.run_until(sim.world.now.plus_days(t.days))?;
        let seconds = start.elapsed().as_secs_f64();
        let people: Vec<_> = sim
            .world
            .residents
            .values()
            .map(|r| {
                json!({
            "cash":r.cash_minor,"energy":r.body.energy,"mood":r.body.mood,"alive":r.alive})
            })
            .collect();
        json!({"seconds":seconds,"ok":stats.actions_ok,"refused":stats.actions_refused,
            "reflections":stats.reflections,"people":people})
    };
    let digest = sim.world.digest();
    drop(sim);
    let reopened = Sim::open_saved(
        path,
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        brain(),
    )?;
    ensure!(digest == reopened.world.digest(), "state changed on reopen");
    out["digest"] = json!(format!("{digest:016x}"));
    Ok(out)
}

fn main() -> Result<()> {
    let dir = std::env::args_os()
        .nth(1)
        .expect("private temporary directory");
    let path = Path::new(&dir).join("lab49.db");
    emit(json!({"ready":true}))?;
    loop {
        let line = input()?;
        if line.trim() == "stop" {
            break;
        }
        ensure!(!path.exists(), "previous output not removed");
        emit(json!({"done":run(serde_json::from_str(&line)?,&path)?}))?;
    }
    Ok(())
}
