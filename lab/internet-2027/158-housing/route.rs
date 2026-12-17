//! Reproducible, lab-only owner route. Input is read, never modified;
//! each candidate uses its own NEW destination copy.
#[allow(dead_code)]
mod fixture;
use aiworld_core::{events::Event, housing::*, sim::Sim};
use fixture::*;
use serde_json::{Value, json};
use std::{path::Path, time::Instant};

fn snapshot(s: &Sim, a: &Actors) -> Value {
    let guest = &s.world.residents[&a.guest];
    let host = &s.world.residents[&a.owner];
    json!({"time":s.world.now.0,"guest_cash":guest.cash_minor,"district":guest.district,
        "host_owns":host.owns_home,"host_cash":host.cash_minor,"host_district":host.district,
        "retained":host.properties.iter().any(|p|p.id==a.property),
        "digest":format!("{:016x}",s.world.digest())})
}
fn issue(db: &Path, r: Request) -> Outcome {
    let out = submit(db, shared(), Some(r.actor), r, true).unwrap();
    assert!(out.accepted);
    out
}
fn main() {
    let args: Vec<_> = std::env::args().collect();
    assert_eq!(
        args.len(),
        4,
        "OLD_7_DAY_DB NEW_DB setup|control|visit|move"
    );
    let (source, db, mode) = (Path::new(&args[1]), Path::new(&args[2]), args[3].as_str());
    assert!(!db.exists() && matches!(mode, "setup" | "control" | "visit" | "move"));
    let original = open(source);
    assert_eq!(original.world.now, original.world.start.plus_days(7));
    assert!(original.world.residents.values().all(|r| !r.real));
    original.fork(db, None).unwrap();
    let mut sim = open(db);
    let a = prepare(&mut sim);
    let before = snapshot(&sim, &a);
    drop(sim);
    if mode == "setup" {
        println!("{}", json!({"actors":a,"before":before}));
        return;
    }
    let mut receipt = None;
    let f = if mode == "move" {
        lease(a.now)
    } else {
        visit(a.now)
    };
    let timer = Instant::now();
    if mode != "control" {
        for (service, name) in [(Service::Airbnb, "air"), (Service::Booking, "book")] {
            let action = Action::List {
                property: a.property,
                terms: terms(service, f.stay),
            };
            issue(
                db,
                cmd(&search(db, shared(), &f).unwrap(), a.owner, name, action),
            );
        }
        let c = search(db, shared(), &f).unwrap();
        assert_eq!(c.quotes.len(), 2);
        let first = cmd(
            &c,
            a.guest,
            "reserve",
            Action::Reserve {
                quote: c.quotes[0].clone(),
            },
        );
        let held = issue(db, first.clone());
        let after = search(db, shared(), &f).unwrap();
        assert!(after.quotes.is_empty());
        let rival = cmd(
            &after,
            a.rival,
            "race",
            Action::Reserve {
                quote: c.quotes[1].clone(),
            },
        );
        assert!(submit(db, shared(), Some(a.rival), rival, true).is_err());
        let fresh = open(db);
        assert_eq!(
            fresh.world.residents[&a.guest].cash_minor,
            before["guest_cash"].as_i64().unwrap() - c.quotes[0].total_minor
        );
        drop(fresh);
        assert_eq!(issue(db, first).event_refs, held.event_refs);
        receipt = Some(held);
    }
    let intervention_ms = timer.elapsed().as_secs_f64() * 1000.;
    let mut trace = vec![];
    let mut run_ms = 0.;
    for at in [f.dates.start, f.dates.end, a.now.plus_days(60)] {
        let mut s = open(db);
        let started = Instant::now();
        s.run_until(at).unwrap();
        run_ms += started.elapsed().as_secs_f64() * 1000.;
        let saved = snapshot(&s, &a);
        drop(s);
        let restored = snapshot(&open(db), &a);
        assert_eq!(restored, saved);
        trace.push(saved);
    }
    let final_sim = open(db);
    let mut boundary = vec![];
    for (i, (t, e)) in final_sim
        .store
        .load_events()
        .unwrap()
        .into_iter()
        .enumerate()
    {
        if let Event::HousingV1 { record } = e
            && let Record::Boundary { .. } = *record
        {
            boundary.push(json!({"seq":i+1,"minute":t.0,"record":record}));
        }
    }
    println!(
        "{}",
        json!({"mode":mode,"actors":a,"seed":original.world.seed,"before":before,
        "receipt":receipt,"boundaries":boundary,"snapshots":trace,"intervention_ms":intervention_ms,"run_ms":run_ms})
    );
}
