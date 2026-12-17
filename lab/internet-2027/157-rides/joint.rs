//! Disposable #95 + #142 + #156 contract test, not linked in a standalone build.
#[allow(dead_code)]
mod fixture;
use aiworld_core::{
    attention::{Command as TimeAction, Intent, Mode, Reason},
    maps::{self, Action as MapAction, Listing, Request},
    payments::{Account, Admission, Basis, Command as Payment, Operation, Preview, Terms},
    rides::Platform,
    sim::Sim,
    time::SimTime,
};
use anyhow::Result;
use fixture::*;
use serde_json::{Value, json};
use std::path::Path;

fn point(s: &Sim, id: u32) -> Value {
    let stamp = s.ride_stamp().unwrap();
    let card = maps::snapshot(s, &stamp.world_id, "kyiv").unwrap();
    card["points"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["business"] == id)
        .unwrap()
        .clone()
}
fn update(s: &mut Sim, a: &Actors, area: &str, key: &str) -> Result<i64> {
    let stamp = s.ride_stamp()?;
    let command = Request {
        world_id: stamp.world_id.clone(),
        request_id: key.into(),
        expected_revision: stamp.expected_revision,
        expected_minute: stamp.now_minute,
        business: a.service,
        version: point(s, a.service)["version"].as_i64().unwrap(),
        actor: a.owner,
        action: MapAction::Publish {
            listing: Listing {
                district: area.into(),
                hours: None,
            },
        },
    };
    let answer = maps::execute(s, &stamp.world_id, command.clone())?;
    assert_eq!(
        maps::execute(s, &stamp.world_id, command)?["event_refs"],
        answer["event_refs"]
    );
    Ok(answer["event_refs"][0].as_i64().unwrap())
}

fn journey(s: &mut Sim, id: u32, mode: Mode, duration_minutes: u16, tag: &str) -> Result<Intent> {
    let stamp = s.ride_stamp()?;
    let c = Intent {
        world_id: stamp.world_id.clone(),
        request_id: tag.into(),
        actor: id,
        expected_revision: stamp.expected_revision,
        expected_minute: stamp.now_minute,
        command: TimeAction::Journey {
            start_minute: stamp.now_minute,
            duration_minutes,
            mode,
        },
    };
    let result = s.attend(&stamp.world_id, c.clone())?;
    assert!(result.accepted && result.amount_minor == 0);
    assert_eq!(
        s.attend(&stamp.world_id, c.clone())?.event_refs,
        result.event_refs
    );
    Ok(c)
}

fn occupied(s: &Sim, c: &Intent) -> bool {
    let mut next = c.clone();
    next.expected_revision = s.world.attention.revision();
    next.expected_minute = s.world.now.0;
    next.request_id.push_str("-next");
    next.command = TimeAction::Journey {
        start_minute: s.world.now.0,
        duration_minutes: 1,
        mode: Mode::Driver,
    };
    match s.world.attention_check(&c.world_id, &next) {
        Err(Reason::Busy) => true,
        Ok(()) => false,
        x => panic!("unexpected response {x:?}"),
    }
}

fn main() -> Result<()> {
    let root = std::path::PathBuf::from(std::env::args().nth(1).expect("empty working directory"));
    std::fs::create_dir(&root)?;
    for seed in [157031, 157032, 157033, 157034] {
        scenario(seed, &root)?;
    }
    Ok(())
}

