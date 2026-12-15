//! A disposable Studio world, observed in append order, never a player save.
use aiworld_core::{
    casting::CastBrief,
    events::Event,
    life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Activity, Delta, Primitive, WorkSchedule},
    pack::Pack,
    sim::Sim,
    society,
    studio::Founder,
    time::SimTime,
    world::World,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    path::Path,
};

fn roster(w: &World) -> Vec<Value> {
    w.residents
        .values()
        .filter(|p| p.alive)
        .map(|p| {
            let schedule = p
                .occupation
                .as_ref()
                .map_or(WorkSchedule::FullTime, |x| x.schedule);
            let skills: BTreeMap<_, _> = [
                "cooking",
                "engineering",
                "operations",
                "evidence",
                "service",
            ]
            .map(|k| (k, life::effective(w, p, k, w.now).round() as i32))
            .into();
            json!({
                "id":p.id,"city":p.city,"district":p.district,"age":p.age(w.now),
                "title":p.profession,"field":life::field(p),"custom":p.occupation.is_some(),
                "schedule":schedule,"wage":p.wage_minor,"employer":p.employer,
                "available": life::available(p,w.now) && p.away_now(w.now).is_none(),
                "family":!p.children.is_empty()||p.marital.paired(),"student":p.studying.is_some(),
                "skills":skills,"net_wages":p.life.earned_wages,
            })
        })
        .collect()
}

fn firms(w: &World, pack: &Pack) -> Vec<Value> {
    let infl = pack.inflation_at(w.now);
    w.businesses
        .values()
        .filter(|b| b.open)
        .map(|b| {
            let real = |x: i64| (x as f64 / infl).round() as i64;
            json!({"id":b.id,"city":b.city,"district":b.district,"kind":b.archetype,
            "owner":b.owner,"base":b.wage_minor,"target":b.target_staff,"staff":b.employees,
            "cash":real(b.cash_minor),"revenue":real(b.revenue_last),"products":b.products.len()})
        })
        .collect()
}

