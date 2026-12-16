use aiworld_core::{
    life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    social::trends::*,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{
    env, fs,
    path::{Path, PathBuf},
    time::Instant,
};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn reopen(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, brain())
}
fn access(id: &str) -> Access<'_> {
    Access {
        active_world: id,
        can_show: &|_| true,
    }
}
fn grant(c: &Command) -> Admission<'_> {
    Admission {
        view: access(&c.request.world_id),
        actor: c.request.actor,
        free_minutes: 75,
        read_minutes: if c.request.origin == Origin::Independent {
            0
        } else {
            2
        },
        approves: &|_| true,
    }
}

fn cash(s: &Sim) -> i128 {
    s.world
        .residents
        .values()
        .map(|r| r.cash_minor as i128)
        .sum()
}
fn command(s: &Sim, scope: &str, step: usize, person: u32, kind: Origin, reverse: bool) -> Command {
    let threads = (step % 2 == 1) ^ reverse;
    let channel = Channel {
        app_id: if threads { 2 } else { 1 },
        account_id: person as u64 + if threads { 200 } else { 100 },
        service_key: if threads { "threads" } else { "x" }.into(),
    };
    let names = if reverse {
        [
            "Третий звонок",
            "Третий звонок",
            "Про объявление",
            "Напев из фойе",
            "Ритм шагов",
            "Финал",
        ]
    } else {
        [
            "Дождь в стекле",
            "Дождь в стекле",
            "Вот та запись",
            "Капли в такте",
            "Город звучит",
            "Новая версия",
        ]
    };
    let texts = if reverse {
        [
            "Звонок в театре голосами хора.",
            "Урок игры на колокольчиках.",
            "Слушаю хор, делюсь находкой.",
            "Звонок хора на рояле.",
            "Добавляю шаги к партии рояля.",
            "Ссылка на версию с шагами.",
        ]
    } else {
        [
            "Записал мелодию дождя на виолончели.",
            "Записала шум дождя без музыки.",
            "Делюсь ссылкой на мелодию.",
            "Добавил гитару к виолончели.",
            "К гитаре добавлен вокал.",
            "Ссылка на версию с вокалом.",
        ]
    };
    Command {
        request: Request {
            world_id: scope.into(),
            actor: person,
            expected_revision: s.world.trends.revision(),
            expected_minute: s.world.now.0,
            read_event: None,
            request_id: format!("action:{step}"),
            channel,
            origin: kind,
        },
        title: names[step].into(),
        text: texts[step].into(),
    }
}
fn send(s: &mut Sim, c: &Command) -> Result<Reference> {
    let before = (s.world.post_count, s.world.trends.revision(), cash(s));
    let out = s.publish_trend(&grant(c), c.clone())?;
    ensure!(
        out.accepted,
        "step {:?}, {:?}",
        c.request.request_id,
        out.reason
    );
    ensure!(
        out.amount_minor == 0
            && out.event_refs == vec![before.1 + 1]
            && out.revision == before.1 + 1
    );
    ensure!(s.publish_trend(&grant(c), c.clone())? == out);
    ensure!(
        (s.world.post_count, s.world.trends.revision(), cash(s))
            == (before.0 + 1, before.1 + 1, before.2)
    );
    let target = out.target.unwrap();
    let p = s.world.posts.last().unwrap();
    ensure!(
        p.id == target.post_id
            && p.author == target.author
            && p.topic == c.title
            && p.text == c.text
    );
    Ok(target)
}

