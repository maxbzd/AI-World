//! Host-level controls only, never a source of free goods or automatic
//! decisions in the game. Use only synthetic profiles on disposable copies.
use aiworld_core::{
    attention::{Command, Device, Endpoint, Intent, Reason, Reply, State, Use},
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, GodOp, Primitive, Tier},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{path::Path, time::Instant};

#[cfg(test)]
mod tests;

const WORLD: &str = "kyiv95";
const PERSON: u32 = 1;
const GUEST: u32 = 2;
const PHONE: Endpoint = Endpoint {
    owner: PERSON,
    device: Device::Phone,
};
const PC: Endpoint = Endpoint {
    owner: PERSON,
    device: Device::Computer,
};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn reopen(db: &Path) -> Result<Sim> {
    Sim::open_saved(db, pack()?, brain())
}

fn ask(sim: &Sim, actor: u32, command: Command) -> Intent {
    Intent {
        request_id: format!("95:{}:{actor}", sim.world.attention.revision()),
        world_id: WORLD.into(),
        expected_revision: sim.world.attention.revision(),
        expected_minute: sim.world.now.0,
        actor,
        command,
    }
}

fn usage(app_id: u64, endpoint: Endpoint, activity: Use, duration_minutes: u16) -> Command {
    Command::Use {
        app_id,
        endpoint,
        activity,
        duration_minutes,
    }
}
fn consent(willing: bool) -> Command {
    Command::Preference {
        willing,
        daily_minutes: 60,
    }
}

fn send(sim: &mut Sim, actor: u32, cmd: Command) -> Result<Reply> {
    let req = ask(sim, actor, cmd);
    sim.attend(WORLD, req)
}

fn provision(sim: &mut Sim) -> Result<(i64, i64)> {
    // The two users of the same computer have to be in the same city.
    let me = &sim.world.residents[&PERSON];
    sim.god(
        vec![GUEST],
        vec![GodOp::MoveCity {
            city: me.city.clone(),
            district: me.district.clone(),
        }],
        "№95: общий дом",
    )?;
    // Both branches buy through Judge, at identical times and prices.
    sim.god(
        vec![PERSON],
        vec![
            GodOp::SetAge { years: 30 },
            GodOp::SetJob {
                profession: Some("engineer".into()),
                wage_uah: 25_000.0,
            },
            GodOp::SetCash { uah: 200_000.0 },
        ],
        "№95: контрольный инженер",
    )?;
    let mut cost = 0;
    let mut minutes = 0;
    for (category, tier) in [
        ("smartphone", Tier::Budget),
        ("mobile_plan_month", Tier::Standard),
        ("laptop", Tier::Budget),
        ("internet_home_month", Tier::Standard),
    ] {
        let start = sim.world.now;
        let bought = sim.act_now(
            PERSON,
            category,
            vec![Primitive::Buy {
                category: category.into(),
                tier,
                seller: None,
            }],
            start,
        )?;
        ensure!(
            bought.len() == 1 && bought[0].ok,
            "purchase {category}: {bought:?}"
        );
        minutes += bought[0].minutes;
        cost -= bought[0].cash_delta_for(PERSON);
        sim.run_until(start.plus_minutes(bought[0].minutes))?;
    }
    Ok((cost, minutes))
}

