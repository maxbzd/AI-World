use aiworld_core::{
    delivery::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Activity, GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::Result;
use rusqlite::Connection;
use serde_json::json;
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
    time::Instant,
};

const ID: &str = "sim.143";
const FIRST: i64 = 420;

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack(), brain())
}
fn as_actor(actor: u32) -> Access<'static> {
    Access::God {
        actor,
        world_id: ID,
    }
}
fn seed() -> u64 {
    std::env::var("DELIVERY_SEED")
        .as_deref()
        .unwrap_or("143001")
        .parse()
        .unwrap()
}

struct Dir(PathBuf);
impl Dir {
    fn new() -> Result<Self> {
        static N: AtomicUsize = AtomicUsize::new(0);
        let p = std::env::temp_dir().join(format!(
            "r6-delivery-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&p)?;
        Ok(Self(p))
    }
    fn db(&self) -> PathBuf {
        self.0.join("world.db")
    }
}
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn make(seed: u64) -> Result<(Dir, Sim)> {
    let dir = Dir::new()?;
    let mut s = Sim::create_studio(&dir.db(), pack(), seed, 16, brain())?;
    s.store.meta_set("studio", "pending")?;
    let roster = (1..=16)
        .map(|id| {
            let mut f = s.studio_random_founder(id);
            if id <= 7 {
                f.age = 26 + id;
                f.city = "kyiv".into();
                f.district = if id == 2 {
                    "shevchenkivskyi"
                } else {
                    "podilskyi"
                }
                .into();
                f.profession = None;
                f.occupation = None;
                f.wage = 0.;
                f.cash = 650000.;
                f.real = false;
            }
            f
        })
        .collect();
    let setup = serde_json::from_value(json!({"firms":[
        {"owner":1,"name":"Выдуманная мастерская","kind":"manufacturing","capital":300000},
        {"owner":5,"name":"Выдуманный сервис","kind":"consulting","capital":50000}
    ]}))?;
    s.start_scenario(roster, &format!("{:016x}", s.world.digest()), setup)?;
    s.run_until(SimTime(FIRST))?;
    Ok((dir, s))
}
fn balances(s: &Sim) -> [i64; 3] {
    [
        s.world.residents[&2].cash_minor,
        s.world.businesses[&1].cash_minor,
        s.world.businesses[&2].cash_minor,
    ]
}

// Only the external allocation is substituted. Studio, live firms, time,
// scheduling, receipt, stock effect, persistence and corruption tests are real.
struct Fixture(Manifest);
impl Source for Fixture {
    fn settled(&self, _: &World, world_id: &str, order_id: i64) -> Option<Manifest> {
        (world_id == ID && order_id == self.0.order_id).then(|| self.0.clone())
    }
    fn may_carry(&self, _: &World, _: &Manifest, actor: u32) -> bool {
        matches!(actor, 4 | 6 | 7)
    }
}
fn fixture(s: &Sim, order_id: i64, buyer: u32, method: Method, quantity: u16) -> Fixture {
    let w = &s.world;
    let b = &w.businesses[&1];
    let terms = w.delivery_offer(buyer, 1, quantity, method).unwrap();
    Fixture(Manifest {
        world_id: ID.into(),
        order_id,
        buyer,
        owner: 1,
        seller: 1,
        method,
        payment_ref: order_id + 1,
        city: b.city.clone(),
        warehouse: b.district.clone(),
        home: w.residents[&buyer].district.clone(),
        currency: "UAH".into(),
        total_minor: 12345 * i64::from(quantity) + terms.delivery_minor,
        delivery_minor: terms.delivery_minor,
        created_minute: w.now.0,
        paid_minute: w.now.0,
        ready_minute: terms.ready_minute,
        items: vec![Line {
            lot_id: order_id - 1,
            product_id: b
                .products
                .iter()
                .find(|p| {
                    s.pack.category(&p.category).is_some_and(|c| {
                        c.leaf && matches!(c.unit.as_str(), "item" | "pair" | "pack" | "set")
                    })
                })
                .expect("physical product")
                .id,
            quantity,
            price_minor: 12345,
        }],
    })
}
fn cmd(s: &Sim, actor: u32, id: i64, action: Action) -> Command {
    Command {
        world_id: ID.into(),
        order_id: id,
        actor,
        action,
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        request_id: format!("r-{}-{}-{:?}", actor, s.world.journal_revision, action),
    }
}
fn send(s: &mut Sim, source: &dyn Source, c: Command) -> Result<Outcome> {
    s.delivery_command(as_actor(c.actor), source, c)
}
fn attempt(
    s: &mut Sim,
    f: &Fixture,
    actor: u32,
    action: Action,
    expected: Reason,
) -> Result<Outcome> {
    let c = cmd(s, actor, f.0.order_id, action);
    let before = (s.world.digest(), s.world.journal_revision, balances(s));
    let out = send(s, f, c)?;
    assert_eq!(
        out.reason, expected,
        "{actor} {action:?} at {}",
        s.world.now
    );
    assert_eq!(out.amount_minor, 0);
    assert_eq!(balances(s), before.2);
    if expected == Reason::Applied {
        assert!(out.accepted);
        assert_eq!(out.event_refs, vec![before.1 + 1]);
    } else {
        assert!(!out.accepted && out.event_refs.is_empty());
        assert_eq!(before.0, s.world.digest());
        assert_eq!(before.1, s.world.journal_revision);
    }
    Ok(out)
}
fn ok(s: &mut Sim, f: &Fixture, actor: u32, action: Action) -> Result<Outcome> {
    attempt(s, f, actor, action, Reason::Applied)
}
fn view(s: &Sim, f: &Fixture) -> Result<View> {
    Ok(s.delivery_order(as_actor(f.0.buyer), f.0.order_id)?
        .unwrap())
}
fn advance(s: &mut Sim, minute: i64) -> Result<()> {
    s.run_until(SimTime(minute))?;
    Ok(())
}
fn stage(s: &Sim, f: &Fixture, stage: Stage) -> Result<()> {
    assert_eq!(view(s, f)?.stage, stage);
    Ok(())
}

#[test]
fn equipment_replay_and_one_actual_handover() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let f = fixture(&s, 29, 2, Method::LocalDelivery, 2);
    let n = s.world.residents[&2].items.len();
    ok(&mut s, &f, 2, Action::Pack)?;
    stage(&s, &f, Stage::Packing)?;
    attempt(&mut s, &f, 4, Action::Depart, Reason::TooEarly)?;
    advance(&mut s, FIRST + 9)?;
    ok(&mut s, &f, 4, Action::Depart)?;
    let run = s.delivery_trip(as_actor(4))?.unwrap();
    assert_eq!((run.eta, run.end), (479, 534));
    assert!(s.delivery_trip(as_actor(2))?.is_none());
    advance(&mut s, run.eta - 1)?;
    attempt(&mut s, &f, 2, Action::Receive, Reason::TooEarly)?;
    let mut s = open(&dir.db())?;
    assert_eq!(s.delivery_trip(as_actor(4))?, Some(run));
    advance(&mut s, run.eta)?;
    stage(&s, &f, Stage::AtDoor)?;
    let c = cmd(&s, 2, 29, Action::Receive);
    let out = send(&mut s, &f, c.clone())?;
    assert_eq!(out.reason, Reason::Applied);
    let mut copy = open(&dir.db())?;
    assert_eq!(copy.world.digest(), s.world.digest());
    let replay = send(&mut copy, &f, c.clone())?;
    assert_eq!(replay.reason, Reason::Replayed);
    assert_eq!(out.event_refs, replay.event_refs);
    let other = Command {
        action: Action::Cancel,
        ..c
    };
    assert_eq!(send(&mut copy, &f, other)?.reason, Reason::Conflict);
    attempt(&mut copy, &f, 2, Action::Receive, Reason::WrongStage)?;
    assert_eq!(copy.world.residents[&2].items.len(), n + 2);
    assert_eq!(view(&copy, &f)?.received_units, 2);
    advance(&mut copy, run.end)?;
    assert!(copy.delivery_trip(as_actor(4))?.is_none());
    Ok(())
}

#[test]
fn door_refusal_round_trip_consent_and_late_retry() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let f = fixture(&s, 28, 2, Method::LocalDelivery, 1);
    let n = s.world.residents[&2].items.len();
    ok(&mut s, &f, 2, Action::Pack)?;
    advance(&mut s, FIRST + 7)?;
    ok(&mut s, &f, 4, Action::Depart)?;
    attempt(&mut s, &f, 2, Action::Cancel, Reason::WrongStage)?;
    advance(&mut s, 477)?;
    attempt(&mut s, &f, 4, Action::NoAccess, Reason::Unavailable)?;
    ok(&mut s, &f, 2, Action::Refuse)?;
    attempt(&mut s, &f, 2, Action::Receive, Reason::Missed)?;
    assert_eq!(n, s.world.residents[&2].items.len());
    let mut s = open(&dir.db())?;
    advance(&mut s, 531)?;
    stage(&s, &f, Stage::Returning)?;
    attempt(&mut s, &f, 2, Action::Retry, Reason::WrongStage)?;
    advance(&mut s, 532)?;
    stage(&s, &f, Stage::AwaitingChoice)?;
    attempt(&mut s, &f, 4, Action::Depart, Reason::WrongStage)?;
    ok(&mut s, &f, 2, Action::Retry)?;
    ok(&mut s, &f, 4, Action::Depart)?;
    advance(&mut s, 582)?;
    ok(&mut s, &f, 2, Action::Receive)?;
    let v = view(&s, &f)?;
    assert!(v.late);
    assert_eq!((v.attempts, v.received_units), (2, 1));
    assert_eq!(n + 1, s.world.residents[&2].items.len());
    Ok(())
}

