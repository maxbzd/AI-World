//! Standalone Rust probe for synthetic data only. Built with the base core library.
use aiworld_core::{
    events::Event, life::{Change, Choice}, mind::{Brain, CacheMode}, mock::MockMind,
    model::{Delta, GodOp, Primitive}, news, pack::Pack, sim::Sim, time::SimTime,
};
use std::{error::Error, io::{self, Write}, path::Path};

const POST: &str = "Короткая заметка о рисунке";
const TOPIC: &str = "drawing";

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn setup(pack: Pack, dir: &Path) -> Result<(), Box<dyn Error>> {
    let mut sim = Sim::create(&dir.join("source.db"), pack, 4, 10, brain())?;
    sim.god(vec![1, 2], vec![GodOp::SetAge { years: 30 }, GodOp::SetCash { uah: 100000. },
        GodOp::SetStat { stat: "health".into(), value: 95. },
        GodOp::SetStat { stat: "energy".into(), value: 95. },
        GodOp::SetStat { stat: "mood".into(), value: 90. },
        GodOp::SetTrait { name: "conscientiousness".into(), value: 1. },
        GodOp::SetTrait { name: "extraversion".into(), value: 1. },
    ], "Фикстура №29")?;
    sim.god(vec![1], vec![GodOp::SetFollowers { n: 500_000 }], "Фикстура: охват, не контакт")?;
    sim.god(vec![2], vec![GodOp::SetRelation { with: 1, value: 1. }], "Фикстура: знакомые")?;
    let posted = sim.act_now(1, "пост фикстуры", vec![Primitive::Post {
        text: POST.into(), topic: TOPIC.into(),
    }], sim.world.now)?;
    let (_, post) = posted.iter().filter(|a| a.ok)
        .flat_map(|a| &a.effects).find(|(_, d)| matches!(d, Delta::Post { .. }))
        .ok_or("post was not executed")?;
    let Delta::Post { id: publication, .. } = post else { unreachable!() };

    let mut met = None;
    for _ in 0..8 {
        let t = sim.world.now.plus_days(1);
        sim.run_until(t)?;
        let invite = Choice { activity: "invite".into(), who: 2, text: "Парк".into(),
            ..Default::default() };
        sim.act_now(1, "встреча фикстуры", vec![invite.primitive()], t)?;
        if let Some(b) = sim.world.paths.get(&1).and_then(|p| p.booking.clone()) {
            if b.host != 1 || b.guest != 2 {
                return Err("unexpected booking participants".into());
            }
            sim.run_until(b.when)?;
            let attended = sim.store.load_events()?.iter().any(|(t, event)| {
                *t == b.when && matches!(event, Event::Effects { effects, .. }
                    if [1, 2].iter().all(|who| effects.iter().any(|(actor, delta)|
                         *actor == *who && matches!(delta, Delta::Life { record }
                             if matches!(&**record, Change::Calendar {
                                 attended: true, failed: false, other, ..
                             } if *other == 3 - *who)))))
            });
            if attended {
                met = Some(b.when);
                break;
            }
        }
    }
    let met = met.ok_or("no attended meeting in fixed fixture")?;
    let (practice, _) = lesson(&mut sim, "practice")?;
    let (course, charge) = lesson(&mut sim, "course")?;

    let events = sim.store.news_events(100)?;
    let post_seq = events.iter().find_map(|(seq, _, e)| match e {
        Event::ActionResolved { id: 1, actions, .. } if actions.iter().flat_map(|a| &a.effects)
            .any(|(_, d)| matches!(d, Delta::Post { id, .. } if id == publication)) => Some(*seq),
        _ => None,
    }).ok_or("post not in engine news source")?;
    let public_id = format!("{post_seq}-0");
    if !news::news(&sim.world, &sim.pack, &events, &[], 100).iter()
        .any(|v| v["id"].as_str() == Some(public_id.as_str()) && v["kind"].as_str() == Some("social")
             && v["people"].as_array().is_some_and(|people|
                 people.len() == 1 && people[0].as_u64() == Some(1)))
    {
        return Err("post did not meet the engine's public threshold".into());
    }

    sim.fork(&dir.join("observed.db"), None)?;
    sim.fork(&dir.join("silent.db"), None)?;
    println!(
        "{{\"post_seq\":{post_seq},\"post_id\":{publication},\"meeting_t\":{},\"practice_t\":{},\"course_t\":{},\"course_minor\":{charge}}}",
        met.0, practice.0, course.0
    );
    Ok(())
}

fn lesson(sim: &mut Sim, format: &str) -> Result<(SimTime, i64), Box<dyn Error>> {
    for _ in 0..7 {
        let t = sim.world.now.plus_days(1);
        sim.run_until(t)?;
        let cash = sim.world.residents[&2].cash_minor;
        let choice = Choice { activity: format.into(), subject: TOPIC.into(), ..Default::default() };
        let actions = sim.act_now(2, "занятие фикстуры", vec![choice.primitive()], t)?;
        let a = &actions[0];
        if !a.ok { continue; }
        let paid = cash - sim.world.residents[&2].cash_minor;
        let cash_deltas: Vec<_> = a.effects.iter().filter_map(|(who, d)| match d {
            Delta::Cash { amount } if *who == 2 => Some(-*amount),
            _ => None,
        }).collect();
        if format == "practice" && (paid != 0 || !cash_deltas.is_empty())
            || format == "course" && (paid <= 0 || cash_deltas != [paid])
        {
            return Err("execution did not charge the expected number of times".into());
        }
        return Ok((t, paid));
    }
    Err(format!("no executed lesson: {format}").into())
}

fn fixture_pack(path: &Path) -> Result<Pack, Box<dyn Error>> {
    let mut pack = Pack::load(path)?;
    pack.start_cities.clear();
    Ok(pack)
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    if args.len() != 3 {
        return Err("usage: engine_probe PACK FRESH_FIXTURE_DIR".into());
    }
    let pack = Path::new(&args[1]);
    let dir = Path::new(&args[2]);
    let copies = ["observed.db", "silent.db"];
    if copies.iter().chain([&"source.db"]).any(|name| dir.join(name).exists()) {
        return Err("refusing a non-empty fixture directory".into());
    }
    setup(fixture_pack(pack)?, dir)?;
    io::stdout().flush()?;
    let mut reply = String::new();
    io::stdin().read_line(&mut reply)?;
    if reply.trim() != "continue" {
        return Err("observer did not finish".into());
    }
    for filename in copies {
        let mut sim = Sim::open(&dir.join(filename), fixture_pack(pack)?, brain())?;
        sim.run_until(sim.world.now.plus_days(14))?;
        println!("{:016x}", sim.world.digest());
    }
    Ok(())
}