// Keep only facts needed for measurement. Replaying actions by their wall time instead
// of seq would move some resolved actions across the month boundary.
fn audit(sim: &Sim) -> Result<Value> {
    let mut w = World::default();
    let mut log = vec![];
    let mut payments = BTreeSet::new();
    let mut repeated = vec![];
    let mut inside = 0i64;
    let mut outside = 0i64;
    let mut rounding = 0i64;
    let mut settlements = 0;
    let mut negative_close = 0;
    let net = sim.pack.world.demographics.net_wage_ratio;
    let mut events = 0;
    for (t, ev) in sim.store.load_events()? {
        events += 1;
        let (y, m, _) = t.ymd();
        let date = t.date_string();
        let correct = |x: i64| (x as f64 * sim.pack.inflation_at(t) * net).round() as i64;
        let mut before = None;
        let mut pay = |rid: u32, firm: Option<u32>, amount: i64| -> Result<()> {
            let p = &w.residents[&rid];
            ensure!(
                p.alive && p.employer == firm && amount == correct(p.wage_minor),
                "payroll mismatch: {date}, {rid}"
            );
            if !payments.insert((y, m, rid)) {
                repeated.push(json!([date, rid, firm]));
            }
            log.push(json!([date, rid, "pay", firm, amount]));
            Ok(())
        };
        match &ev {
            Event::Payday { id, amount_minor } => pay(*id, None, *amount_minor)?,
            Event::BusinessMonthly {
                id,
                costs_minor,
                profit_minor,
                revenue_minor,
                wages,
                dividends,
                ..
            } => {
                let b = &w.businesses[id];
                ensure!(b.open && b.employees.len() == wages.len());
                let mut seen = BTreeSet::new();
                for &(rid, amount) in wages {
                    ensure!(
                        seen.insert(rid)
                            && b.employees.get(&rid) == Some(&w.residents[&rid].wage_minor)
                    );
                    pay(rid, Some(*id), amount)?;
                }
                let residual = (revenue_minor - costs_minor - profit_minor).abs();
                ensure!(residual <= 1, "independent rounding too large");
                rounding += residual;
                let due = b.cash_minor + profit_minor
                    - b.sales_month
                    - dividends.iter().map(|(_, v)| v).sum::<i64>();
                w.apply(t, &ev);
                ensure!(w.businesses[id].cash_minor == due);
                settlements += 1;
                negative_close += i32::from(due < 0);
                continue;
            }
            Event::Consumption {
                purchases,
                outside_minor,
                ..
            } => {
                inside += purchases.iter().map(|(_, v)| v).sum::<i64>();
                outside += outside_minor;
            }
            Event::ActionResolved { id, actions, .. } => {
                for a in actions {
                    if !a.ok {
                        continue;
                    }
                    match &a.primitive {
                        Primitive::SpendTime {
                            activity: Activity::WorkExtra,
                            ..
                        } => {
                            log.push(json!([
                                date,
                                id,
                                "overtime",
                                a.minutes,
                                a.cash_delta_for(*id)
                            ]));
                        }
                        Primitive::Society {
                            action: society::Action::Pay { deal },
                        } => {
                            for (rid, d) in &a.effects {
                                if let Delta::Cash { amount } = d
                                    && *amount > 0
                                {
                                    log.push(json!([date, rid, "order", deal, amount]));
                                }
                            }
                        }
                        Primitive::SpendTime {
                            activity: Activity::JobSearch,
                            ..
                        }
                        | Primitive::Apply { .. } => {
                            log.push(json!([date, id, "search"]));
                        }
                        Primitive::Hire { .. } => log.push(json!([date, id, "offer"])),
                        _ => {}
                    }
                    for (rid, d) in &a.effects {
                        match d {
                            Delta::SetJob { profession, .. } => {
                                log.push(json!([date, rid, "set_job", profession]))
                            }
                            Delta::Quit => log.push(json!([date, rid, "quit"])),
                            Delta::FoundBusiness { id: b, .. } => {
                                log.push(json!([date, rid, "found", b]))
                            }
                            _ => {}
                        }
                    }
                }
            }
            _ => {}
        }
        if matches!(
            ev,
            Event::ActionResolved { .. }
                | Event::BusinessClosed { .. }
                | Event::Died { .. }
                | Event::StatusLost { .. }
                | Event::Effects { .. }
        ) {
            before = Some(
                w.businesses
                    .values()
                    .filter(|b| b.open)
                    .map(|b| {
                        (
                            b.id,
                            b.owner,
                            b.employees.keys().copied().collect::<Vec<_>>(),
                        )
                    })
                    .collect::<Vec<_>>(),
            );
        }
        w.apply(t, &ev);
        if let Some(old) = before {
            for (bid, owner, staff) in old {
                let b = &w.businesses[&bid];
                if !b.open {
                    let why = match &ev {
                        Event::BusinessClosed { reason, .. } => reason.as_str(),
                        _ => "other exit",
                    };
                    log.push(json!([date, owner, "closed", bid, why]));
                }
                for rid in &staff {
                    if !b.employees.contains_key(rid) {
                        log.push(json!([
                            date,
                            rid,
                            if b.open { "left" } else { "laid_off" },
                            bid
                        ]));
                    }
                }
                for &rid in b.employees.keys() {
                    if !staff.contains(&rid) {
                        log.push(json!([date, rid, "hired", bid]));
                    }
                }
            }
        }
    }
    ensure!(w.digest() == sim.world.digest(), "event fold differs");
    Ok(
        json!({"inside":inside,"outside":outside,"log":log,"events":events,"repeat_month":repeated,"rounding":rounding,"settlements":settlements,"negative_close":negative_close}),
    )
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    let (seed, n) = (args[1].parse::<u64>()?, args[2].parse::<u32>()?);
    let db = Path::new(&args[3]);
    let pack = || Pack::load(Path::new("data/world/kyiv-2019"));
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create_studio(db, pack()?, seed, n, brain())?;
    s.store.meta_set("studio", "pending")?;
    for _ in 0..n.div_ceil(100) {
        s.cast_batch(CastBrief::Realistic, Some(100), true, |_, _, _| {})?;
    }
    let revision = format!("{:016x}", s.world.digest());
    let cast = s
        .world
        .residents
        .values()
        .map(|p| Founder::from_resident(p, s.world.now))
        .collect();
    s.start_cast(cast, &revision)?;
    let initial = roster(&s.world);
    s.run_until(s.world.start.plus_days(180))?;
    let stamp = (s.world.digest(), s.world.now);
    drop(s);
    let s = Sim::open_saved(db, pack()?, brain())?;
    ensure!(
        stamp == (s.world.digest(), s.world.now),
        "changed on reopen"
    );
    let w = &s.world;
    let a = s.pack.archetype("food_venue").unwrap();
    let t = SimTime(w.now.0);
    let mut routine_pairs = 0;
    let mut routine_local = 0;
    // Opportunity, not a successful sale. The fallback seller still exists.
    for r in w
        .residents
        .values()
        .filter(|r| r.alive && r.age(t) >= 18 && r.away_now(t).is_none())
    {
        for leaf in s
            .pack
            .routine_leaves
            .iter()
            .flatten()
            .filter(|k| s.pack.category(k).is_some())
        {
            routine_pairs += 1;
            if w.businesses.values().any(|b| {
                b.open && b.city == r.city && b.products.iter().any(|p| p.category == *leaf)
            }) {
                routine_local += 1;
            }
        }
    }
    println!(
        "{}",
        json!({
            "seed":seed,"n":n,"day":t.0/1440,"net_bp":(s.pack.world.demographics.net_wage_ratio*10000.).round() as i64,
            "food_base":(a.wage_uah*100.).round() as i64, "digest":format!("{:016x}",w.digest()),
            "pack":format!("{:016x}",s.pack.hash),"initial":initial,"residents":roster(w),
            "firms":firms(w,&s.pack),"audit":audit(&s)?, "routine_pairs":routine_pairs,"routine_local":routine_local,
        })
    );
    Ok(())
}
