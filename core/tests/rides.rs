//! These local owner interventions must also be runnable under plain cargo test.
//! Enable rides only in a single-test subprocess, never mutate the test runner's environment.
#[allow(dead_code)]
#[path = "../../lab/internet-2027/157-rides/fixture.rs"]
mod fixture;
use aiworld_core::{
    model::{Activity, GodOp, Primitive},
    rides::{Action, Platform},
    sim::Sim,
    time::SimTime,
};
use fixture::*;
use std::{
    path::PathBuf,
    sync::atomic::{AtomicUsize, Ordering},
};

fn enabled(name: &str) -> bool {
    if std::env::var("AIWORLD_RIDES").as_deref() == Ok("1") {
        return true;
    }
    let status = std::process::Command::new(std::env::current_exe().unwrap())
        .env("AIWORLD_RIDES", "1")
        .arg("--exact")
        .arg(name)
        .status()
        .unwrap();
    assert!(status.success());
    false
}

struct File(PathBuf);
impl File {
    fn new() -> Self {
        static N: AtomicUsize = AtomicUsize::new(0);
        let path = std::env::temp_dir().join(format!(
            "ride157-{}-{}.sim",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        assert!(!path.exists());
        Self(path)
    }
    fn setup() -> (Self, Sim, Actors) {
        let p = Self::new();
        let mut s = Sim::create(&p.0, pack(), 157011, 72, brain()).unwrap();
        let a = prepare(&mut s, Platform::Uber).unwrap();
        (p, s, a)
    }
    fn db(&self) -> rusqlite::Connection {
        rusqlite::Connection::open(&self.0).unwrap()
    }
}
impl Drop for File {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}

#[test]
fn dispatch_matches_nearest_even_when_id_is_larger() {
    if !enabled("dispatch_matches_nearest_even_when_id_is_larger") {
        return;
    }
    let (_p, mut s, a) = File::setup();
    let mut route = a.route.clone();
    route.from = "darnytskyi".into();
    let b = s.ride_quote(a.rider, &route).unwrap();
    assert_eq!(b.pickup - b.start, 12);
    assert!(a.other > a.driver);
    on(&mut s, a.other, a.service, &route.from).unwrap();
    let c = s.ride_quote(a.rider, &route).unwrap();
    assert_eq!(c.driver, a.other);
    assert_eq!(c.pickup - c.start, 4);
    assert_eq!(c.amount_minor, b.amount_minor);
    assert_eq!(c.traffic_minutes, 16);
    assert_eq!(c.arrival - c.start, 44);
    assert_eq!(c.arrival - c.route.deadline, 9);
    assert_eq!((c.amount_minor, c.fee_minor), (13560, 2441));
    submit(&mut s, a.other, "bye", Action::Leave).unwrap();
    assert!(submit(&mut s, a.rider, "changed", terms(&c)).is_err());
    assert_eq!(s.ride_quote(a.rider, &route).unwrap(), b);
    route.to = route.from.clone();
    let local = s.ride_quote(a.rider, &route).unwrap();
    assert!(local.amount_minor < b.amount_minor && local.traffic_minutes == 6);
    route.to = "unknown".into();
    assert!(s.ride_quote(a.rider, &route).is_err());
}

#[test]
fn stale_sim_and_different_copy_cannot_steal_slot() {
    if !enabled("stale_sim_and_different_copy_cannot_steal_slot") {
        return;
    }
    let (p, mut s, a) = File::setup();
    let mut rival = open(&p.0).unwrap();
    let fork = File::new();
    s.fork(&fork.0, None).unwrap();
    let mut copy = open(&fork.0).unwrap();
    let q = s.ride_quote(a.rider, &a.route).unwrap();
    let c = make(&s, a.rider, "book", terms(&q));
    let competing = make(
        &rival,
        a.other,
        "competing",
        terms(&rival.ride_quote(a.other, &a.route).unwrap()),
    );
    assert!(copy.ride_confirm(a.rider, c.clone()).is_err());
    assert!(s.ride_confirm(a.other, c.clone()).is_err());
    let first = s.ride_confirm(a.rider, c.clone()).unwrap();
    assert!(rival.ride_confirm(a.other, competing).is_err());
    assert!(rival.run_until(SimTime(q.arrival)).is_err());
    assert!(s.ride_quote(a.other, &a.route).is_err());
    assert_eq!(first.cost_minutes, 44);
    for id in [a.rider, a.driver] {
        let actions = s
            .act_now(
                id,
                "Личное время",
                vec![Primitive::SpendTime {
                    activity: Activity::Relax,
                    minutes: 15,
                }],
                s.world.now,
            )
            .unwrap();
        assert!(!actions[0].ok && actions[0].minutes == 0 && actions[0].note.contains("поездке"));
    }
    let before = balances(&s, &a);
    s.run_until(SimTime(q.pickup)).unwrap();
    assert!(
        submit(
            &mut s,
            a.driver,
            "late-cancel",
            Action::Cancel {
                ride: first.event_refs[0]
            }
        )
        .is_err()
    );
    drop(s);
    let mut s = open(&p.0).unwrap();
    s.run_until(SimTime(q.arrival - 1)).unwrap();
    assert_eq!(balances(&s, &a), before);
    let mut stale = open(&p.0).unwrap();
    s.run_until(SimTime(q.arrival)).unwrap();
    assert!(stale.run_until(SimTime(q.arrival)).is_err());
    let after = balances(&s, &a);
    assert_eq!(
        after,
        [before[0] - 13560, before[1] + 11119, before[2] + 2441]
    );
    assert!(!s.world.rides.busy(a.rider, s.world.now));
    drop(s);
    let mut s = open(&p.0).unwrap();
    for _ in 0..10 {
        assert_eq!(
            s.ride_confirm(a.rider, c.clone()).unwrap().event_refs,
            first.event_refs
        );
    }
    assert_eq!(balances(&s, &a), after);
    let out = audit(&s).unwrap();
    assert_eq!(out["arrivals"].as_array().unwrap().len(), 1);
    assert_eq!(out["arrivals"][0]["result"]["late_minutes"], 9);
    let mut altered = c;
    altered.action = Action::Cancel {
        ride: first.event_refs[0],
    };
    assert!(s.ride_confirm(a.rider, altered).is_err());
}

#[test]
fn decline_cancel_and_rebook_use_no_phantom_minutes_or_money() {
    if !enabled("decline_cancel_and_rebook_use_no_phantom_minutes_or_money") {
        return;
    }
    let (p, mut s, a) = File::setup();
    let q = s.ride_quote(a.rider, &a.route).unwrap();
    let before = balances(&s, &a);
    let version = s.ride_stamp().unwrap();
    let refusal = Action::Book {
        quote: q.clone(),
        max_minor: q.amount_minor - 1,
    };
    assert!(
        submit(&mut s, a.rider, "expensive", refusal)
            .unwrap_err()
            .to_string()
            .contains("лимита")
    );
    let mut tampered = q.clone();
    tampered.amount_minor = 1;
    assert!(submit(&mut s, a.rider, "fake", terms(&tampered)).is_err());
    assert_eq!(s.ride_stamp().unwrap(), version);
    let ride = submit(&mut s, a.rider, "ride", terms(&q)).unwrap();
    assert!(submit(&mut s, a.other, "bad", Action::Cancel { ride }).is_err());
    s.run_until(SimTime(q.pickup - 1)).unwrap();
    let cancel = make(&s, a.driver, "cancel", Action::Cancel { ride });
    let seq = s.ride_confirm(a.driver, cancel.clone()).unwrap().event_refs;
    assert!(!s.world.rides.busy(a.rider, s.world.now));
    assert!(s.ride_quote(a.other, &a.route).is_ok());
    assert_eq!(s.ride_confirm(a.driver, cancel).unwrap().event_refs, seq);
    s.run_until(SimTime(q.arrival)).unwrap();
    drop(s);
    let s = open(&p.0).unwrap();
    assert_eq!(balances(&s, &a), before);
    assert_eq!(audit(&s).unwrap()["arrivals"], serde_json::json!([]));
}

#[test]
fn scheduler_misses_a_real_rendezvous_only_with_trip() {
    if !enabled("scheduler_misses_a_real_rendezvous_only_with_trip") {
        return;
    }
    let (p, s, a) = File::setup();
    // First successful minute among 35..39, same people and deadline in both forks.
    let at=(35..40).map(|m|s.world.now.plus_minutes(m)).find(|&t|{
        let mut w=s.world.clone();
        w.paths.entry(a.rider).or_default().booking=Some(aiworld_core::life::Booking{host:a.rider,guest:a.other,when:t,place:"Встреча в игре".into()});
        aiworld_core::life::rendezvous(&w,a.rider,t).unwrap().iter().any(|(_,x)|
            matches!(x,aiworld_core::model::Delta::Life{record} if matches!(record.as_ref(),aiworld_core::life::Change::Calendar{attended:true,..})))
    }).unwrap();
    appointment(&s, &a, at).unwrap();
    drop(s);
    let mut s = open(&p.0).unwrap();
    let fork = File::new();
    s.fork(&fork.0, None).unwrap();
    let mut no_ride = open(&fork.0).unwrap();
    let q = s.ride_quote(a.rider, &a.route).unwrap();
    assert_eq!(q.meeting_at_risk, Some(at.0));
    submit(&mut s, a.rider, "book", terms(&q)).unwrap();
    for sim in [&mut s, &mut no_ride] {
        sim.run_until(SimTime(q.arrival)).unwrap();
    }
    let (trip, walk) = (audit(&s).unwrap(), audit(&no_ride).unwrap());
    assert_eq!(trip["missed_people"], 2);
    assert_eq!(walk["attended_people"], 2);
}

#[test]
fn abort_does_not_advance_receipt_or_pay_twice() {
    if !enabled("abort_does_not_advance_receipt_or_pay_twice") {
        return;
    }
    let (p, mut s, a) = File::setup();
    let q = s.ride_quote(a.rider, &a.route).unwrap();
    let before = balances(&s, &a);
    let c = make(&s, a.rider, "request", terms(&q));
    let conn = p.db();
    let trigger = "CREATE TRIGGER stop BEFORE INSERT ON events WHEN NEW.kind='ride_v1' BEGIN SELECT RAISE(ABORT,'blocked'); END";
    conn.execute_batch(trigger).unwrap();
    assert!(s.ride_confirm(a.rider, c.clone()).is_err());
    assert_eq!(s.ride_stamp().unwrap(), c.stamp);
    conn.execute_batch("DROP TRIGGER stop").unwrap();
    s.ride_confirm(a.rider, c).unwrap();
    conn.execute_batch(trigger).unwrap();
    assert!(s.run_until(SimTime(q.arrival)).is_err());
    drop(s);
    let mut s = open(&p.0).unwrap();
    assert_eq!(balances(&s, &a), before);
    assert_eq!(s.world.now.0, q.start);
    conn.execute_batch("DROP TRIGGER stop").unwrap();
    s.run_until(SimTime(q.arrival)).unwrap();
    assert_eq!(balances(&s, &a)[0], before[0] - q.amount_minor);
    drop(s);
    conn.execute_batch("UPDATE events SET payload=json_set(payload,'$.entry.result.fee_minor',0) WHERE json_extract(payload,'$.entry.kind')='arrival'").unwrap();
    assert!(open(&p.0).is_err());
}

#[test]
fn bankruptcy_and_move_do_not_invent_income() {
    if !enabled("bankruptcy_and_move_do_not_invent_income") {
        return;
    }
    for (op, outcome) in [
        (GodOp::SetCash { uah: 0.0 }, "unpaid"),
        (
            GodOp::MoveCity {
                city: "warsaw".into(),
                district: "centrum".into(),
            },
            "interrupted",
        ),
    ] {
        let (p, mut s, a) = File::setup();
        let q = s.ride_quote(a.rider, &a.route).unwrap();
        submit(&mut s, a.rider, "book", terms(&q)).unwrap();
        s.god(vec![a.rider], vec![op], "Контрольное вмешательство")
            .unwrap();
        let before = balances(&s, &a);
        s.run_until(SimTime(q.arrival)).unwrap();
        drop(s);
        let s = open(&p.0).unwrap();
        assert_eq!(balances(&s, &a), before);
        assert_eq!(
            audit(&s).unwrap()["arrivals"][0]["result"]["outcome"],
            outcome
        );
    }
}

#[test]
fn corrupt_envelopes_and_late_mutations_are_rejected() {
    if !enabled("corrupt_envelopes_and_late_mutations_are_rejected") {
        return;
    }
    let (p, mut s, a) = File::setup();
    let q = s.ride_quote(a.rider, &a.route).unwrap();
    let seq = submit(&mut s, a.rider, "book", terms(&q)).unwrap();
    // Compare active and bare projections, not only saved Sim (comparison view uses SavedReplay).
    let mut projected = s.world.clone();
    let before = projected.digest();
    let dup = s.store.load_events().unwrap().last().unwrap().clone();
    projected.apply(dup.0, &dup.1);
    assert_eq!(projected.digest(), before);
    let mut blocked = 0;
    for sql in [
        "UPDATE events SET subject=1 WHERE seq=(SELECT MAX(seq) FROM events)",
        "UPDATE events SET kind='effects' WHERE seq=(SELECT MAX(seq) FROM events)",
        "UPDATE events SET payload=json_set(payload,'$.entry.command.action.quote.driver',999) WHERE seq=(SELECT MAX(seq) FROM events)",
        "UPDATE events SET payload=json_set(payload,'$.entry.command.action.quote.amount_minor',1) WHERE seq=(SELECT MAX(seq) FROM events)",
        "UPDATE events SET payload=json_set(payload,'$.entry.command.action.quote.arrival',1) WHERE seq=(SELECT MAX(seq) FROM events)",
        "UPDATE events SET t=t-1 WHERE seq=(SELECT MAX(seq) FROM events)",
        "UPDATE meta SET value=CAST(value AS INTEGER)+44 WHERE key='now'",
        "DELETE FROM events WHERE seq=(SELECT MAX(seq) FROM events)",
    ] {
        let fork = File::new();
        s.fork(&fork.0, None).unwrap();
        fork.db().execute_batch(sql).unwrap();
        assert!(open(&fork.0).is_err(), "{sql}");
        blocked += 1;
    }
    assert_eq!(blocked, 8);
    s.run_until(SimTime(q.arrival)).unwrap();
    let (arrival, t, result) = s.ride_arrivals().unwrap().remove(0);
    assert!(arrival > seq && t.0 == q.arrival && result.ride == seq);
    for id in [a.rider, a.driver] {
        assert!(
            s.act_now(
                id,
                "Переиграть",
                vec![Primitive::SpendTime {
                    activity: Activity::Relax,
                    minutes: 1
                }],
                SimTime(q.start)
            )
            .is_err()
        );
    }
    assert_eq!(s.world.digest(), open(&p.0).unwrap().world.digest());
}

#[test]
fn old_action_watermark_then_clear_road_and_end_of_shift() {
    if !enabled("old_action_watermark_then_clear_road_and_end_of_shift") {
        return;
    }
    let (p, mut s, a) = File::setup();
    let activity = Primitive::SpendTime {
        activity: Activity::Relax,
        minutes: 35,
    };
    let actions = s
        .act_now(a.driver, "Отдых", vec![activity], s.world.now)
        .unwrap();
    assert!(actions[0].minutes > 0);
    drop(s);
    let mut s = open(&p.0).unwrap();
    assert!(s.ride_quote(a.rider, &a.route).is_err());
    s.run_until(s.world.now.plus_minutes(80)).unwrap();
    let short = route(a.service, s.world.now.0);
    assert!(s.ride_quote(a.rider, &short).is_err());
    let evening = SimTime(s.world.now.0 - s.world.now.minute_of_day() + 1200);
    s.run_until(evening).unwrap();
    let clear = route(a.service, s.world.now.0);
    submit(
        &mut s,
        a.driver,
        "evening",
        Action::Duty {
            service: a.service,
            district: clear.from.clone(),
            until: evening.0 + 60,
        },
    )
    .unwrap();
    // The first 20:00 is NOT free on this seed: the weekly R6 plan
    // resolves activity for resident 7 through minute 1304 (21:44).
    assert_eq!(a.rider, 7);
    assert_eq!(
        s.ride_quote(a.rider, &clear).unwrap_err().to_string(),
        "Пассажир занят"
    );
    let next = evening.plus_days(1);
    s.run_until(next).unwrap();
    let clear = route(a.service, next.0);
    submit(
        &mut s,
        a.driver,
        "evening_next_day",
        Action::Duty {
            service: a.service,
            district: clear.from.clone(),
            until: next.0 + 60,
        },
    )
    .unwrap();
    let q = s.ride_quote(a.rider, &clear).unwrap();
    assert_eq!(q.traffic_minutes, 0);
    assert_eq!(q.arrival - q.start, 28);
    assert_eq!(q.amount_minor, 12360);
    submit(&mut s, a.rider, "evening-ride", terms(&q)).unwrap();
    s.run_until(SimTime(q.arrival)).unwrap();
    assert_eq!(s.ride_arrivals().unwrap()[0].2.late_minutes, Some(0));
}

#[test]
fn arrival_changes_both_positions_not_their_homes() {
    if !enabled("arrival_changes_both_positions_not_their_homes") {
        return;
    }
    let (p, mut s, a) = File::setup();
    let mut q = s.ride_quote(a.rider, &a.route).unwrap();
    submit(&mut s, a.rider, "trip", terms(&q)).unwrap();
    let homes = [a.driver, a.rider].map(|id| s.world.residents[&id].district.clone());
    s.run_until(SimTime(q.arrival)).unwrap();
    drop(s);
    let mut s = open(&p.0).unwrap();
    let seq = s.ride_arrivals().unwrap()[0].0;
    for id in [a.driver, a.rider] {
        let last = s.world.rides.last_stop(id).unwrap();
        assert_eq!(last.source_seq, seq);
        assert_eq!(last.at_minute, q.arrival);
        assert_eq!(last.district, q.route.to);
    }
    assert_eq!(
        homes,
        [a.driver, a.rider].map(|id| s.world.residents[&id].district.clone())
    );
    q.route.deadline = q.arrival + 55;
    assert!(
        s.ride_quote(a.rider, &q.route)
            .unwrap_err()
            .to_string()
            .contains("района")
    );
    std::mem::swap(&mut q.route.from, &mut q.route.to);
    assert_eq!(
        s.ride_quote(a.rider, &q.route).unwrap().pickup,
        q.arrival + 4
    );
    submit(&mut s, a.driver, "leave", Action::Leave).unwrap();
    assert!(
        submit(
            &mut s,
            a.driver,
            "teleport",
            Action::Duty {
                service: a.service,
                district: q.route.to,
                until: q.arrival + 60
            }
        )
        .is_err()
    );
}

#[test]
fn incoming_meet_does_not_bypass_occupied_driver_or_expose_route() {
    if !enabled("incoming_meet_does_not_bypass_occupied_driver_or_expose_route") {
        return;
    }
    let (p, mut s, a) = File::setup();
    let q = s.ride_quote(a.rider, &a.route).unwrap();
    submit(&mut s, a.rider, "trip", terms(&q)).unwrap();
    drop(s);
    let mut s = open(&p.0).unwrap();
    for id in [a.rider, a.driver] {
        let action = Primitive::Meet {
            who: id,
            place: "встреча в городе".into(),
        };
        let result = s
            .act_now(a.other, "Зайти в гости", vec![action], s.world.now)
            .unwrap();
        assert!(!result[0].ok && result[0].minutes == 0 && result[0].effects.is_empty());
        assert_eq!(result[0].note, "Собеседник недоступен для встречи");
    }
    assert_eq!(s.world.rides.pending().count(), 1);
}