// A and B both take the same clock steps, even when an intervention fails.
// A/B is not a claim of spontaneous use. All requests here are controlled.
fn paired(mut sim: Sim, db: &Path, enabled: bool, trace: bool) -> Result<()> {
    let start = sim.world.now;
    ensure!(start.minute_of_day() == 0, "use a midnight control copy");
    let (cost, setup_minutes) = provision(&mut sim)?;
    let timer = Instant::now();
    let mut accepted = 0;
    let mut denied = 0;
    let mut reserved = 0;
    let mut delivery = 0;
    let mut restarts = 0;
    if enabled {
        ensure!(send(&mut sim, PERSON, consent(true))?.accepted);
        ensure!(send(&mut sim, GUEST, consent(true))?.accepted);
        ensure!(
            send(
                &mut sim,
                PERSON,
                Command::Share {
                    device: Device::Computer,
                    guest: GUEST,
                    allow: true
                }
            )?
            .accepted
        );
    }
    for day in 0..8 {
        let today = start.plus_days(day);
        sim.run_until(today.plus_minutes(360))?;
        if enabled {
            let asleep = send(&mut sim, PERSON, usage(1, PHONE, Use::Open, 1))?;
            ensure!(asleep.reason == Reason::Asleep);
            let delivered = send(&mut sim, PERSON, usage(6, PHONE, Use::Delivery, 0))?;
            ensure!(delivered.reason == Reason::Delivered && delivered.cost_minutes == 0);
            delivery += 1;
        }
        let mut daily = 0;
        for (i, app_id) in [1_u64, 2, 3, 4, 5].into_iter().enumerate() {
            let at = today.plus_minutes(7 * 60 + i as i64 * 20);
            sim.run_until(at)?;
            if enabled {
                let endpoint = if i == 1 { PC } else { PHONE };
                let cmd = usage(app_id, endpoint, Use::Open, 20);
                let req = ask(&sim, PERSON, cmd);
                let actor = &sim.world.residents[&PERSON];
                let before = actor.cash_minor;
                let prev = sim.world.attention.reserved_today(PERSON, at);
                let reply = sim.attend(WORLD, req.clone())?;
                if reply.accepted {
                    ensure!(reply.reason == Reason::Reserved && reply.cost_minutes == 20);
                    accepted += 1;
                    reserved += reply.cost_minutes;
                    daily += reply.cost_minutes;
                    let duplicate = sim.attend(WORLD, req.clone())?;
                    ensure!(
                        duplicate.reason == Reason::Replayed
                            && duplicate.cost_minutes == 0
                            && duplicate.event_refs == reply.event_refs
                    );
                    let overlap = send(&mut sim, PERSON, usage(7, PC, Use::Call, 10))?;
                    ensure!(!overlap.accepted && overlap.cost_minutes == 0);
                } else {
                    ensure!(matches!(
                        reply.reason,
                        Reason::DailyLimit | Reason::Busy | Reason::Meeting
                    ));
                    denied += 1;
                }
                ensure!(sim.world.now == at && sim.world.residents[&PERSON].cash_minor == before);
                if trace && day == 0 {
                    println!(
                        "{}",
                        json!({"seed":sim.world.seed, "request":req,"reply":reply,
                        "before":{"cash_minor":before,"minutes":prev},
                        "after":{"cash_minor":sim.world.residents[&PERSON].cash_minor,
                        "minutes":sim.world.attention.reserved_today(PERSON, at),
                        "slot":sim.world.attention.last_slot(PERSON,at)}})
                    );
                }
            }
            if i == 1 && day == 0 {
                let before = (
                    sim.world.digest(),
                    sim.world.now,
                    sim.world.attention.last_slot(PERSON, at),
                    sim.world.attention.revision(),
                    sim.world.attention.reserved_today(PERSON, at),
                );
                drop(sim);
                sim = reopen(db)?;
                let after = (
                    sim.world.digest(),
                    sim.world.now,
                    sim.world.attention.last_slot(PERSON, at),
                    sim.world.attention.revision(),
                    sim.world.attention.reserved_today(PERSON, at),
                );
                ensure!(before == after, "restart changed state");
                if trace && enabled {
                    let slot = after.2.unwrap();
                    ensure!(slot.app_id == 2 && slot.state == State::Active && after.4 == 40);
                    let guest = send(&mut sim, GUEST, usage(6, PC, Use::Browse, 5))?;
                    ensure!(guest.reason == Reason::DeviceBusy, "{guest:?}");
                    println!(
                        "{}",
                        json!({"reopen":true,"minute":at.0,"slot":slot,"minutes":after.4,
                        "guest":guest,"revision":after.3})
                    );
                }
                restarts += 1;
            }
        }
        ensure!(daily <= 60);
        sim.run_until(today.plus_minutes(12 * 60))?;
        if enabled && today.weekday() < 5 {
            let shift = send(&mut sim, PERSON, usage(6, PHONE, Use::Open, 5))?;
            ensure!(shift.reason == Reason::Shift, "{shift:?}");
        }
    }
    sim.run_until(start.plus_days(8))?;
    let elapsed = timer.elapsed().as_micros();
    ensure!(!enabled || accepted >= 2);
    let event_count = sim.world.attention.revision();
    let mut meetings = 0;
    let mut ordinary_minutes = 0i64;
    let mut refused = 0;
    let mut work_days = 0;
    for (_, e) in sim.store.load_events()? {
        match e {
            Event::ActionResolved { actions, .. } => {
                ordinary_minutes += actions.iter().map(|a| a.minutes).sum::<i64>();
                refused += actions.iter().filter(|a| !a.ok).count();
            }
            Event::Effects { effects, .. } => {
                for (_, d) in effects {
                    if let Delta::Life { record } = d {
                        match *record {
                            aiworld_core::life::Change::Calendar { attended: true, .. } => {
                                meetings += 1
                            }
                            aiworld_core::life::Change::Week { days, .. } => {
                                work_days += days
                                    .iter()
                                    .filter(|(_, label)| label.starts_with("Работа"))
                                    .count()
                            }
                            _ => {}
                        }
                    }
                }
            }
            _ => {}
        }
    }
    let residents = &sim.world.residents;
    let expected = (
        sim.world.digest(),
        sim.world.now,
        sim.world.attention.last_slot(PERSON, sim.world.now),
    );
    let stats = json!({"seed":sim.world.seed,"start":start.0,"now":sim.world.now.0,"enabled":enabled,
        "total_minor":residents.values().map(|r|r.cash_minor).sum::<i64>(),
        "earned_wages":residents.values().map(|r|r.life.earned_wages).sum::<i64>(),
        "purchases_minor":cost, "setup_minutes":setup_minutes,"events":event_count,
        "elapsed_us":elapsed, "meeting_participations":meetings,
        "messages":residents.values().map(|r|r.life.messages_sent).sum::<u32>(),
        "work_days":work_days, "ordinary_minutes":ordinary_minutes, "ordinary_refused":refused,
        "reserved_minutes":reserved,"allowed":accepted,"declined":denied,"delivery":delivery,
        "reopens":restarts+1});
    drop(sim);
    let restored = reopen(db)?;
    ensure!(
        (
            restored.world.digest(),
            restored.world.now,
            restored
                .world
                .attention
                .last_slot(PERSON, restored.world.now)
        ) == expected
    );
    ensure!(restored.world.attention.revision() == event_count);
    println!("{stats}");
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(
        args.len() == 4,
        "attention95 off|on|trace|legacy NEW_DB SEED_OR_SYNTHETIC_OLD_DB"
    );
    let db = Path::new(&args[2]);
    let mode = args[1].as_str();
    ensure!(matches!(mode, "off" | "on" | "trace" | "legacy") && !db.exists());
    let sim = if mode == "legacy" {
        reopen(Path::new(&args[3]))?.fork(db, None)?;
        reopen(db)?
    } else {
        Sim::create(db, pack()?, args[3].parse()?, 24, brain())?
    };
    paired(sim, db, mode != "off", matches!(mode, "trace" | "legacy"))
}
