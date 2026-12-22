//! Runs only in a new directory of fictional profiles. No external model or network.
use aiworld_core::{
    choice::{self, Limits, Mode, Outcome, Target},
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Primitive, Sex, Tier},
    pack::Pack,
    sim::{PersonSpec, Sim},
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{fs, path::Path, time::Instant};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn setup(path: &Path, pack: Pack, seed: u64) -> Result<Sim> {
    let mut s = Sim::create(path, pack, seed, 0, brain())?;
    s.net_choice = None;
    s.reading.rule = None;
    for i in 1..=5 {
        let id = s.add_person(PersonSpec {
            name: format!("Fictional-{seed}-{i}"),
            sex: Sex::Female,
            age: 30 + i,
            district: None,
            profession: Some("software_developer".into()),
            cash_uah: Some(100000.),
            traits: None,
            about: String::new(),
            real: false,
            brief: aiworld_core::casting::CastBrief::Realistic,
        })?;
        ensure!(id == i);
    }
    let now = s.world.now;
    for k in ["smartphone", "mobile_plan_month"] {
        ensure!(
            s.act_now(
                1,
                "Подготовка: устройство",
                vec![Primitive::Buy {
                    category: k.into(),
                    tier: Tier::Budget,
                    seller: None
                }],
                now
            )?[0]
                .ok
        );
    }
    // Vary authentic, own past outcomes; these are deliberately elicited (not organic).
    match seed % 4 {
        0 => {}
        1 => {
            for peer in [4, 5] {
                s.act_now(1, "Раньше", vec![Primitive::Follow { who: peer }], now)?;
            }
        }
        2 => {
            for peer in [4, 5] {
                s.act_now(
                    1,
                    "Раньше",
                    vec![Primitive::Message {
                        to: peer,
                        text: "До встречи!".into(),
                    }],
                    now,
                )?;
            }
        }
        _ => {
            s.act_now(1, "Раньше", vec![Primitive::Follow { who: 4 }], now)?;
            s.act_now(1, "Повтор", vec![Primitive::Follow { who: 4 }], now)?;
        }
    }
    let t = now.plus_minutes(5);
    ensure!(
        s.act_now(
            2,
            "Вопрос",
            vec![Primitive::Message {
                to: 1,
                text: format!("Новости кружка {seed}?")
            }],
            t
        )?[0]
            .ok
    );
    ensure!(
        s.act_now(
            3,
            "Публикация",
            vec![Primitive::Post {
                text: format!("Открытая мастерская {seed}"),
                topic: "work".into()
            }],
            t
        )?[0]
            .ok
    );
    Ok(s)
}
fn evidence(s: &Sim) -> Result<Vec<(i64, u32, String)>> {
    let mut v = vec![];
    for (t, e) in s.store.load_events()? {
        if let Event::ActionResolved {
            id,
            intent,
            actions,
        } = e
            && intent == choice::INTENT
        {
            for a in actions {
                if a.ok && !a.effects.is_empty() {
                    v.push((t.0, id, serde_json::to_string(&a.primitive)?));
                }
            }
        }
    }
    Ok(v)
}
fn main() -> Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    ensure!(
        args.len() == 3,
        "choice172 NEW_DIRECTORY pilot|holdout|fresh|weekly"
    );
    let dir = Path::new(&args[1]);
    fs::create_dir(dir)?; // refuse existing profile paths
    let mut pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let seeds = match args[2].as_str() {
        "pilot" => 1..17,
        "holdout" => 2001..2021,
        "fresh" => 4001..4021,
        "weekly" => 6001..6004,
        _ => anyhow::bail!("unknown split"),
    };
    for seed in seeds {
        let base = dir.join(format!("base-{seed}.sqlite"));
        let mut s = setup(&base, pack, seed)?;
        let start = s.world.now;
        // Pre-intervention user save, closed for copying. Standard SQLite WAL checkpoints on close.
        pack = s.pack;
        drop(s.store);
        if args[2] == "weekly" {
            for mode in [None, Some(Mode::Rules), Some(Mode::Hybrid)] {
                for split in [false, true] {
                    let f = dir.join(format!("weekly-{seed}-{mode:?}-{split}.sqlite"));
                    fs::copy(&base, &f)?;
                    s = Sim::open_saved(&f, pack, brain())?;
                    s.net_choice = mode;
                    s.reading.rule = None;
                    if split {
                        s.run_until(start.plus_days(7))?;
                        pack = s.pack;
                        drop(s.store);
                        s = Sim::open_saved(&f, pack, brain())?;
                        s.net_choice = mode;
                        s.reading.rule = None;
                    }
                    s.run_until(start.plus_days(14))?;
                    let rows = evidence(&s)?;
                    let dg = s.world.digest();
                    let n = s.store.load_events()?.len();
                    pack = s.pack;
                    drop(s.store);
                    s = Sim::open_saved(&f, pack, brain())?;
                    ensure!(dg == s.world.digest() && rows == evidence(&s)?);
                    println!(
                        "{}",
                        json!({"seed":seed,"mode":mode,"split":split,"events":n,"digest":dg,"committed":rows})
                    );
                    pack = s.pack;
                    drop(s.store);
                }
            }
            continue;
        }
        for mode in [Mode::Rules, Mode::Model, Mode::Hybrid] {
            for what in ["permute", "hidden", "time", "advice", "work"] {
                let mut hide = None;
                for variant in [false, true] {
                    let f = dir.join("case.sqlite");
                    fs::copy(&base, &f)?;
                    s = Sim::open_saved(&f, pack, brain())?;
                    let mut t = SimTime(start.0.div_euclid(1440) * 1440 + 19 * 60);
                    let mut l = Limits::default();
                    if variant {
                        match what {
                            "permute" => l.reverse = true,
                            "hidden" => l.hide = hide,
                            "time" => l.cap = Some(1),
                            "advice" => l.advice = Some(Target::Follow(u32::MAX)),
                            "work" => t = SimTime(start.0.div_euclid(1440) * 1440 + 11 * 60),
                            _ => unreachable!(),
                        }
                    }
                    let begin = Instant::now();
                    let d = choice::decide(&s.world, &s.store, 1, t, mode, l)?;
                    let us = begin.elapsed().as_nanos();
                    let before = s.world.digest();
                    let mut fact = None;
                    if let Outcome::Use(target) = d.outcome {
                        if !variant {
                            hide = Some(target);
                        }
                        ensure!(!target.seen(&s.world, 1));
                        let a = s.act_now(1, choice::INTENT, vec![target.primitive()], t)?;
                        if a.len() == 1
                            && a[0].ok
                            && a[0].minutes == d.minutes
                            && target.matches(1, &a[0].effects)
                            && target.seen(&s.world, 1)
                        {
                            fact = Some(target);
                        }
                    } else if !variant {
                        hide = d.shortlist.first().copied();
                    }
                    let after = s.world.digest();
                    let count = s.store.load_events()?.len();
                    pack = s.pack;
                    drop(s.store);
                    s = Sim::open_saved(&f, pack, brain())?;
                    ensure!(
                        s.world.digest() == after
                            && s.store.load_events()?.len() == count
                            && fact.is_none_or(|q| q.seen(&s.world, 1)),
                        "replay differs"
                    );
                    if variant
                        && (what == "time"
                            || what == "work"
                            || what == "hidden" && hide.is_some() && d.shortlist.is_empty())
                    {
                        ensure!(fact.is_none());
                    }
                    println!(
                        "{}",
                        json!({"seed":seed,"mode":mode,"case":what,"variant":variant,"t":t.0,"choice":d,"effect":fact,"decide_ns":us,"before":before,"after":after,"seq":count,"reopened":true})
                    );
                    pack = s.pack;
                    drop(s.store);
                    fs::remove_file(f)?;
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn capabilities_fail_closed_under_real_world_boundaries() -> Result<()> {
        let tmp = std::env::temp_dir().join(format!(
            "choice172-edge-{}-{:?}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)?
                .as_nanos()
        ));
        fs::create_dir(&tmp)?;
        let mut s = setup(
            &tmp.join("world.sqlite"),
            Pack::load(
                Path::new("../data/world/kyiv-2019")
                    .canonicalize()
                    .or_else(|_| Path::new("data/world/kyiv-2019").canonicalize())?
                    .as_path(),
            )?,
            123,
        )?;
        let t = SimTime(s.world.start.0.div_euclid(1440) * 1440 + 19 * 60);
        let observe = |s: &Sim, t, lim| choice::decide(&s.world, &s.store, 1, t, Mode::Hybrid, lim);
        let initial = observe(&s, t, Limits::default())?;
        ensure!(matches!(initial.outcome, Outcome::Use(_)) && initial.shortlist.len() <= 3);
        for bad in [SimTime(i64::MIN), SimTime(i64::MAX)] {
            ensure!(observe(&s, bad, Default::default())?.outcome == Outcome::Offline);
        }
        ensure!(
            observe(
                &s,
                t,
                Limits {
                    cap: Some(1),
                    ..Default::default()
                }
            )?
            .outcome
                == Outcome::Defer
        );
        let raw = observe(
            &s,
            t,
            Limits {
                advice: Some(Target::Reply(999)),
                ..Default::default()
            },
        )?;
        ensure!(raw.fallback && !raw.shortlist.contains(&Target::Reply(999)));
        // Do not recommend a runner-up from the unrestricted catalogue when
        // the actual visible trending account is a protected real resident.
        s.world.residents.get_mut(&3).unwrap().real = true;
        ensure!(
            !observe(&s, t, Default::default())?
                .shortlist
                .iter()
                .any(|k| matches!(k, Target::Follow(_)))
        );
        s.world
            .residents
            .get_mut(&1)
            .unwrap()
            .relations
            .insert(2, -1.0);
        ensure!(observe(&s, t, Default::default())?.outcome == Outcome::Refuse);
        s.world.residents.get_mut(&1).unwrap().attention = Some(0);
        ensure!(observe(&s, t, Default::default())?.outcome == Outcome::Offline);
        s.world.residents.get_mut(&1).unwrap().attention = None;
        s.world.residents.get_mut(&1).unwrap().real = true;
        ensure!(observe(&s, t, Default::default())?.outcome == Outcome::Offline);
        let me = s.world.residents.get_mut(&1).unwrap();
        me.real = false;
        for i in &mut me.items {
            if i.category == "smartphone" {
                i.category = "laptop".into();
                i.valid_days = 0;
            }
            if i.category == "mobile_plan_month" {
                i.category = "internet_home_month".into();
                i.valid_days = 0;
            }
        }
        ensure!(!observe(&s, t, Default::default())?.shortlist.is_empty());
        for i in &mut s.world.residents.get_mut(&1).unwrap().items {
            i.bought_at = t.plus_days(1);
        }
        ensure!(observe(&s, t, Default::default())?.outcome == Outcome::Offline);
        drop(s);
        fs::remove_dir_all(tmp)?;
        Ok(())
    }
}
