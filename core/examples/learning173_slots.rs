//! Secondary check, not the primary measurement: try the real resident's next free appointment
//! inside day 180 if midnight was busy. Never edit the DB clock or reschedule another activity.
use aiworld_core::{
    learning::{Op, Receipt, game},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use std::path::{Path, PathBuf};
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn advance(db: &Path, pack: &Path, at: i64) -> Result<()> {
    let mut s = Sim::open_saved(db, Pack::load(pack)?, brain())?;
    ensure!(s.world.now.0 <= at);
    s.run_until(SimTime(at))?;
    Ok(())
}
fn act(db: &Path, pack: &Path, who: u32, id: &str, op: Op) -> Result<Receipt> {
    let (w, r, t) = game::status(db)?;
    game::execute(db, pack, &w.unwrap_or_default(), r, t, who, id, op)
}
fn fork(db: &Path, out: &Path, pack: &Path) -> Result<()> {
    Sim::open_saved(db, Pack::load(pack)?, brain())?.fork(out, None)
}
fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let dir = PathBuf::from(
        args.next()
            .ok_or_else(|| anyhow::anyhow!("NEW-DIRECTORY SEED"))?,
    );
    let seed: u64 = args
        .next()
        .ok_or_else(|| anyhow::anyhow!("missing seed"))?
        .parse()?;
    ensure!(args.next().is_none());
    std::fs::create_dir(&dir)?;
    let db = dir.join("source.db");
    let pack = Path::new("data/world/kyiv-2019");
    let s = Sim::create(&db, Pack::load(pack)?, seed, 16, brain())?;
    let people: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| r.age(s.world.now) >= 19 && r.cash_minor >= 20000)
        .map(|r| r.id)
        .collect();
    ensure!(people.len() >= 2, "no eligible pair");
    let (learner, teacher) = (people[0], people[1]);
    drop(s);
    game::enable(&db, pack)?;
    let source = act(
        &db,
        pack,
        teacher,
        "intro",
        Op::Introduce {
            learner,
            sourced: true,
        },
    )?;
    let lesson = act(
        &db,
        pack,
        learner,
        "course",
        Op::Enroll {
            origin: source.seq,
            peer: teacher,
            sourced: true,
        },
    )?
    .seq;
    let case = 17 + (seed % 40) as u8 * 6;
    advance(&db, pack, 1440)?;
    let original = act(
        &db,
        pack,
        learner,
        "test-1",
        Op::Apply {
            lesson,
            case,
            seen: None,
        },
    )?;
    ensure!(!original.attempt.as_ref().unwrap().correct);
    let counter = act(
        &db,
        pack,
        teacher,
        "errata",
        Op::Counter { lesson, case: 2 },
    )?
    .seq;
    advance(&db, pack, 30 * 1440)?;
    let revised = act(
        &db,
        pack,
        learner,
        "test-30",
        Op::Apply {
            lesson,
            case,
            seen: Some(counter),
        },
    )?;
    ensure!(revised.attempt.as_ref().unwrap().correct);
    advance(&db, pack, 180 * 1440)?;
    let other = dir.join("reread.db");
    fork(&db, &other, pack)?;
    let mut refusals = Vec::new();
    for h in [0, 6, 12, 18, 23] {
        let at = 180 * 1440 + h * 60;
        if h > 0 {
            advance(&db, pack, at)?;
            advance(&other, pack, at)?
        }
        let a = act(
            &db,
            pack,
            learner,
            "attempt-180",
            Op::Apply {
                lesson,
                case,
                seen: None,
            },
        );
        let b = act(
            &other,
            pack,
            learner,
            "attempt-180",
            Op::Apply {
                lesson,
                case,
                seen: Some(counter),
            },
        );
        match (a, b) {
            (Ok(a), Ok(b)) => {
                ensure!(
                    a.minutes == b.minutes
                        && a.at == b.at
                        && !a.attempt.as_ref().unwrap().correct
                        && b.attempt.as_ref().unwrap().correct
                );
                println!(
                    "{}",
                    serde_json::json!({"seed":seed,"minute_180":h*60,"prior_refusals":refusals,"day_1":original,"day_30":revised,"unaided_180":a,"reread_180":b})
                );
                return Ok(());
            }
            (Err(a), Err(b)) => {
                refusals.push((h, a.to_string(), b.to_string()));
            }
            _ => anyhow::bail!("the two equal-time branches disagreed about availability"),
        }
    }
    println!(
        "{}",
        serde_json::json!({"seed":seed,"outcome":"unavailable","prior_refusals":refusals})
    );
    Ok(())
}