#[test]
fn unreachable_after_dispatch_and_no_silent_address_change() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let f = fixture(&s, 28, 2, Method::LocalDelivery, 1);
    ok(&mut s, &f, 2, Action::Pack)?;
    advance(&mut s, FIRST + 7)?;
    ok(&mut s, &f, 4, Action::Depart)?;
    s.god(
        vec![2],
        vec![GodOp::MoveCity {
            city: "warsaw".into(),
            district: "wola".into(),
        }],
        "Смена города",
    )?;
    advance(&mut s, 477)?;
    attempt(&mut s, &f, 2, Action::Receive, Reason::Address)?;
    ok(&mut s, &f, 4, Action::NoAccess)?;
    let mut s = open(&dir.db())?;
    advance(&mut s, 532)?;
    ok(&mut s, &f, 2, Action::Retry)?;
    attempt(&mut s, &f, 4, Action::Depart, Reason::Address)?;
    ok(&mut s, &f, 2, Action::Cancel)?;
    stage(&s, &f, Stage::Cancelled)?;
    assert_eq!(view(&s, &f)?.refund_basis_minor, f.0.total_minor);
    assert!(s.world.delivery_offer(2, 1, 1, Method::Pickup).is_none());
    Ok(())
}

#[test]
fn pickup_without_courier_and_serial_packing() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let a = fixture(&s, 24, 3, Method::Pickup, 1);
    let b = fixture(&s, 29, 2, Method::LocalDelivery, 1);
    assert_eq!(a.0.delivery_minor, 0);
    assert_eq!(b.0.delivery_minor, 5000);
    assert_eq!(
        s.world
            .delivery_offer(3, 1, 1, Method::LocalDelivery)
            .unwrap()
            .delivery_minor,
        1500
    );
    ok(&mut s, &a, 3, Action::Pack)?;
    ok(&mut s, &b, 2, Action::Pack)?;
    assert_eq!(view(&s, &b)?.ready_minute, 434);
    ok(&mut s, &b, 2, Action::Cancel)?;
    advance(&mut s, 427)?;
    attempt(&mut s, &a, 4, Action::Depart, Reason::Unavailable)?;
    let reply = ok(&mut s, &a, 3, Action::Depart)?;
    assert_eq!(reply.cost_minutes, 35);
    assert!(s.delivery_trip(as_actor(4))?.is_none());
    let mut s = open(&dir.db())?;
    advance(&mut s, 442)?;
    ok(&mut s, &a, 3, Action::Receive)?;
    assert_eq!(view(&s, &a)?.received_units, 1);
    assert_eq!(view(&s, &b)?.received_units, 0);
    attempt(&mut s, &b, 4, Action::Depart, Reason::WrongStage)?;
    Ok(())
}

