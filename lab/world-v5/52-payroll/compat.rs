//! Fresh isolated compatibility probe on each referenced PR plus replay.patch.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{env, path::Path};

fn open(name: &str) -> Result<Sim> {
    Sim::open_saved(
        Path::new(name),
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}

fn main() -> Result<()> {
    let args = env::args().collect::<Vec<_>>();
    let old = open(&args[1])?;
    ensure!(old.world.residents[&14].life.earned_wages == 1301070 + 2082722);
    let db = &args[2];
    let mut s = open(db)?;
    let feb = s.world.start.plus_days(31);
    #[cfg(lives44)]
    let payday = feb.plus_days(4).plus_minutes(480);
    ensure!(s.world.residents[&14].employer == Some(1));

    #[cfg(editor43)]
    {
        use aiworld_core::model::GodOp;
        let rate: i64 = args[3].parse()?;
        let old_since = s.world.residents[&14].job_since;
        let old_job = s.world.residents[&1].occupation.clone();
        ensure!(old_job.is_some());
        let changes = serde_json::from_value(json!({"wage": rate as f64/100.0}))?;
        s.god(vec![14, 1], vec![GodOp::Edit { changes }], "52")?;
        drop(s);
        let mut s = open(db)?;
        let r = &s.world.residents[&14];
        ensure!(r.employer == Some(1) && r.wage_minor == rate && r.job_since == old_since);
        ensure!(s.world.businesses[&1].employees[&14] == rate);
        ensure!(s.world.residents[&1].occupation == old_job);
        s.run_until(feb)?;
        drop(s);
        let s = open(db)?;
        let sum = s.world.residents[&14].life.earned_wages;
        ensure!(
            sum == (rate as f64
                * s.pack.inflation_at(feb)
                * s.pack.world.demographics.net_wage_ratio)
                .round() as i64
        );
        let events = s.store.load_events()?;
        ensure!(events.iter().any(|(t, e)| *t == feb
            && matches!(e, Event::BusinessMonthly {id: 1,wages,..} if wages.contains(&(14,sum)))));
        println!(
            "{}",
            json!({"rate":rate,"net":sum,"company":1,"kept_schedule":true})
        );
    }
    #[cfg(lives44)]
    {
        use aiworld_core::model::Delta;
        s.run_until(feb)?;
        let paid = s.world.last_pay[&14];
        ensure!(paid.company == Some(1) && paid.net_minor == 1301070);
        s.store.append(
            feb,
            &Event::Effects {
                id: 14,
                cause: "52: switch".into(),
                effects: vec![(
                    14,
                    Delta::SetJob {
                        profession: Some("cleaner".into()),
                        wage_minor: 2577004,
                    },
                )],
            },
        )?;
        drop(s);
        let mut s = open(db)?;
        ensure!(s.world.residents[&14].employer.is_none() && s.world.last_pay[&14] == paid);
        s.run_until(payday)?;
        drop(s);
        let s = open(db)?;
        ensure!(s.world.residents[&14].life.earned_wages == paid.net_minor);
        ensure!(
            !s.store
                .load_events()?
                .iter()
                .any(|(t, e)| *t == payday && matches!(e, Event::Payday { id: 14, .. }))
        );
        println!(
            "{}",
            json!({"company":1,"net":paid.net_minor,"external_after_switch":0})
        );
    }
    Ok(())
}
