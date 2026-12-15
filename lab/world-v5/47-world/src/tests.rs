use super::*;
use aiworld_core::{
    bank,
    model::{GodOp, Primitive},
};
use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU32, Ordering},
};

fn rule(kind: Kind, amount: i32, ids: &[&str]) -> Rule {
    Rule {
        kind,
        amount,
        cities: ids.iter().map(|s| s.to_string()).collect(),
        start: 1,
        days: 90,
        every: 1,
        stop: None,
    }
}

#[test]
fn boundaries_and_stop() -> Result<()> {
    let p = pack()?;
    let mut r = rule(Kind::Energy, -12, &["kyiv", "warsaw"]);
    r.start = 30;
    r.every = 14;
    r.days = 61;
    r.validate(&p)?;
    assert_eq!(
        (1..=90).filter(|&i| r.active(i)).collect::<Vec<_>>(),
        [30, 44, 58, 72, 86]
    );
    r.stop = Some(58);
    assert!(r.active(58) && !r.active(72));
    r.stop = Some(0);
    assert!(!(1..=90).any(|i| r.active(i)));
    r.days = 62;
    assert!(r.validate(&p).is_err());
    let mut last = rule(Kind::Rent, 80, &[]);
    last.start = 90;
    last.days = 1;
    last.validate(&p)?;
    assert!(last.active(90) && !last.active(89) && !last.active(91));
    for bad in [
        rule(Kind::Rent, 81, &[]),
        rule(Kind::Transit, 301, &[]),
        rule(Kind::Energy, 0, &[]),
        rule(Kind::Energy, -13, &[]),
        rule(Kind::Energy, 1, &["kyiv", "kyiv"]),
        rule(Kind::Rent, 50, &["unknown"]),
    ] {
        assert!(bad.validate(&p).is_err());
    }
    Ok(())
}

#[test]
fn overlapping_rates_do_not_compound_or_leak() -> Result<()> {
    let p = pack()?;
    let mut x = pack()?;
    let a = rule(Kind::Rent, 60, &["kyiv"]);
    let b = rule(Kind::Rent, 40, &[]);
    let c = rule(Kind::Transit, 300, &["kyiv", "lviv"]);
    let d = rule(Kind::Transit, 120, &[]);
    for _ in 1..=30 {
        overlay(&mut x, &p, &[&a, &b, &c, &d]);
        assert_eq!(x.city_rent_level("kyiv"), 1.8);
        assert_eq!(x.city_rent_level("lviv"), 1.05);
        assert_eq!(x.route("kyiv", "lviv").unwrap().hours, 22.);
    }
    overlay(&mut x, &p, &[&c]);
    assert_eq!(x.route("kyiv", "lviv").unwrap().price_uah_2019, 1800.);
    overlay(&mut x, &p, &[]);
    for orig in &p.migration.cities {
        assert_eq!(
            x.city_rent_level(&orig.id).to_bits(),
            orig.rent_level.to_bits()
        );
    }
    for (a, b) in x.migration.routes.iter().zip(&p.migration.routes) {
        assert_eq!(a.hours.to_bits(), b.hours.to_bits());
        assert_eq!(a.price_uah_2019.to_bits(), b.price_uah_2019.to_bits());
    }
    Ok(())
}

struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Result<Self> {
        static NEXT: AtomicU32 = AtomicU32::new(0);
        let dir = env::temp_dir().join(format!(
            "lab47-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&dir)?;
        Ok(Self(dir))
    }
    fn sim(&self) -> Result<Sim> {
        let mut s = Sim::create(&self.0.join(DB), pack()?, 4701, 5, brain())?;
        s.god(
            vec![1],
            vec![
                moved("kyiv"),
                GodOp::SetCitizenship {
                    country: "UA".into(),
                },
                GodOp::SetCash { uah: 100_000. },
                GodOp::SetAge { years: 30 },
                GodOp::SetJob {
                    profession: Some("accountant".into()),
                    wage_uah: 30_000.,
                },
                GodOp::SetStat {
                    stat: "energy".into(),
                    value: 50.,
                },
            ],
            "fixture",
        )?;
        Ok(s)
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn moved(city: &str) -> GodOp {
    GodOp::MoveCity {
        city: city.into(),
        district: "center".into(),
    }
}

#[test]
fn birthday_gate_move_and_energy_limit() -> Result<()> {
    let dir = Scratch::new()?;
    let mut s = dir.sim()?;
    s.god(vec![1], vec![GodOp::SetAge { years: 17 }], "fixture")?;
    let born = s.world.residents[&1].born;
    let birthday = born.plus_minutes(18 * 525_960);
    let r = rule(Kind::Energy, 9, &["kyiv"]);
    let b = rule(Kind::Energy, 10, &[]);
    let cancel = rule(Kind::Energy, -9, &["kyiv"]);
    let cash = s.world.residents[&1].cash_minor;
    assert_eq!(pulse(&mut s, &[&r, &cancel])?, 0);
    pulse(&mut s, &[&r, &b])?;
    assert_eq!(s.world.residents[&1].body.energy, 62.);
    s.god(vec![1], vec![moved("lviv")], "fixture")?;
    pulse(&mut s, &[&r])?;
    assert_eq!(s.world.residents[&1].body.energy, 62.);
    pulse(&mut s, &[&rule(Kind::Energy, -7, &["lviv"])])?;
    let person = &s.world.residents[&1];
    assert_eq!(person.body.energy, 55.);
    assert_eq!(person.born, born);
    assert_eq!(person.cash_minor, cash);
    assert_eq!(person.age(birthday.plus_minutes(-1)), 17);
    assert_eq!(person.age(birthday), 18);
    assert!(bank::refusal(person, birthday.plus_minutes(-1), 1_000_000, 50_000, 0.4).is_some());
    assert!(bank::refusal(person, birthday, 1_000_000, 50_000, 0.4).is_none());
    Ok(())
}

#[test]
fn real_judge_changes_ticket_charge_and_time() -> Result<()> {
    fn ticket(pct: i32) -> Result<(i64, i64)> {
        let dir = Scratch::new()?;
        let mut s = dir.sim()?;
        if pct != 0 {
            overlay(
                &mut s.pack,
                &pack()?,
                &[&rule(Kind::Transit, pct, &["lviv"])],
            );
        }
        let a = s.act_now(
            1,
            "Поездка",
            vec![Primitive::Travel {
                city: "lviv".into(),
                days: 2,
            }],
            s.world.now,
        )?;
        assert!(a[0].ok, "{}", a[0].note);
        Ok((-a[0].cash_delta_for(1), a[0].minutes))
    }
    let (ordinary, travel) = ticket(0)?;
    let (high, slow) = ticket(100)?;
    assert!(
        high > ordinary && slow > travel,
        "{ordinary}/{high}, {travel}/{slow}"
    );
    Ok(())
}

#[test]
fn same_contract_due_date_and_one_payroll_per_month() -> Result<()> {
    fn settle(with_rhythm: bool, high_balance: bool) -> Result<bool> {
        let dir = Scratch::new()?;
        let mut s = dir.sim()?;
        if !high_balance {
            s.god(vec![1], vec![GodOp::SetCash { uah: 5000. }], "fixture")?;
        }
        let now = s.world.now;
        let a = s.act_now(
            1,
            "Кредит",
            vec![Primitive::Borrow {
                amount_uah: 1000.,
                months: 3,
                purpose: "На учёбу".into(),
            }],
            now,
        )?;
        assert!(a[0].ok, "{}", a[0].note);
        let loan = s.world.residents[&1].loans[0].clone();
        let mut due = vec![];
        for day in 0..90 {
            let t = now.plus_days(day);
            s.run_until(t)?;
            if with_rhythm {
                pulse(&mut s, &[&rule(Kind::Energy, 5, &[])])?;
            }
            // A resident can negotiate a raise. Compare with the contract in force,
            // not the amount paid in a different history.
            if t.ymd().2 == 5 {
                let payday = t.plus_minutes(8 * 60);
                s.run_until(payday.plus_minutes(-1))?;
                let wage = s.world.residents[&1].wage_minor;
                let amount = (wage as f64
                    * s.pack.inflation_at(payday)
                    * s.pack.world.demographics.net_wage_ratio)
                    .round() as i64;
                due.push((payday.0, amount));
            }
            s.run_until(t.plus_minutes(MIN_PER_DAY - 1))?;
        }
        let mut wages = vec![];
        let mut instalments = vec![];
        let mut early = vec![];
        for (at, event) in s.store.load_events()? {
            match event {
                Event::Payday {
                    id: 1,
                    amount_minor,
                } => wages.push((at.0, amount_minor)),
                Event::ActionResolved { id: 1, actions, .. } => {
                    for a in actions {
                        for (id, delta) in a.effects {
                            if let (1, Delta::RepayLoan { id, amount_minor }) = (id, delta) {
                                if id == loan.id {
                                    early.push((at.0, amount_minor));
                                }
                            }
                        }
                    }
                }
                Event::BankMonthly {
                    id: 1, payments, ..
                } => {
                    for (id, _, principal) in payments {
                        if id == loan.id {
                            instalments.push((at.0, principal));
                        }
                    }
                }
                _ => {}
            }
        }
        let expected = (1..=3)
            .map(|m| SimTime::from_ymd(2019, m, 5).plus_minutes(8 * 60).0)
            .collect::<Vec<_>>();
        // An autonomous early payoff can legitimately stop future instalments.
        // Demand one instalment at each deadline while principal is outstanding.
        let deadlines = expected
            .iter()
            .copied()
            .filter(|day| {
                instalments
                    .iter()
                    .chain(&early)
                    .filter(|(at, _)| at < day)
                    .map(|(_, sum)| *sum)
                    .sum::<i64>()
                    < loan.principal_minor
            })
            .collect::<Vec<_>>();
        assert_eq!(
            instalments.iter().map(|x| x.0).collect::<Vec<_>>(),
            deadlines
        );
        assert_eq!(
            instalments
                .iter()
                .chain(early.iter())
                .map(|x| x.1)
                .sum::<i64>(),
            loan.principal_minor
        );
        assert_eq!(wages.iter().map(|x| x.0).collect::<Vec<_>>(), expected);
        assert!(!s.world.residents[&1].loans.iter().any(|l| l.id == loan.id));
        assert_eq!(wages, due);
        Ok(!early.is_empty())
    }
    let mut observed = BTreeSet::new();
    for rich in [false, true] {
        for rhythm in [false, true] {
            observed.insert(settle(rhythm, rich)?);
        }
    }
    assert_eq!(observed, BTreeSet::from([false, true]));
    Ok(())
}

#[test]
fn segmented_control_matches_vanilla_single_run() -> Result<()> {
    let cfg = Setup {
        seed: 4701,
        residents: 24,
        warm: 21,
        rules: vec![],
    };
    let src = Scratch::new()?;
    let segmented = Scratch::new()?;
    let mut s = Sim::create(
        &src.0.join(DB),
        pack()?,
        cfg.seed.into(),
        cfg.residents,
        brain(),
    )?;
    s.run_until(cfg.cut())?;
    s.store.meta_set("world47", &cfg.marker())?;
    drop(s);
    fs::copy(src.0.join(DB), segmented.0.join(DB))?;
    let mut vanilla = Sim::open_saved(&src.0.join(DB), pack()?, brain())?;
    vanilla.run_until(SimTime((cfg.warm + DAYS) * MIN_PER_DAY - 1))?;
    let control = evolve(&cfg, &segmented.0.join(DB), false, false)?;
    assert_eq!(snapshot(&vanilla)?, control["samples"][3]);
    let ordinary = vanilla.store.load_events()?;
    let check = Sim::open_saved(&segmented.0.join(DB), pack()?, brain())?
        .store
        .load_events()?;
    assert_eq!(ordinary.len(), check.len());
    for (i, (x, y)) in ordinary.iter().zip(&check).enumerate() {
        assert_eq!(x, y, "№{}", i + 1);
    }
    Ok(())
}

#[test]
fn rent_changes_renters_bill_not_food_or_owners_cost() -> Result<()> {
    let dir = Scratch::new()?;
    let mut s = dir.sim()?;
    let orig = pack()?;
    let cut = rule(Kind::Rent, -80, &["kyiv"]);
    let when = SimTime::from_ymd(2019, 2, 1);
    for owns in [false, true] {
        s.god(vec![1], vec![GodOp::SetOwnsHome { value: owns }], "fixture")?;
        let before = s.living_costs(1, when);
        overlay(&mut s.pack, &orig, &[&cut]);
        let after = s.living_costs(1, when);
        assert_eq!(before.1, after.1);
        if owns {
            assert_eq!(before.0, after.0)
        } else {
            assert!(before.0 > after.0)
        }
        overlay(&mut s.pack, &orig, &[]);
        assert_eq!(s.living_costs(1, when), before);
    }
    Ok(())
}