#[test]
fn single_worker_no_overlapping_trip_even_when_customer_has_goods() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let a = fixture(&s, 24, 3, Method::LocalDelivery, 1);
    let b = fixture(&s, 29, 2, Method::LocalDelivery, 1);
    ok(&mut s, &a, 3, Action::Pack)?;
    ok(&mut s, &b, 2, Action::Pack)?;
    advance(&mut s, 434)?;
    ok(&mut s, &a, 4, Action::Depart)?;
    attempt(&mut s, &b, 4, Action::Depart, Reason::Busy)?;
    assert!(
        s.act_now(
            4,
            "Сон",
            vec![Primitive::SpendTime {
                activity: Activity::Sleep,
                minutes: 60
            }],
            s.world.now
        )
        .is_err()
    );
    advance(&mut s, 449)?;
    ok(&mut s, &a, 3, Action::Receive)?;
    let mut s = open(&dir.db())?;
    advance(&mut s, 468)?;
    attempt(&mut s, &b, 4, Action::Depart, Reason::Busy)?;
    advance(&mut s, 469)?;
    ok(&mut s, &b, 4, Action::Depart)?;
    Ok(())
}

#[test]
fn an_employee_a_queued_action_and_a_meeting_are_not_free() -> Result<()> {
    let (_dir, mut s) = make(seed())?;
    let f = fixture(&s, 28, 2, Method::LocalDelivery, 1);
    ok(&mut s, &f, 2, Action::Pack)?;
    s.god(
        vec![4],
        vec![GodOp::SetJob {
            profession: Some("employee".into()),
            wage_uah: 18000.,
        }],
        "Работа",
    )?;
    advance(&mut s, 500)?;
    // Shift starts at 09:00: even a departure at 08:20 would overlap it.
    attempt(&mut s, &f, 4, Action::Depart, Reason::Busy)?;
    let act = s.act_now(
        6,
        "Сон",
        vec![Primitive::SpendTime {
            activity: Activity::Sleep,
            minutes: 60,
        }],
        s.world.now,
    )?;
    assert!(act.iter().any(|x| x.ok));
    attempt(&mut s, &f, 6, Action::Depart, Reason::Busy)?;
    // Narrow fixture for an already confirmed appointment in life::Path.
    s.world.paths.entry(7).or_default().booking = Some(aiworld_core::life::Booking {
        host: 7,
        guest: 6,
        when: SimTime(554),
        place: "Встреча".into(),
    });
    attempt(&mut s, &f, 7, Action::Depart, Reason::Busy)?;
    Ok(())
}

