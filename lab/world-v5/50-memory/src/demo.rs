//! End-to-end examples. Reopen after each attempt, reject old proposals,
//! distinguish a genuine completion from an unsuccessful trip.
use crate::{
    cases::{self, Case},
    choice::Decision,
    execute::{apply, suggest},
    memory::Outcome,
    stage::{self, Scratch},
};
use aiworld_core::sim::Sim;
use anyhow::{Result, ensure};
use std::path::Path;

fn turn(mut s: Sim, path: &Path, expected: Decision) -> Result<Sim> {
    let (p, ctx) = suggest(&s, 1, 1)?;
    ensure!(
        p.decision == expected,
        "expected {expected:?}, got {:?}",
        p.decision
    );
    let t = s.world.now;
    print!("{} · ", t);
    if let Some(c) = ctx.0[0] {
        print!("M{} {} от #{} {:?} → ", c.local, c.at, c.from, c.kind)
    }
    print!("{:?} → ", p.decision);
    let mut elapsed = 0;
    if let Some(result) = apply(&mut s, p)? {
        if matches!(p.decision, Decision::Practice | Decision::Go) {
            elapsed = i64::from(result.minutes)
        }
        println!("{}; ok={}, {} мин.", result.note, result.ok, result.minutes);
        ensure!(result.ok, "judge rejected step");
    } else {
        println!("без действия");
    }
    let digest = s.world.digest();
    let mut s = stage::reload(s, path)?;
    ensure!(digest == s.world.digest(), "different world on restart");
    let count = s.store.event_counts()?;
    ensure!(
        apply(&mut s, p)?.is_none() && count == s.store.event_counts()?,
        "replayed step"
    );
    stage::clock(&mut s, t.plus_minutes(elapsed))?;
    Ok(s)
}

pub fn run() -> Result<()> {
    use Decision::*;
    for (i, case) in [
        Case::Ill,
        Case::Moved,
        Case::Declined,
        Case::SickGuest,
        Case::Correction,
        Case::Revoked,
        Case::Practised,
        Case::NewSlot,
    ]
    .into_iter()
    .enumerate()
    {
        let seed = 50301 + i as u64;
        println!("\n{case:?} · мир {seed}");
        let dir = Scratch::new()?;
        let path = dir.db();
        let mut s = stage::create(&path, seed)?;
        let truth = cases::arrange(&mut s, case, 7)?;
        let mut s = turn(s, &path, truth.decision)?;
        match case {
            Case::Ill => {
                let next = s.world.now.plus_days(1);
                stage::clock(&mut s, next)?;
                stage::health(&mut s, false)?;
                s = turn(s, &path, Practice)?;
                s = turn(s, &path, Settle(Outcome::Practised))?;
                ensure!(
                    s.world.paths[&1]
                        .history
                        .iter()
                        .filter(|e| e.subject == "music" && e.activity == "practice")
                        .count()
                        == 1
                );
            }
            Case::Moved => {
                let plan = &s.world.agendas[&1].active[0];
                ensure!(plan.steps == 1 && plan.due == s.world.now.plus_days(2));
                let next = plan.due;
                s = turn(s, &path, Wait)?;
                stage::clock(&mut s, next)?;
                s = turn(s, &path, Verify)?;
                stage::say(&mut s, 2, 1, "Встреча 1.1: буду")?;
                s = turn(s, &path, Go)?;
            }
            Case::Correction => {
                ensure!(s.world.agendas[&1].active.len() == 1);
                continue;
            }
            _ => {}
        }
        if matches!(case, Case::Moved | Case::NewSlot) {
            let (p, _) = suggest(&s, 1, 1)?;
            ensure!(matches!(p.decision, Settle(Outcome::Met | Outcome::Missed)));
            s = turn(s, &path, p.decision)?;
        }
        ensure!(s.world.agendas[&1].active.is_empty());
        turn(s, &path, Stop)?;
    }
    Ok(())
}
