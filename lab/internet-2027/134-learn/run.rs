// One controlled, offline arm per process. Never open a user profile here.
use aiworld_core::{
    learn::{Action, FileOwner, Request},
    life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    time::Instant,
};

fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn sim(db: &Path) -> Result<Sim> {
    Sim::open_saved(
        db,
        pack()?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}
fn stats(s: &Sim, id: u32) -> Value {
    let w = &s.world;
    let r = &w.residents[&id];
    let skill = w.paths.get(&id).and_then(|p| p.skills.get("writing"));
    json!({"now":w.now.0,"cash_minor":r.cash_minor,"writing":life::effective(w,r,"writing",w.now),
        "frozen_after_30d":life::effective(w,r,"writing",w.now.plus_days(30)),
        "last_practice":skill.map(|x|x.practice),"last_attempts":skill.map(|x|x.attempts),
        "mood":r.body.mood,"alive":r.alive,"messages_sent":r.life.messages_sent,
        "meetings":w.paths.get(&id).map(|p|p.ties.values().map(|b|b.meetings).sum::<u32>()).unwrap_or(0),
        "partner":r.partner,"posts":r.life.posts})
}
fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    ensure!(
        (4..=5).contains(&args.len()),
        "usage: learn134 SEVEN_DAY_PROFILE FRESH_OUTPUT A|B|C [4|1]"
    );
    let gap = match args.get(4).map(String::as_str) {
        Some("4") | None => 4,
        Some("1") => 1,
        _ => anyhow::bail!("expected the primary (4) or independent (1) interval"),
    };
    let input = Path::new(&args[1]);
    let db = PathBuf::from(&args[2]);
    ensure!(!db.exists(), "new output required");
    let course = match args[3].as_str() {
        "A" => 0,
        "B" => 1,
        "C" => 2,
        _ => anyhow::bail!("unknown arm"),
    };
    let start = Instant::now();
    let mut s = sim(input)?;
    ensure!(s.world.now == s.world.start.plus_days(7), "wrong baseline");
    let seed = s.world.seed;
    s.fork(&db, None)?;
    drop(s);
    s = sim(&db)?;
    let first = s.world.now.plus_minutes(21 * 60);
    s.run_until(first)?;
    let id = *s
        .world
        .residents
        .keys()
        .find(|&&id| {
            let r = &s.world.residents[&id];
            !r.real
                && r.age(first) >= 18
                && life::available(r, first)
                && !s
                    .world
                    .paths
                    .get(&id)
                    .and_then(|p| p.last_session)
                    .is_some_and(|at| first.0 - at.0 < 1440)
        })
        .context("no eligible resident")?;
    let before = stats(&s, id);
    drop(s);
    let mut attempts = vec![];
    for (module, text) in [(1, "Свободно: 25"), (2, "За двоих: 246,90 грн")] {
        let owner = FileOwner::open(&db, &pack()?, id, true)?;
        if course != 0 {
            let d = owner.desk()?;
            let q = Request {
                world_id: d.world_id,
                actor: id,
                request_id: format!("arm-{module}"),
                expected_revision: d.revision,
                expected_minute: d.now_minute,
                action: Action::Submit {
                    course,
                    module,
                    copy: text.to_owned(),
                    quoted_minor: 0,
                },
            };
            let result = owner.submit(q.clone())?;
            if result.accepted {
                let repeated = owner.submit(q)?;
                ensure!(
                    repeated.reason == "Replayed"
                        && repeated.receipt == result.receipt
                        && repeated.cost_minutes == 0,
                    "invalid retry"
                );
            }
            attempts.push(result);
        } else {
            let headings = owner.titles()?;
            ensure!(
                headings.len() == 2 && headings == owner.titles()?,
                "unstable titles"
            );
        }
        if module == 1 {
            sim(&db)?.run_until(first.plus_days(gap))?;
        }
    }
    let mut s = sim(&db)?;
    let studied = stats(&s, id);
    let tick = Instant::now();
    s.run_until(first.plus_days(gap + 30))?;
    let ms = tick.elapsed().as_secs_f64() * 1e3;
    let pre = stats(&s, id);
    let now = s.world.now;
    ensure!(now == SimTime(first.0 + (gap + 30) * 1440));
    let mut post = Value::Null;
    if s.world.residents[&id].alive {
        let text =
            "Выставка: 48 мест, 19 занято. Свободно: 29. Билет 38,40 грн. За двоих: 76,80 грн.";
        let a = s.act_now(
            id,
            "Проверка: опубликовать новую афишу",
            vec![Primitive::Post {
                text: text.into(),
                topic: "culture".into(),
            }],
            now,
        )?;
        for action in &a {
            for (actor, effect) in &action.effects {
                if let Delta::Post {
                    id: post_id,
                    likes,
                    comments,
                    new_followers,
                    ..
                } = effect
                {
                    ensure!(action.ok && id == *actor);
                    post = json!({"post":post_id,"likes":likes,"comments":comments,"new_followers":new_followers,"minutes":action.minutes});
                }
            }
        }
    }
    let digest = s.world.digest();
    let after = stats(&s, id);
    drop(s);
    let reopened = sim(&db)?;
    ensure!(
        digest == reopened.world.digest(),
        "post did not survive replay"
    );
    let rss = std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|s| {
            s.lines()
                .find(|l| l.starts_with("VmHWM:"))
                .and_then(|l| l.split_whitespace().nth(1)?.parse::<u64>().ok())
        });
    println!(
        "{}",
        json!({"seed":seed,"arm":args[3],"actor":id,"before":before,"attempts":attempts,"studied":studied,"pre_task":pre,"post":post,"after":after,"tick_ms":ms,"total_ms":start.elapsed().as_secs_f64()*1e3,"rss_kib":rss})
    );
    Ok(())
}