#[test]
fn stale_writer_fails_and_original_key_recovers_after_restart() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let mut stale = open(&dir.db())?;
    let f = fixture(&s, 29, 2, Method::LocalDelivery, 1);
    let c = cmd(&s, 2, 29, Action::Pack);
    let out = send(&mut s, &f, c.clone())?;
    assert_eq!(out.reason, Reason::Applied);
    assert_eq!(send(&mut stale, &f, c.clone())?.reason, Reason::Stale);
    assert!(stale.delivery_order(as_actor(2), 29).is_err());
    let mut fresh = open(&dir.db())?;
    assert_eq!(send(&mut fresh, &f, c)?.event_refs, out.event_refs);
    attempt(&mut fresh, &f, 2, Action::Pack, Reason::Conflict)?;
    Ok(())
}

#[test]
fn failed_commit_no_partial_effect_and_damaged_receipt_is_rejected() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let f = fixture(&s, 28, 2, Method::LocalDelivery, 1);
    ok(&mut s, &f, 2, Action::Pack)?;
    advance(&mut s, 427)?;
    ok(&mut s, &f, 4, Action::Depart)?;
    advance(&mut s, 477)?;
    let db = Connection::open(dir.db())?;
    db.execute_batch(
        "CREATE TRIGGER abort_delivery BEFORE INSERT ON meta WHEN NEW.key='delivery.v1.seal'
        BEGIN SELECT RAISE(ABORT,'simulated interruption'); END;",
    )?;
    let before = s.world.digest();
    let c = cmd(&s, 2, 28, Action::Receive);
    assert!(send(&mut s, &f, c.clone()).is_err());
    assert_eq!(s.world.digest(), before);
    assert_eq!(open(&dir.db())?.world.digest(), before);
    db.execute_batch("DROP TRIGGER abort_delivery")?;
    let out = send(&mut s, &f, c)?;
    assert_eq!(out.reason, Reason::Applied);
    let seq = out.event_refs[0];
    assert_eq!(
        db.execute("UPDATE events SET kind='god' WHERE seq=?", [seq])?,
        1
    );
    assert!(open(&dir.db()).is_err());
    assert_eq!(db.execute("UPDATE events SET kind='delivery',payload=json_set(payload,'$.record.command.action','refuse') WHERE seq=?",[seq])?,1);
    assert!(open(&dir.db()).is_err());
    assert!(Sim::open(&dir.db(), pack(), brain()).is_err());
    Ok(())
}

