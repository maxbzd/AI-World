//! JSONL adapter to an unmodified R6 simulation. No fixture editing after setup.
//! Only accepts a *new* database; Python uses a separate temporary directory per run.
use aiworld_core::{
    life::{Choice, available},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Occupation, WorkSchedule},
    pack::Pack,
    sim::Sim,
    studio::{Founder, Scenario},
    time::SimTime,
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::{
    env,
    io::{self, BufRead, Write},
    path::{Path, PathBuf},
};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}

fn create(path: &Path, seed: u64) -> Result<Sim> {
    // The generated characteristics, health and temperament vary by world.
    // Explicit links, household constraints and schedules are paired fixtures.
    let mut sim = Sim::create_studio(path, pack()?, seed, 8, brain())?;
    sim.store.meta_set("studio", "pending")?;
    let at = sim.world.now;
    let home = &sim.pack.world.home_city;
    let district = &sim.studio_districts()[home][0];
    let mut founders = Vec::new();
    for r in sim.world.residents.values() {
        let mut p = Founder::from_resident(r, at);
        let i = r.id as usize - 1;
        p.name = [
            "Саша", "Женя", "Валя", "Лёля", "Шура", "Ника", "Мира", "Тоша",
        ][i]
            .into();
        p.age = [32, 36, 31, 66, 28, 45, 34, 9][i];
        p.cash = 12500.;
        p.city = home.clone();
        p.district = district.clone();
        p.owns_home = true;
        p.portrait.daily_life.home = match r.id {
            1 | 7 => "Живу самостоятельно",
            2 => "Живу с ребёнком. Помогаю старшему родственнику",
            3 => "После смен возвращаюсь к репетициям",
            4 => "Обращаюсь за помощью, если не успеваю с бытом",
            8 => "Живу с родителем",
            _ => "Иногда встречаюсь с друзьями после работы",
        }
        .into();
        p.portrait.daily_life.hobbies = vec![
            [
                "drawing", "writing", "music", "reading", "music", "drawing", "writing", "drawing",
            ][i]
                .into(),
        ];
        p.portrait.appearance.attractiveness = r.body.appearance;
        if matches!(r.id, 4 | 8) {
            p.profession = None;
            p.occupation = None;
            p.wage = 0.;
        } else {
            p.profession = Some("Дежурный малой сцены".into());
            p.wage = 16500.;
            p.occupation = Some(Occupation {
                field: "service".into(),
                schedule: match r.id {
                    2 | 3 => WorkSchedule::Shifts,
                    5 => WorkSchedule::PartTime,
                    _ => WorkSchedule::FullTime,
                },
            });
        }
        founders.push(p);
    }
    let mut links = vec![];
    for (a, b, kind) in [
        (2, 4, "родитель"),
        (8, 2, "родитель"),
        (1, 2, "дружба"),
        (2, 5, "дружба"),
        (1, 3, "дружба"),
        (3, 5, "дружба"),
        (3, 6, "дружба"),
        (4, 6, "дружба"),
        (5, 6, "дружба"),
    ] {
        for (from, to, label) in [
            (a, b, kind),
            (
                b,
                a,
                if kind == "родитель" {
                    "ребёнок"
                } else {
                    kind
                },
            ),
        ] {
            let scores = if kind == "родитель" {
                [94, 89, 83, 0, 86, 0]
            } else {
                [76, 72, 68, 0, 67, 3]
            };
            links.push(json!({"from":from,"to":to,"kind":label,"scores":scores,"story":"Знакомы до старта опыта"}));
        }
    }
    let scenario: Scenario = serde_json::from_value(json!({"links":links}))?;
    let revision = format!("{:016x}", sim.world.digest());
    sim.start_scenario(founders, &revision, scenario)?;
    Ok(sim)
}