fn play(dir: &Path, seed: u64, reverse: bool) -> Result<serde_json::Value> {
    fs::create_dir(dir)?;
    let path = dir.join("world.db");
    let mut sim = Sim::create(&path, pack()?, seed, 24, brain())?;
    let first = sim.world.now.plus_minutes(720);
    sim.run_until(first)?;
    let mut ids: Vec<_> = sim
        .world
        .residents
        .values()
        .filter(|r| life::available(r, first) && !r.real && r.posts_today(first) == 0)
        .map(|r| r.id)
        .collect();
    ensure!(ids.len() >= 5);
    if reverse {
        ids.reverse();
    }
    let scope = format!("world-{seed}");
    let view = access(&scope);
    let mut chain: Vec<Reference> = Vec::new();
    let mut first_link = None;
    let mut wave = None;
    let mut saturated = None;
    let mut time_us = 0;
    for (step, id) in [ids[0], ids[1], ids[2], ids[3], ids[4], ids[2]]
        .into_iter()
        .enumerate()
    {
        let source = |i: usize| chain[i].clone();
        let origin = match step {
            0 | 1 => Origin::Independent,
            2 => Origin::Link { parent: source(0) },
            3 | 4 => Origin::Remix {
                parent: source(step - 1),
            },
            _ => Origin::Link { parent: source(4) },
        };
        if step == 2 {
            sim.fork(&dir.join("without-link.db"), None)?;
            drop(sim);
            sim = reopen(&path)?;
        }
        if step == 5 {
            drop(sim);
            sim = reopen(&path)?;
            let c: &Command = first_link.as_ref().unwrap();
            let replay = sim.publish_trend(&grant(c), c.clone())?;
            ensure!(replay.target.as_ref() == Some(&chain[2]));
            ensure!(sim.trend_view(&view, &chain[4]).unwrap() == *wave.as_ref().unwrap());
            sim.run_until(first.plus_days(1).plus_minutes(175))?;
        }
        let c = command(&sim, &scope, step, id, origin, reverse);
        if step == 2 {
            first_link = Some(c.clone());
        }
        let start = Instant::now();
        let target = send(&mut sim, &c)?;
        time_us += start.elapsed().as_micros();
        chain.push(target.clone());
        let v = sim.trend_view(&view, &target).unwrap();
        ensure!(v.path[0].target == chain[usize::from(step == 1)]);
        if step == 4 {
            ensure!(v.phase == Phase::Wave);
            wave = Some(v);
        } else if step == 5 {
            ensure!(v.phase == Phase::Saturated);
            saturated = Some(v);
        }
        if step < 4 {
            sim.run_until(sim.world.now.plus_minutes(40))?;
        }
    }
    let mut negative = reopen(&dir.join("without-link.db"))?;
    // Replay exactly the same clock steps and restarts in both arms. The
    // control omits the link, then tries the same remix at the same time.
    negative.run_until(first.plus_minutes(120))?;
    let original = negative.world.digest();
    let c = command(
        &negative,
        &scope,
        3,
        ids[3],
        Origin::Remix {
            parent: chain[2].clone(),
        },
        reverse,
    );
    let no = negative.publish_trend(&grant(&c), c.clone())?;
    ensure!(!no.accepted && no.reason == Reason::Denied && negative.world.digest() == original);
    negative.run_until(first.plus_minutes(160))?;
    drop(negative);
    let mut negative = reopen(&dir.join("without-link.db"))?;
    negative.run_until(first.plus_days(1).plus_minutes(175))?;
    ensure!(negative.world.now == sim.world.now);
    let until = sim.world.now.plus_days(7);
    let end = Instant::now();
    sim.run_until(until)?;
    let run_us = end.elapsed().as_micros();
    let end = Instant::now();
    negative.run_until(until)?;
    let control_us = end.elapsed().as_micros();
    let disabled = negative.trend_view(&view, &chain[0]).unwrap();
    ensure!(disabled.phase == Phase::Quiet && disabled.links == 0 && disabled.remixes == 0);
    let faded = sim.trend_view(&view, &chain[5]).unwrap();
    let other = sim.trend_view(&view, &chain[1]).unwrap();
    ensure!(
        faded.phase == Phase::Faded
            && faded.path.len() == 5
            && other.phase == Phase::Quiet
            && other.path.len() == 1
    );
    let digest = sim.world.digest();
    drop(sim);
    let sim = reopen(&path)?;
    ensure!(sim.world.digest() == digest && sim.trend_view(&view, &chain[5]).unwrap() == faded);
    let cost: i64 = faded
        .path
        .iter()
        .chain(&other.path)
        .map(|n| n.cost_minutes)
        .sum();
    let proof = json!({"world":scope,"seed":seed,"wave":wave,"saturated":saturated,"faded":faded,"separate":other,
        "without_link":disabled,"rejected":no,"time":until.0,"minutes":cost,"direct_minor":0,
        "cash_end":cash(&sim),"cash_control_end":cash(&negative),"digest":format!("{digest:016x}")});
    fs::write(dir.join("trace.json"), serde_json::to_vec_pretty(&proof)?)?;
    Ok(
        json!({"seed":seed,"minutes":cost,"digest":proof["digest"],"write_retry_us":time_us,"step7d_us":run_us,"control7d_us":control_us}),
    )
}

fn main() -> Result<()> {
    let mut args = env::args().skip(1);
    let dir = PathBuf::from(args.next().expect("NEW-DIRECTORY SEED [SEED ...]"));
    let seeds = args
        .map(|s| s.parse::<u64>())
        .collect::<Result<Vec<_>, _>>()?;
    ensure!(!seeds.is_empty());
    fs::create_dir(&dir)?;
    for seed in seeds {
        let mut results = vec![];
        for tag in ["a", "aa"] {
            let root = dir.join(format!("{seed}-{tag}"));
            results.push(play(&root, seed, seed >= 130200)?);
        }
        ensure!(
            fs::read(dir.join(format!("{seed}-a/trace.json")))?
                == fs::read(dir.join(format!("{seed}-aa/trace.json")))?
        );
        println!("{}", json!(results));
    }
    Ok(())
}