fn scenario(seed: u64, root: &Path) -> Result<()> {
    let path = root.join(format!("{seed}.sim"));
    let mut s = Sim::create(&path, pack(), seed, 72, brain())?;
    let a = prepare(
        &mut s,
        if seed % 2 == 0 {
            Platform::Bolt
        } else {
            Platform::Uber
        },
    )?;
    let initial = point(&s, a.service);
    let area = if initial["district"] == "obolonskyi" {
        "darnytskyi"
    } else {
        "obolonskyi"
    };
    let map_seq = update(&mut s, &a, area, "map")?;
    let mut route = a.route.clone();
    let listing = point(&s, a.service);
    route.to = listing["district"].as_str().unwrap().into();
    assert_eq!(listing["source_seq"], map_seq);
    let stale = make(
        &s,
        a.rider,
        "obsolete",
        terms(&s.ride_quote(a.rider, &route)?),
    );
    let changed = update(&mut s, &a, "pecherskyi", "move")?;
    assert!(s.ride_confirm(a.rider, stale).is_err());
    let listing = point(&s, a.service);
    assert_eq!(listing["source_seq"], changed);
    route.to = listing["district"].as_str().unwrap().into();
    let q = s.ride_quote(a.rider, &route)?;
    assert_eq!(q.route.to, "pecherskyi");
    let before = balances(&s, &a);
    // One fork uses #157 settlement. A second fork is the same financial
    // experiment with #142 as the sole payer. Never stack these two charges.
    let alt = root.join(format!("{seed}.settlement"));
    s.fork(&alt, None)?;
    let ride = submit(&mut s, a.rider, "trip", terms(&q))?;
    let mut journeys = Vec::new();
    for (who, mode, key) in [
        (a.rider, Mode::Passenger, "passenger"),
        (a.driver, Mode::Driver, "driver"),
    ] {
        journeys.push(journey(
            &mut s,
            who,
            mode,
            (q.arrival - q.start) as u16,
            key,
        )?);
    }
    drop(s);
    let mut s = open(&path)?;
    s.run_until(SimTime(q.arrival - 1))?;
    for c in &journeys {
        assert!(occupied(&s, c));
    }
    assert_eq!(balances(&s, &a), before);
    let live = s.ride_stamp()?;
    let terms_live = Terms {
        payer: Account::Resident(a.rider),
        recipient: Account::Resident(a.driver),
        service: a.service,
        currency: q.currency.clone(),
        amount_minor: q.amount_minor,
        fee_minor: q.fee_minor,
        basis_ref: Basis {
            world_id: live.world_id.clone(),
            kind: "ride".into(),
            id: ride,
            version: 1,
        },
    };
    let admission_live = Admission {
        active_world: &live.world_id,
        actor: a.rider,
        terms: &terms_live,
        operation: Operation::Pay,
        allowed: true,
        available: true,
    };
    let request_live = Payment {
        world_id: live.world_id.clone(),
        request_id: "preview".into(),
        actor: a.rider,
        expected_revision: live.expected_revision,
        expected_minute: live.now_minute,
        kind: Operation::Pay,
        terms: terms_live.clone(),
    };
    assert!(matches!(
        s.preview_payment(&admission_live, &request_live)?,
        Preview::Ready { .. }
    ));
    assert_eq!(balances(&s, &a), before);
    s.run_until(SimTime(q.arrival))?;
    for c in &journeys {
        assert!(!occupied(&s, c));
    }
    let paid = balances(&s, &a);
    assert_eq!(
        paid,
        [
            before[0] - q.amount_minor,
            before[1] + q.amount_minor - q.fee_minor,
            before[2] + q.fee_minor
        ]
    );
    drop(s);
    let s = open(&path)?;
    assert_eq!(balances(&s, &a), paid);
    assert_eq!(s.ride_arrivals()?[0].2.ride, ride);

    let mut counter = open(&alt)?;
    counter.run_until(SimTime(q.arrival))?;
    let stamp = counter.ride_stamp()?;
    let terms = Terms {
        payer: Account::Resident(a.rider),
        recipient: Account::Resident(a.driver),
        service: a.service,
        currency: q.currency,
        amount_minor: q.amount_minor,
        fee_minor: q.fee_minor,
        basis_ref: Basis {
            world_id: stamp.world_id.clone(),
            kind: "ride".into(),
            id: ride,
            version: 1,
        },
    };
    let request = Payment {
        world_id: stamp.world_id.clone(),
        request_id: "counterfactual".into(),
        actor: a.rider,
        expected_revision: stamp.expected_revision,
        expected_minute: stamp.now_minute,
        kind: Operation::Pay,
        terms: terms.clone(),
    };
    let admission = Admission {
        active_world: &stamp.world_id,
        actor: a.rider,
        terms: &terms,
        operation: Operation::Pay,
        allowed: true,
        available: true,
    };
    assert!(matches!(
        counter.preview_payment(&admission, &request)?,
        Preview::Ready { .. }
    ));
    let result = counter.confirm_payment(&admission, request.clone())?;
    assert!(result.accepted && result.cost_minutes == 0);
    drop(counter);
    let mut counter = open(&alt)?;
    let retry = counter.confirm_payment(&admission, request)?;
    assert!(retry.accepted && result.event_refs == retry.event_refs);
    assert_eq!(balances(&counter, &a), paid);
    println!(
        "{}",
        json!({"seed":seed,"map_before":map_seq,"map_changed":changed,"ride":ride,
        "locked_until":q.arrival,"r6_payment":s.ride_arrivals()?[0],"other_fork_payment_seq":result.event_refs,
        "before":before,"after_both":paid})
    );
    Ok(())
}
