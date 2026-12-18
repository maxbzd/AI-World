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

    let neutral = dir.join("neutral.db");
    fork(&db, &neutral, pack)?;
    let case = 17 + (seed % 40) as u8 * 6;
    fn teach(
        db: &Path,
        pack: &Path,
        learner: u32,
        teacher: u32,
        sourced: bool,
        case: u8,
    ) -> Result<(i64, i64, Receipt, Receipt, [i64; 2])> {
        game::enable(db, pack)?;
        let intro = act(
            db,
            pack,
            teacher,
            "intro",
            Op::Introduce { learner, sourced },
        )?;
        let enrolled = act(
            db,
            pack,
            learner,
            "course",
            Op::Enroll {
                origin: intro.seq,
                peer: teacher,
                sourced,
            },
        )?;
        let lesson = enrolled.seq;
        advance(db, pack, 1440)?;
        let first = act(
            db,
            pack,
            learner,
            "test-1",
            Op::Apply {
                lesson,
                case,
                seen: None,
            },
        )?;
        let note = act(
            db,
            pack,
            teacher,
            "feedback",
            if sourced {
                Op::Counter { lesson, case: 2 }
            } else {
                Op::CheckIn { lesson }
            },
        )?;
        advance(db, pack, 30 * 1440)?;
        let next = act(
            db,
            pack,
            learner,
            "test-30",
            Op::Apply {
                lesson,
                case,
                seen: sourced.then_some(note.seq),
            },
        )?;
        let time = [
            intro.minutes + note.minutes,
            enrolled.minutes + first.minutes + next.minutes,
        ];
        ensure!(
            !first.attempt.as_ref().unwrap().correct
                && next.attempt.as_ref().unwrap().correct == sourced
        );
        advance(db, pack, 180 * 1440)?;
        Ok((lesson, note.seq, first, next, time))
    }
    let (lesson, counter, original, revised, time) =
        teach(&db, pack, learner, teacher, true, case)?;
    let (neutral_lesson, _, _, _, neutral_time) =
        teach(&neutral, pack, learner, teacher, false, case)?;
    ensure!(time == neutral_time, "unequal budget before day 180");
    let mut traces = Vec::new();
    for h in [0, 6, 12, 18, 23] {
        let at = 180 * 1440 + h * 60;
        if h > 0 {
            advance(&db, pack, at)?;
            advance(&neutral, pack, at)?
        }
        // Never contaminate the next appointment when only some worlds had free time.
        let mut results = Vec::new();
        for (n, (home, l, seen)) in [
            (&neutral, neutral_lesson, None),
            (&db, lesson, None),
            (&db, lesson, Some(counter)),
        ]
        .into_iter()
        .enumerate()
        {
            let child = dir.join(format!("day180-{h}-{n}.db"));
            fork(home, &child, pack)?;
            results.push(act(
                &child,
                pack,
                learner,
                "attempt-180",
                Op::Apply {
                    lesson: l,
                    case,
                    seen,
                },
            ));
            std::fs::remove_file(child)?;
        }
        if results.iter().all(|r| r.is_ok()) {
            let a = results.remove(0)?;
            let b = results.remove(0)?;
            let c = results.remove(0)?;
            ensure!(
                a.at == b.at && b.at == c.at && a.minutes == b.minutes && b.minutes == c.minutes
            );
            ensure!(
                !a.attempt.as_ref().unwrap().correct
                    && !b.attempt.as_ref().unwrap().correct
                    && c.attempt.as_ref().unwrap().correct
            );
            println!(
                "{}",
                serde_json::json!({"seed":seed,"minute_180":h*60,"earlier_slots":traces,"teacher_learner_minutes_before":time,"day_1":original,"day_30":revised,"no_source_180":a,"unaided_180":b,"reread_180":c})
            );
            return Ok(());
        }
        let outcomes: Vec<_> = results
            .into_iter()
            .map(|r| match r {
                Ok(_) => "available".into(),
                Err(e) => e.to_string(),
            })
            .collect();
        traces.push((h, outcomes));
    }
    println!(
        "{}",
        serde_json::json!({"seed":seed,"outcome":"no_common_slot","earlier_slots":traces})
    );
    Ok(())
}