#[test]
fn deny_foreign_world_inactive_invalid_and_unauthorized_access() -> Result<()> {
    let (_dir, mut s) = make(seed())?;
    let mut f = fixture(&s, 28, 2, Method::LocalDelivery, 1);
    for access in [
        Access::Off,
        Access::Observe,
        as_actor(3),
        Access::God {
            world_id: "other",
            actor: 2,
        },
    ] {
        let c = cmd(&s, 2, 28, Action::Pack);
        assert!(!s.delivery_command(access, &f, c)?.accepted)
    }
    f.0.total_minor += 1;
    attempt(&mut s, &f, 2, Action::Pack, Reason::Invalid)?;
    f.0.total_minor -= 1;
    f.0.items.push(f.0.items[0].clone());
    f.0.total_minor += 12345;
    attempt(&mut s, &f, 2, Action::Pack, Reason::Invalid)?;
    f.0.items.pop();
    f.0.total_minor -= 12345;
    ok(&mut s, &f, 2, Action::Pack)?;
    advance(&mut s, 427)?;
    attempt(&mut s, &f, 3, Action::Depart, Reason::Unavailable)?;
    attempt(&mut s, &f, 2, Action::Depart, Reason::Unavailable)?;
    for access in [
        Access::Off,
        Access::Observe,
        as_actor(3),
        Access::God {
            world_id: "other",
            actor: 2,
        },
    ] {
        assert!(s.delivery_order(access, 28)?.is_none())
    }
    f.0.payment_ref += 1;
    attempt(&mut s, &f, 4, Action::Depart, Reason::Unavailable)?;
    f.0.payment_ref -= 1;
    ok(&mut s, &f, 4, Action::Depart)?;
    assert!(s.delivery_order(as_actor(4), 28)?.is_none());
    assert!(s.delivery_trip(as_actor(2))?.is_none());
    Ok(())
}

#[test]
fn exact_window_boundary_missed_and_cancel_before_departure() -> Result<()> {
    let (_dir, mut s) = make(seed())?;
    let f = fixture(&s, 28, 2, Method::LocalDelivery, 1);
    ok(&mut s, &f, 2, Action::Pack)?;
    advance(&mut s, 427)?;
    ok(&mut s, &f, 4, Action::Depart)?;
    advance(&mut s, 482)?;
    attempt(&mut s, &f, 2, Action::Receive, Reason::Missed)?;
    advance(&mut s, 532)?;
    stage(&s, &f, Stage::AwaitingChoice)?;
    ok(&mut s, &f, 2, Action::Cancel)?;
    assert_eq!(view(&s, &f)?.received_units, 0);
    Ok(())
}

#[test]
fn controls_identical_repeat_and_legacy_copy() -> Result<()> {
    let seed = seed();
    let (dir, mut a) = make(seed)?;
    let (_db, mut b) = make(seed)?;
    let (_new, mut c) = make(seed)?;
    assert_eq!(a.world.digest(), b.world.digest());
    let begin = Instant::now();
    for t in [427, 477, 10080] {
        advance(&mut a, t)?;
    }
    let off = begin.elapsed().as_micros();
    advance(&mut b, 10080)?;
    assert_eq!(a.world.digest(), b.world.digest());
    assert_eq!(a.world.digest(), open(&dir.db())?.world.digest());
    let f = fixture(&c, 28, 2, Method::LocalDelivery, 1);
    let now = Instant::now();
    for (who, action, until) in [
        (2, Action::Pack, 427),
        (4, Action::Depart, 477),
        (2, Action::Receive, 10080),
    ] {
        let command = cmd(&c, who, 28, action);
        assert_eq!(send(&mut c, &f, command)?.reason, Reason::Applied);
        advance(&mut c, until)?;
    }
    let on = now.elapsed().as_micros();
    let after = open(&_new.db())?;
    assert_eq!(after.world.digest(), c.world.digest());
    assert_eq!(view(&after, &f)?.received_units, 1);
    assert_ne!(a.world.digest(), after.world.digest());
    let copy = if let Some(db) = std::env::var_os("DELIVERY_LEGACY") {
        let copy = Dir::new()?;
        std::fs::copy(db, copy.db())?;
        let mut old = open(&copy.db())?;
        assert_eq!(old.world.seed, seed);
        assert_eq!(old.world.now.0, 10080);
        advance(&mut old, 11520)?;
        assert_eq!(old.world.digest(), open(&copy.db())?.world.digest());
        true
    } else {
        false
    };
    println!(
        "SERIES {}",
        json!({"seed":seed,"off_us":off,"on_us":on,"off_seq":a.world.journal_revision,
        "on_seq":c.world.journal_revision,"legacy_reopen":copy,
        "off_digest":format!("{:016x}",a.world.digest()),"on_digest":format!("{:016x}",c.world.digest())})
    );
    Ok(())
}