fn snapshot(sim: &Sim) -> Value {
    let w = &sim.world;
    let at = w.now;
    let mut people = serde_json::Map::new();
    for (&id, r) in &w.residents {
        if id > 8 {
            continue;
        }
        let p = w.paths.get(&id);
        let shifts = (0..5)
            .map(|d| {
                let day = at.plus_days(d);
                if let Some(job) = &r.occupation {
                    job.schedule.minutes(day)
                } else if r.profession.is_some() && day.weekday() < 5 {
                    480
                } else {
                    0
                }
            })
            .collect::<Vec<_>>();
        let deadlines = w
            .agendas
            .get(&id)
            .map(|x| x.active.iter().map(|a| a.due.0).collect::<Vec<_>>())
            .unwrap_or_default();
        people.insert(id.to_string(),json!({
            "weekly":aiworld_core::rng::mix(0xFEED,id as u64)%7,
            "unread":r.unread().map(|m|m.from).collect::<Vec<_>>(),
            "age":r.age(at),"alive":r.alive,"available":available(r,at) && !r.real,
            "name":r.name,"city":r.city,"away":r.away_now(at),"district":r.district,
            "children":r.children,"parents":[r.mother,r.father],"partner":r.partner,
            "study":r.studying.is_some() && at.weekday()<5,"work":shifts,
            "job":[r.profession,r.occupation,r.wage_minor,r.employer,w.businesses.values().filter(|b|b.owner==id && b.open).map(|b|b.id).collect::<Vec<_>>()],
            "interest":r.portrait.as_ref().and_then(|p|p.daily_life.hobbies.first()),
            "mood":r.body.mood,"health":r.body.health,"energy":r.body.energy,
            "agree":r.traits.agreeableness,"social":r.traits.extraversion,
            "bonds":r.relations,
            "fatigue":p.map_or(0.,|p|p.fatigue),"pending":p.is_some_and(|p|p.pending.is_some()),
            "last":p.and_then(|p|p.last_session),"booking":p.and_then(|p|p.booking.as_ref()),
            "wake":r.wake_at,"deadlines":deadlines,
            "cash":r.cash_minor,
        }));
    }
    Value::Object(people)
}

fn main() -> Result<()> {
    let mut args = env::args().skip(1);
    let db = PathBuf::from(args.next().context("expected a new lab database path")?);
    let seed = args.next().context("missing seed")?.parse::<u64>()?;
    ensure!(
        args.next().is_none() && !db.try_exists()?,
        "use an unused temporary path"
    );
    let mut sim = create(&db, seed)?;
    let finish = sim.world.now.plus_days(60);
    let mut stdout = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let cmd: Value = serde_json::from_str(&line?)?;
        let reply = match cmd["op"].as_str() {
            Some("advance") => {
                let t = SimTime(cmd["at"].as_i64().context("time")?);
                ensure!(t >= sim.world.now && t <= finish, "clock outside trial");
                sim.run_until(t)?;
                snapshot(&sim)
            }
            Some("play") => {
                let id = u32::try_from(cmd["id"].as_u64().context("actor")?)?;
                let choice: Choice = serde_json::from_value(cmd["choice"].clone())?;
                let intent = cmd["intent"].as_str().context("intent")?;
                let now = sim.world.now;
                let r = sim.world.residents.get(&id).context("unknown actor")?;
                ensure!(
                    available(r, now) && !r.real && r.age(now) >= 18 && intent.starts_with("57/"),
                    "ineligible"
                );
                ensure!(
                    matches!(
                        choice.activity.as_str(),
                        "chores" | "invite" | "message" | "practice" | "walk"
                    ),
                    "unknown action"
                );
                if matches!(choice.activity.as_str(), "invite" | "message") {
                    let other = sim.world.residents.get(&choice.who).context("recipient")?;
                    ensure!(
                        available(other, now)
                            && !other.real
                            && other.age(now) >= 18
                            && id != other.id,
                        "recipient unavailable"
                    );
                }
                let actions = sim.act_now(id, intent, vec![choice.primitive()], now)?;
                ensure!(actions.len() == 1, "unexpected number of actions");
                // Serialize f32 directly, just as SQLite does; Value widens them to f64.
                writeln!(stdout, "{}", serde_json::to_string(&actions[0])?)?;
                stdout.flush()?;
                continue;
            }
            Some("digest") => json!(format!("{:016x}", sim.world.digest())),
            Some("reopen") => {
                let before = (sim.world.now, sim.world.digest());
                drop(sim);
                sim = Sim::open_saved(&db, pack()?, brain())?;
                ensure!(
                    before == (sim.world.now, sim.world.digest()),
                    "state changed on reopen"
                );
                json!(format!("{:016x}", before.1))
            }
            _ => anyhow::bail!("unknown operation"),
        };
        writeln!(stdout, "{}", reply)?;
        stdout.flush()?;
    }
    Ok(())
}
