// Test-only synthetic host. No fixture runs in the game or user console.
use aiworld_core::{
    events::Event,
    life::{self, Booking, Change},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, GodOp, Primitive},
    pack::Pack,
    rides::{Action, Command, Entry, Platform, Quote, Route},
    sim::Sim,
    time::SimTime,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::path::Path;

pub fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
pub fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
pub fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack(), brain())
}
pub fn make(s: &Sim, actor: u32, key: &str, action: Action) -> Command {
    Command {
        stamp: s.ride_stamp().unwrap(),
        request_id: key.into(),
        actor,
        action,
    }
}
pub fn submit(s: &mut Sim, actor: u32, key: &str, action: Action) -> Result<i64> {
    let c = make(s, actor, key, action);
    Ok(s.ride_confirm(actor, c)?.event_refs[0])
}
pub fn terms(q: &Quote) -> Action {
    Action::Book {
        quote: q.clone(),
        max_minor: q.amount_minor,
    }
}
pub fn route(service: u32, now: i64) -> Route {
    Route {
        service,
        from: "podilskyi".into(),
        to: "obolonskyi".into(),
        deadline: now + 35,
    }
}
pub fn on(s: &mut Sim, actor: u32, service: u32, district: &str) -> Result<i64> {
    submit(
        s,
        actor,
        &format!("shift_{actor}"),
        Action::Duty {
            service,
            district: district.into(),
            until: s.world.now.0 + 90,
        },
    )
}
#[derive(Clone, Debug, serde::Serialize)]
pub struct Actors {
    pub owner: u32,
    pub service: u32,
    pub driver: u32,
    pub rider: u32,
    pub other: u32,
    pub route: Route,
}

pub fn prepare(s: &mut Sim, platform: Platform) -> Result<Actors> {
    let start = s.world.now;
    ensure!(start.minute_of_day() == 0, "start at midnight");
    let candidates = s
        .world
        .residents
        .values()
        .filter(|r| {
            r.city == "kyiv"
                && r.alive
                && !r.real
                && r.age(start) >= 18
                && r.away_now(start).is_none()
                && !r.deployed
                && r.jail_until.is_none_or(|until| until <= start)
        })
        .map(|r| r.id)
        .collect::<Vec<_>>();
    let &driver = candidates.first().context("Нет водителя")?;
    let &rider = candidates
        .iter()
        .find(|id| s.world.residents[id].district != s.world.residents[&driver].district)
        .context("Нет пассажира из другого района")?;
    let &other = candidates
        .iter()
        .find(|&&id| id != driver && id != rider)
        .context("Нет второго пассажира")?;
    let &owner = candidates
        .iter()
        .find(|&&id| {
            ![driver, rider, other].contains(&id)
                && !s.world.businesses.values().any(|b| b.owner == id)
        })
        .context("Нет свободного владельца сервиса")?;
    s.god(
        vec![owner],
        vec![GodOp::SetCash { uah: 100000.0 }],
        "Учебная фирма, вымышленная",
    )?;
    let service = s.world.next_business_id();
    let start_company = Primitive::StartBusiness {
        name: "Поездки в игре".into(),
        archetype: "consulting".into(),
        pitch: "Служба городских поездок в симуляции".into(),
        capital_uah: 50000.0,
    };
    ensure!(
        s.act_now(owner, "Основать сервис", vec![start_company], start)?[0].ok,
        "Фирма не открылась"
    );
    s.run_until(start.plus_minutes(420))?;
    submit(s, owner, "service", Action::Open { service, platform })?;
    on(s, driver, service, "podilskyi")?;
    let route = route(service, s.world.now.0);
    Ok(Actors {
        owner,
        service,
        driver,
        rider,
        other,
        route,
    })
}

pub fn balances(s: &Sim, a: &Actors) -> [i64; 3] {
    [
        s.world.residents[&a.rider].cash_minor,
        s.world.residents[&a.driver].cash_minor,
        s.world.businesses[&a.service].cash_minor,
    ]
}

pub fn audit(s: &Sim) -> Result<serde_json::Value> {
    let mut receipts = Vec::new();
    let mut meetings = 0;
    let mut failed = 0;
    let mut shifts = Vec::new();
    for (seq, (t, ev)) in s.store.load_events()?.iter().enumerate() {
        match ev {
            Event::RideV1 { entry } => match entry.as_ref() {
                Entry::Arrival { result } => {
                    receipts.push(json!({"seq":seq+1,"at":t.0,"result":result}))
                }
                Entry::Request { command: c } => {
                    if let Action::Duty { service, .. } = c.action {
                        shifts.push(json!({"driver":c.actor,"service":service}));
                    }
                }
            },
            Event::Effects { effects, .. } => {
                for (_, d) in effects {
                    if let Delta::Life { record } = d
                        && let Change::Calendar {
                            attended,
                            failed: missed,
                            ..
                        } = record.as_ref()
                    {
                        meetings += i32::from(*attended);
                        failed += i32::from(*missed);
                    }
                }
            }
            _ => {}
        }
    }
    Ok(
        json!({"stamp":s.ride_stamp()?,"digest":format!("{:016x}",s.world.digest()),"arrivals":receipts,"shifts":shifts,
        "attended_people":meetings,"missed_people":failed}),
    )
}

// Controlled appointment for a causal counterfactual. Persist via R6 effects so
// both calendars survive close/open and the real scheduler processes the meeting.
pub fn appointment(s: &Sim, a: &Actors, t: SimTime) -> Result<()> {
    let b = Booking {
        host: a.rider,
        guest: a.other,
        when: t,
        place: "Встреча в игре".into(),
    };
    let mut effects = Vec::new();
    for (id, other) in [(a.rider, a.other), (a.other, a.rider)] {
        effects.push((
            id,
            life::delta(Change::Calendar {
                booking: Some(b.clone()),
                other,
                note: "Договорились".into(),
                attended: false,
                failed: false,
            }),
        ));
    }
    s.store.append(
        s.world.now,
        &Event::Effects {
            id: a.rider,
            effects,
            cause: "Контрольная встреча".into(),
        },
    )?;
    Ok(())
}
