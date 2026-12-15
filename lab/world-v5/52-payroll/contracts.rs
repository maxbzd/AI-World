//! Reproduce the edit boundary against R6's actual event application and saved replay.
//! No branch of #43 or #44 is merged or simulated as their user interface.
use super::{game, open};
use aiworld_core::{
    events::Event,
    model::{Delta, GodOp},
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::path::Path;

fn edit(s: &Sim, file: &Path, id: u32, op: Delta) -> Result<Sim> {
    s.fork(file, None)?;
    let copy = open(file)?;
    copy.store.append(
        s.world.now,
        &Event::Effects {
            id,
            cause: "52: controlled contract".into(),
            effects: vec![(id, op)],
        },
    )?;
    drop(copy);
    open(file)
}

fn replace(s: &Sim, file: &Path, id: u32, wage: i64) -> Result<Sim> {
    s.fork(file, None)?;
    let mut copy = open(file)?;
    let profession = s.world.residents[&id].profession.clone();
    copy.god(
        vec![id],
        vec![GodOp::SetJob {
            profession,
            wage_uah: wage as f64 / 100.,
        }],
        "52: change amount only",
    )?;
    drop(copy);
    open(file)
}

pub fn check(dir: &Path) -> Result<Value> {
    let mut s = game(&dir.join("terms.db"), 43011, 24, 0)?;
    let custom = 1;
    let r = &s.world.residents[&custom];
    let occupation = r.occupation.clone();
    ensure!(occupation.is_some());
    let rate = r.wage_minor + 100;
    let keep = edit(
        &s,
        &dir.join("schedule.db"),
        custom,
        Delta::Raise { wage_minor: rate },
    )?;
    let r = &keep.world.residents[&custom];
    ensure!(r.occupation == occupation && r.wage_minor == rate);
    let reset = replace(&s, &dir.join("reset.db"), custom, rate)?;
    ensure!(reset.world.residents[&custom].occupation.is_none());
    s.run_until(s.world.start.plus_days(30))?;
    let id = 14;
    let worker = &s.world.residents[&id];
    let firm = 1;
    ensure!(worker.employer == Some(firm) && worker.wage_minor == 1610628);
    let rate = worker.wage_minor + 100;
    let lost = replace(&s, &dir.join("lost.db"), id, rate)?;
    ensure!(
        lost.world.residents[&id].employer.is_none()
            && !lost.world.businesses[&firm].employees.contains_key(&id)
    );
    let moved = edit(
        &s,
        &dir.join("move.db"),
        id,
        Delta::MoveCity {
            city: "kyiv".into(),
            district: "center".into(),
        },
    )?;
    let r = &moved.world.residents[&id];
    ensure!(
        r.employer.is_none()
            && r.wage_minor == 0
            && !moved.world.businesses[&firm].employees.contains_key(&id)
    );
    let mut kept = edit(
        &s,
        &dir.join("keep.db"),
        id,
        Delta::Raise { wage_minor: rate },
    )?;
    let r = &kept.world.residents[&id];
    ensure!(
        r.employer == Some(firm)
            && kept.world.businesses[&firm].employees[&id] == rate
            && r.wage_minor == rate
            && r.job_since == worker.job_since
    );
    kept.run_until(s.world.start.plus_days(31))?;
    drop(kept);
    let kept = open(&dir.join("keep.db"))?;
    let ledger = super::ledger::audit(&kept)?;
    let row = ledger["wages"]
        .as_array()
        .unwrap()
        .iter()
        .find(|x| x["person"] == id && x["payer"] == firm)
        .ok_or_else(|| anyhow::anyhow!("no payroll after raise"))?;
    ensure!(row["base"] == rate);
    Ok(
        json!({"controlled_raise":row,"occupation_retained":occupation,"set_job_lost_employer":true,"set_job_lost_occupation":true,"move_lost_employer":true}),
    )
}

/// Genuine scheduler on controlled copies. Day 1 at 00:00 and day 5 at 08:00
/// are AFTER the respective run_until boundary, never before it.
pub fn boundaries(dir: &Path) -> Result<Value> {
    let mut s = game(&dir.join("boundary.db"), 43011, 24, 30)?;
    let feb = s.world.start.plus_days(31);
    let mar = feb.plus_days(28);
    let mut cases = vec![];
    for off in [
        -1,
        0,
        3 * 1440,
        4 * 1440 + 479,
        4 * 1440 + 480,
        28 * 1440 - 1,
    ] {
        let t = feb.plus_minutes(off);
        s.run_until(t)?;
        for (id, op) in [
            (
                2,
                Delta::Employ {
                    business: 1,
                    wage_minor: 1_200_000,
                },
            ),
            (22, Delta::Quit),
        ] {
            let file = dir.join(format!("day-{id}-{off}.db"));
            let old = &s.world.residents[&id];
            ensure!(old.employer == if id == 2 { None } else { Some(1) });
            let edit_seq = s.store.load_events()?.len() + 1;
            let mut branch = edit(&s, &file, id, op)?;
            branch.run_until(mar)?;
            drop(branch);
            let branch = open(&file)?;
            let audit = super::ledger::audit(&branch)?;
            let pays = audit["wages"]
                .as_array()
                .unwrap()
                .iter()
                .filter(|x| x["person"] == id && x["tick"].as_i64().unwrap() >= feb.0)
                .map(|x| json!([x["seq"], x["tick"], x["payer"], x["net"], x["basis_seq"]]))
                .collect::<Vec<_>>();
            let paid = |at: i64| pays.iter().any(|x| x[1] == at);
            ensure!(
                paid(feb.0) == if id == 2 { off < 0 } else { off >= 0 },
                "firm close {id}/{off}: {pays:?}"
            );
            ensure!(
                paid(feb.0 + 4 * 1440 + 480) == (id == 2 && off >= 4 * 1440 + 480),
                "external {id}/{off}: {pays:?}"
            );
            // A discharged person may be hired again. Require proof, not a blanket exclusion.
            let changes = audit["changes"]
                .as_array()
                .unwrap()
                .iter()
                .filter(|x| x["person"] == id && x["seq"].as_u64().unwrap() >= edit_seq as u64)
                .collect::<Vec<_>>();
            ensure!(changes[0]["seq"] == edit_seq);
            if id == 22 {
                ensure!(changes[0]["reason"] == "quit" && changes[0]["base"] == 0);
                for row in &pays {
                    if row[0].as_u64().unwrap() > edit_seq as u64 {
                        ensure!(
                            changes.iter().skip(1).any(|x| x["seq"] == row[4]
                                && x["payer"] == row[2]
                                && x["reason"] == "employ"),
                            "unexplained post-quit payment {row:?}"
                        );
                    }
                }
            } else {
                ensure!(
                    changes[0]["reason"] == "employ" && paid(mar.0),
                    "march {id}/{off}: {pays:?}"
                );
            }
            cases.push(json!({"id":id,"tick":t.0,"seq":edit_seq,"pays":pays}));
        }
    }
    Ok(json!(cases))
}
