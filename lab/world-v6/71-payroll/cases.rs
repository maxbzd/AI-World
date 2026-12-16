//! Deliberate inputs, not autonomous behaviour. Jump the fixture clock between
//! checkpoints; the actual R6 scheduler still closes each firm and pays every fifth.
use super::{Sim, SimTime, new, open};
use aiworld_core::{
    events::Event,
    model::{Activity, Delta, GodOp, Primitive},
};
use anyhow::{Result, ensure};
use std::path::Path;

fn jump(s: Sim, db: &Path, t: SimTime) -> Result<Sim> {
    ensure!(s.world.now <= t);
    s.store.meta_set("now", &t.0.to_string())?;
    drop(s);
    open(db)
}
fn change(s: &mut Sim, id: u32, delta: Delta) -> Result<()> {
    let event = Event::Effects {
        id,
        cause: "№71 · controlled contract".into(),
        effects: vec![(id, delta)],
    };
    s.store.append(s.world.now, &event)?;
    s.world.apply(s.world.now, &event);
    Ok(())
}
fn job(name: &str, wage_minor: i64) -> Delta {
    Delta::SetJob {
        profession: Some(name.into()),
        wage_minor,
    }
}
fn hire(business: u32, wage_minor: i64) -> Delta {
    Delta::Employ {
        business,
        wage_minor,
    }
}

pub fn boundaries(db: &Path, mode: &str) -> Result<Sim> {
    let mut s = new(db, 71991, 24, mode)?;
    let jan = s.world.start;
    let feb = jan.plus_days(31);
    let mar = feb.plus_days(28);
    for bid in [501, 502] {
        change(
            &mut s,
            1,
            Delta::FoundBusiness {
                id: bid,
                name: format!("Мастерская {bid}"),
                archetype: "software_startup".into(),
                pitch: String::new(),
                fit: 0.7,
                capital_minor: 900_000_000,
                city: "kyiv".into(),
                district: "podilskyi".into(),
                target_staff: 30,
                wage_minor: 2_000_000,
            },
        )?;
    }
    for id in 2..=24 {
        let term = match id {
            8..=13 | 15 | 16 | 20 | 22 | 23 => hire(501, 2_000_000),
            17 => hire(501, 0),
            18 => job("pensioner", 290_000),
            19 => job("student", 120_000),
            21 => job("cashier", 0),
            _ => job("cashier", 1_200_000),
        };
        change(&mut s, id, term)?;
    }
    s.god(
        vec![19],
        vec![GodOp::Stipend { uah: 123 }],
        "Отдельная стипендия",
    )?;
    let jan5 = jan.plus_days(4).plus_minutes(480);
    s = jump(s, db, jan5.plus_minutes(-1))?;
    s.run_until(jan5)?;
    // The same amount twice on one day is not a duplicate monthly payment.
    let mut valid = vec![];
    for (id, minute) in [(24, 60), (24, 180), (17, 240), (18, 300), (19, 360)] {
        let t = jan5.plus_minutes(minute);
        s = jump(s, db, t)?;
        let before = &s.world.residents[&id];
        let (cash, earned) = (before.cash_minor, before.life.earned_wages);
        let jobs = s.act_now(
            id,
            "extra",
            vec![Primitive::SpendTime {
                activity: Activity::WorkExtra,
                minutes: 60,
            }],
            t,
        )?;
        let r = &s.world.residents[&id];
        ensure!(
            r.life.earned_wages == earned && jobs.len() == 1 && jobs[0].ok == (id == 24),
            "extra work {id}: {jobs:?}"
        );
        if id == 24 {
            valid.push(r.cash_minor - cash);
        } else {
            ensure!(r.cash_minor == cash);
        }
    }
    ensure!(valid.len() == 2 && valid[0] == valid[1] && valid[0] > 0);
    s = jump(s, db, jan.plus_days(14))?;
    change(&mut s, 14, hire(501, 2_000_000))?;
    change(&mut s, 15, Delta::Quit)?;
    change(
        &mut s,
        20,
        Delta::Raise {
            wage_minor: 2_400_000,
        },
    )?;
    change(&mut s, 22, hire(502, 1_500_000))?;
    change(&mut s, 23, Delta::Raise { wage_minor: 0 })?;
    s = jump(s, db, jan.plus_days(23))?;
    let dest = if s.world.residents[&16].city == "kyiv" {
        "warsaw"
    } else {
        "kyiv"
    };
    change(
        &mut s,
        16,
        Delta::MoveCity {
            city: dest.into(),
            district: "center".into(),
        },
    )?;
    // 2..7 enter and 8..13 leave. At offset 0 or 6240 the scheduler
    // settles first; the contract change at the identical minute is appended later.
    for (i, off) in [-1, 0, 4320, 6239, 6240, 40319].into_iter().enumerate() {
        let t = feb.plus_minutes(off);
        if t == s.world.now.plus_minutes(1) {
            s.run_until(t)?;
        } else {
            s = jump(s, db, t)?;
        }
        change(&mut s, 2 + i as u32, hire(501, 2_000_000))?;
        change(&mut s, 8 + i as u32, job("cashier", 1_200_000))?;
        if off == 4320 {
            change(&mut s, 14, job("cashier", 1_200_000))?;
            change(&mut s, 24, hire(501, 2_000_000))?;
        }
    }
    s.run_until(mar)?;
    let mar5 = mar.plus_days(4).plus_minutes(480);
    s = jump(s, db, mar5.plus_minutes(-1))?;
    s.run_until(mar5)?;
    Ok(s)
}
