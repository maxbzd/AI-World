//! Isolated synthetic worlds. Entry point refuses an existing database.
use aiworld_core::{
    adoption::*,
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Activity, Delta, Primitive, Work},
    pack::Pack,
    rng::{fnv1a, mix},
    sim::Sim,
    world::World,
};
use anyhow::{Result, bail, ensure};
use serde_json::json;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};
const OLD: u64 = FIRST_LOCAL;
const NEW: u64 = OLD + 1;
const ON: Session = Session { enabled: true };
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn create(path: &Path, seed: u64) -> Result<Sim> {
    Sim::create(path, pack()?, seed, 32, brain())
}
fn reopen(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, brain())
}
fn fixture(s: &mut Sim, id: u32, d: Delta) -> Result<()> {
    let at = s.world.now;
    let ev = Event::Effects {
        id,
        cause: "№86 · синтетическое начальное условие".into(),
        effects: vec![(id, d)],
    };
    s.store.append(at, &ev)?;
    s.world.apply(at, &ev);
    Ok(())
}
fn work(s: &mut Sim, owner: u32, id: u32, title: &str, kind: &str) -> Result<()> {
    fixture(
        s,
        owner,
        Delta::StartWork {
            work: Work {
                id,
                title: title.into(),
                kind: kind.into(),
                quality: 50.,
                months_left: 0,
                published: Some(s.world.now),
                income_minor: 0,
            },
        },
    )
}
fn request(w: &World, id: Id, cmd: Command) -> Request {
    w.market.request(
        &format!("kyiv86:{}", w.seed),
        &format!("store86:{}", w.market.revision() + 1),
        id,
        cmd,
    )
}
fn submit(s: &mut Sim, who: Principal, id: Id, cmd: Command) -> Result<Response> {
    let req = request(&s.world, id, cmd);
    let res = ON.send(s, who, req.clone())?;
    ensure!(
        res.accepted,
        "rejected {:?} {:?} {:?} {:?}",
        who,
        id,
        req.command,
        res.reason
    );
    Ok(res)
}
fn publish(s: &mut Sim, id: Id, cmd: Command) -> Result<Response> {
    submit(s, Principal::Publisher, id, cmd)
}
fn resident(s: &mut Sim, r: u32, id: Id, cmd: Command) -> Result<Response> {
    submit(s, Principal::Resident(r), id, cmd)
}
fn team(r: u32) -> Vec<Share> {
    vec![Share {
        owner: Owner::Resident(r),
        bps: 10_000,
    }]
}
fn offer(entrant: bool, price: Price) -> Offer {
    let founder = if entrant { 2 } else { 1 };
    Offer {
        name: if entrant {
            "Конверт"
        } else {
            "Ровно"
        }
        .into(),
        city: "kyiv".into(),
        founder,
        work_id: 1,
        team: team(founder),
        edition: Edition {
            price,
            minutes: if entrant { 4 } else { 6 },
            reserve_pct: if entrant { 25 } else { 10 },
            horizon_days: if entrant { 7 } else { 30 },
            note: if entrant {
                "Лимит на неделю с неприкосновенным запасом."
            } else {
                "Остаток на день до следующего месяца."
            }
            .into(),
        },
    }
}
fn list(s: &mut Sim, id: Id, o: Offer) -> Result<()> {
    work(s, o.founder, o.work_id, &o.name, "app")?;
    publish(s, id, Command::List(o))?;
    Ok(())
}
fn fingerprint(w: &World) -> Result<u64> {
    let bytes = serde_json::to_vec(&(
        catalog(w),
        &w.residents,
        &w.businesses,
        w.now,
        w.market.revision(),
        w.market.infrastructure_minor(),
    ))?;
    Ok(fnv1a(&bytes))
}
fn reliable(s: Sim, path: &Path) -> Result<Sim> {
    let before = fingerprint(&s.world)?;
    drop(s);
    let after = reopen(path)?;
    ensure!(
        fingerprint(&after.world)? == before,
        "replay changed aggregate or wallets"
    );
    Ok(after)
}
fn render(w: &World, path: &Path) -> Result<()> {
    let data = serde_json::to_string(&catalog(w))?.replace('<', "\\u003c");
    let html = include_str!("catalog.html").replace("__MARKET86__", &data);
    fs::write(path, html)?;
    Ok(())
}
fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    ensure!(
        args.len() >= 5,
        "store86 DIR SEED incumbent|free|paid economy|fit|steady [direct]"
    );
    let root = Path::new(&args[1]);
    fs::create_dir_all(root)?;
    let seed = args[2].parse()?;
    let price = match args[3].as_str() {
        "incumbent" => None,
        "free" => Some(Price::Free),
        "paid" => Some(Price::Subscription { amount_minor: 2103 }),
        _ => bail!("unknown scenario"),
    };
    let policy = match args[4].as_str() {
        "economy" => Policy::Economy,
        "fit" => Policy::Fit,
        "steady" => Policy::Steady,
        _ => bail!("unknown policy"),
    };
    let db = root.join("kyiv.db");
    let mut s = create(&db, seed)?;
    let start = s.world.now;
    let mut m = BTreeMap::<&str, i64>::new();
    let mut seen = BTreeSet::new();
    let mut trials = BTreeSet::new();
    let mut both = BTreeSet::new();
    let mut former = BTreeSet::new();
    let mut moved = BTreeSet::new();
    let mut entries = BTreeSet::new();
    let mut first = 0;
    // These are controlled releases, not evidence of invention.
    for rid in 1..=2 {
        fixture(&mut s, rid, Delta::Cash { amount: 100_000 })?;
    }
    for id in 1..=7 {
        publish(&mut s, id, Command::Showcase)?;
    }
    list(&mut s, OLD, offer(false, Price::Free))?;
    for day in 0..=70 {
        if day % 7 != 0 && !matches!(day, 30 | 37 | 60 | 67) {
            continue;
        }
        s.run_until(start.plus_days(day))?;
        if day == 7
            && let Some(p) = price
        {
            list(&mut s, NEW, offer(true, p))?;
        }
        for app in [OLD, NEW] {
            if s.world.market.due(app, s.world.now.0) {
                let q = request(&s.world, app, Command::Support);
                let res = ON.send(&mut s, Principal::Publisher, q)?;
                if res.accepted {
                    *m.entry("support_minor").or_default() += res.amount_minor;
                } else {
                    ensure!(
                        matches!(
                            res.reason.as_deref(),
                            Some("insufficient cash" | "invalid shares")
                        ),
                        "support failed {:?}",
                        res.reason
                    );
                    *m.entry("support_failed").or_default() += 1;
                }
            }
        }
        if day % 7 != 0 {
            continue;
        }
        let mut people: Vec<u32> = (1..=32).collect();
        people.sort_by_key(|r| mix(seed + day as u64, *r as u64));
        for rid in people {
            let Some(plan) = choose(&s.world, rid, policy) else {
                continue;
            };
            let mut cost = 0;
            let mut used = BTreeSet::new();
            let mut removed = false;
            for (app, cmd) in &plan.actions {
                let res = resident(&mut s, rid, *app, cmd.clone())?;
                cost += res.cost_minutes;
                *m.entry("minutes").or_default() += res.cost_minutes as i64;
                *m.entry("payments_minor").or_default() += res.amount_minor;
                let k = match cmd {
                    Command::Install => {
                        trials.insert((rid, *app));
                        "installs"
                    }
                    Command::Register => "registrations",
                    Command::Decline => "declines",
                    Command::Subscribe => "subscriptions",
                    Command::Renew => "renewals",
                    Command::Cancel => "cancellations",
                    Command::Visit => {
                        seen.insert(rid);
                        used.insert(*app);
                        if *app == OLD {
                            former.insert(rid);
                        }
                        if *app == NEW {
                            entries.insert(rid);
                        }
                        if plan.wanted_days == offer(*app == NEW, Price::Free).edition.horizon_days
                        {
                            *m.entry("horizon_matches").or_default() += 1;
                        }
                        ensure!(
                            s.world
                                .market
                                .private_plan(rid, *app)
                                .is_some_and(|b| b.at_minute == s.world.now.0)
                        );
                        "visits"
                    }
                    Command::Uninstall => {
                        if *app == OLD {
                            removed = true;
                        }
                        "uninstalls"
                    }
                    Command::Rate { .. } => "reviews",
                    _ => bail!("unknown buyer command"),
                };
                *m.entry(k).or_default() += 1;
            }
            ensure!(cost <= plan.budget_minutes, "overspent");
            if used.len() == 2 {
                both.insert(rid);
            }
            if former.contains(&rid) && removed && used.contains(&NEW) {
                moved.insert(rid);
            }
        }
        if day == 7 {
            first = entries.len();
        }
        if day == 35 && args.get(5).map(String::as_str) != Some("direct") {
            s = reliable(s, &db)?;
        }
    }
    s = reliable(s, &db)?;
    ensure!(s.world.market.infrastructure_minor() == m["support_minor"]);
    let cards = catalog(&s.world);
    render(&s.world, &root.join("index.html"))?;
    let mut evidence = Vec::new();
    let mut checked = 0;
    let mut legacy = 0;
    for (idx, (_, ev)) in s.store.load_events()?.into_iter().enumerate() {
        match ev {
            Event::AppMarket { entry } => {
                ensure!(entry.postings.iter().map(|p| p.amount_minor).sum::<i64>() == 0);
                checked += 1;
                if entry.amount_minor != 0
                    || matches!(entry.principal,Principal::Resident(id) if moved.contains(&id))
                {
                    evidence.push(json!({"seq":idx+1,"entry":entry}));
                }
            }
            Event::WorkMonthly {
                id,
                work,
                income_minor,
                ..
            } if s.world.market.managed(id, work) => legacy += income_minor,
            Event::ActionResolved { actions, .. } => {
                for a in actions {
                    if a.ok {
                        for (_, d) in a.effects {
                            if matches!(d, Delta::Post { .. }) {
                                *m.entry("posts").or_default() += 1;
                            }
                        }
                        match a.primitive {
                            Primitive::Meet { .. } => *m.entry("ok_meet").or_default() += 1,
                            Primitive::SpendTime {
                                activity: Activity::Relax,
                                ..
                            } => *m.entry("ok_relax").or_default() += a.minutes,
                            _ => {}
                        }
                    }
                }
            }
            _ => {}
        }
    }
    ensure!(legacy == 0 && checked == s.world.market.revision());
    let summary = json!({"seed":seed,"scenario":args[3],"policy":policy,"metrics":m,
 "trial_pairs":trials.len(),"users":seen.len(),"no_use":32-seen.len(),"multi_same_window":both.len(),
 "migrated":moved,"new_first":first,"new_total":entries.len(),
 "checked":checked,"legacy_minor":legacy,
 "cards":cards.iter().filter(|c|c.app_id>=OLD).collect::<Vec<_>>(),"digest":format!("{:016x}",fingerprint(&s.world)?)});
    fs::write(
        root.join("chain.json"),
        serde_json::to_vec_pretty(&evidence)?,
    )?;
    fs::write(
        root.join("result.json"),
        serde_json::to_vec_pretty(&summary)?,
    )?;
    if args.get(5).map(String::as_str) == Some("preview") {
        // UI-only branch: never mix manual releases or a forced close into the paired trials.
        let path = root.join("preview.db");
        s.fork(&path, None)?;
        let mut p = reopen(&path)?;
        let mut release = offer(true, price.expect("preview needs free or paid")).edition;
        release.note = "Теперь остаток округляется вниз до копейки. Срок и цена прежние.".into();
        publish(&mut p, NEW, Command::Release(release))?;
        publish(
            &mut p,
            NEW,
            Command::Transfer {
                team: vec![
                    Share {
                        owner: Owner::Resident(2),
                        bps: 6600,
                    },
                    Share {
                        owner: Owner::Resident(1),
                        bps: 3400,
                    },
                ],
            },
        )?;
        let mut side = offer(
            false,
            Price::Commission {
                amount_minor: 1001,
                rate_bps: 1250,
                provider: 4,
            },
        );
        side.name = "Две недели".into();
        side.edition.horizon_days = 14;
        side.edition.note = "Расчёт на четырнадцать дней с комиссией за обращение.".into();
        side.work_id = p.world.residents[&1]
            .works
            .iter()
            .map(|w| w.id)
            .max()
            .unwrap_or(0)
            + 1;
        list(&mut p, NEW + 1, side)?;
        publish(
            &mut p,
            NEW + 1,
            Command::SetStatus {
                status: Status::Closed,
            },
        )?;
        let p = reliable(p, &path)?;
        render(&p.world, &root.join("preview.html"))?;
    }
    println!("{}", summary);
    Ok(())
}

#[cfg(test)]
mod tests;

// Exercise the actual public endpoint projection rather than a duplicate filter.
#[cfg(test)]
#[path = "../../../server/src/events_db.rs"]
mod events_db;
#[cfg(test)]
mod adapter {
    pub fn format_time(t: i64) -> String {
        aiworld_core::time::SimTime(t).to_string()
    }
}