#[test]
fn cancellation_before_packing_after_move_does_not_consume_capacity() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let f = fixture(&s, 25, 2, Method::LocalDelivery, 1);
    s.god(
        vec![2],
        vec![GodOp::MoveCity {
            city: "warsaw".into(),
            district: "wola".into(),
        }],
        "После расчёта",
    )?;
    attempt(&mut s, &f, 2, Action::Pack, Reason::Address)?;
    ok(&mut s, &f, 2, Action::Cancel)?;
    let mut s = open(&dir.db())?;
    stage(&s, &f, Stage::Cancelled)?;
    assert_eq!(view(&s, &f)?.received_units, 0);
    let other = fixture(&s, 30, 3, Method::Pickup, 2);
    assert_eq!(other.0.ready_minute, 429);
    ok(&mut s, &other, 3, Action::Pack)?;
    assert_eq!(
        s.world
            .delivery_offer(3, 1, 1, Method::Pickup)
            .unwrap()
            .ready_minute,
        436
    );
    ok(&mut s, &other, 3, Action::Cancel)?;
    assert_eq!(
        s.world
            .delivery_offer(3, 1, 1, Method::Pickup)
            .unwrap()
            .ready_minute,
        427
    );
    Ok(())
}

#[test]
fn two_couriers_one_customer_consents_to_one_handover_per_minute() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let a = fixture(&s, 25, 2, Method::LocalDelivery, 1);
    let b = fixture(&s, 30, 2, Method::LocalDelivery, 1);
    ok(&mut s, &a, 2, Action::Pack)?;
    ok(&mut s, &b, 2, Action::Pack)?;
    advance(&mut s, 434)?;
    ok(&mut s, &a, 4, Action::Depart)?;
    ok(&mut s, &b, 6, Action::Depart)?;
    advance(&mut s, 484)?;
    assert_eq!(ok(&mut s, &a, 2, Action::Receive)?.cost_minutes, 1);
    let mut s = open(&dir.db())?;
    attempt(&mut s, &b, 2, Action::Receive, Reason::Busy)?;
    advance(&mut s, 485)?;
    ok(&mut s, &b, 2, Action::Receive)?;
    Ok(())
}

#[test]
fn three_missed_windows_never_turn_into_implicit_delivery() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let f = fixture(&s, 25, 3, Method::LocalDelivery, 1);
    ok(&mut s, &f, 3, Action::Pack)?;
    advance(&mut s, 427)?;
    for n in 1..=3 {
        ok(&mut s, &f, 4, Action::Depart)?;
        advance(&mut s, 427 + 35 * n)?;
        stage(&s, &f, Stage::AwaitingChoice)?;
        if n < 3 {
            ok(&mut s, &f, 3, Action::Retry)?;
        }
    }
    let mut s = open(&dir.db())?;
    attempt(&mut s, &f, 3, Action::Retry, Reason::Limit)?;
    ok(&mut s, &f, 3, Action::Cancel)?;
    assert_eq!(view(&s, &f)?.received_units, 0);
    Ok(())
}

#[test]
fn message_wake_during_trip_is_deferred_in_the_real_queue() -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let f = fixture(&s, 27, 2, Method::LocalDelivery, 1);
    ok(&mut s, &f, 2, Action::Pack)?;
    advance(&mut s, 427)?;
    ok(&mut s, &f, 4, Action::Depart)?;
    s.god(
        vec![4],
        vec![GodOp::Whisper {
            text: "Тестовый вопрос".into(),
        }],
        "Сообщение во время рейса",
    )?;
    assert_eq!(s.world.residents[&4].wake_at, Some(SimTime(532)));
    let mut copy = open(&dir.db())?;
    let old = copy.world.residents[&4].life.reflections;
    advance(&mut copy, 531)?;
    assert_eq!(copy.world.residents[&4].life.reflections, old);
    advance(&mut copy, 532)?;
    assert!(copy.world.residents[&4].life.reflections > old);
    advance(&mut s, 532)?;
    assert_eq!(copy.world.digest(), s.world.digest());
    Ok(())
}
