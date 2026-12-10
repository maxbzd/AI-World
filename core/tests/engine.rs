//! End-to-end properties the whole project depends on: determinism, resumability, forks,
//! replay without model calls, and honesty about data provenance.

use aiworld_core::mind::*;
use aiworld_core::mock::MockMind;
use aiworld_core::model::*;
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use aiworld_core::time::SimTime;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};

static N: AtomicU32 = AtomicU32::new(0);

fn tmp(label: &str) -> PathBuf {
    let p = std::env::temp_dir().join(format!("aiworld-test-{}-{}-{label}.db", std::process::id(), N.fetch_add(1, Ordering::SeqCst)));
    let _ = std::fs::remove_file(&p);
    p
}

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn d(y: i32, m: u32, day: u32) -> SimTime {
    SimTime::from_ymd(y, m, day)
}

fn run_fresh(seed: u64, n: u32, until: SimTime) -> (Sim, PathBuf) {
    let db = tmp("fresh");
    let mut sim = Sim::create(&db, pack(), seed, n, brain()).unwrap();
    sim.run_until(until).unwrap();
    (sim, db)
}

#[test]
fn same_seed_same_world_different_seed_different_world() {
    let (a, _) = run_fresh(7, 40, d(2019, 5, 1));
    let (b, _) = run_fresh(7, 40, d(2019, 5, 1));
    let (c, _) = run_fresh(8, 40, d(2019, 5, 1));
    assert_eq!(a.world.digest(), b.world.digest());
    assert_ne!(a.world.digest(), c.world.digest());
}

#[test]
fn the_world_actually_lives() {
    let (sim, _) = run_fresh(3, 60, d(2019, 7, 1));
    let counts: std::collections::HashMap<_, _> = sim.store.event_counts().unwrap().into_iter().collect();
    assert!(counts["reflected"] > 60 * 20, "residents should reflect weekly: {counts:?}");
    assert!(counts["action_resolved"] > 100);
    assert!(counts["payday"] > 100 && counts["living_costs"] > 100);
    // People meet each other: someone has built a relationship.
    assert!(sim.world.residents.values().any(|r| r.relations.values().any(|c| *c > 0.0)));
    // Something got bought, with a price carrying its provenance.
    let bought = sim.store.load_events().unwrap().into_iter().any(|(_, e)| match e {
        aiworld_core::events::Event::ActionResolved { actions, .. } => {
            actions.iter().any(|a| a.price.as_ref().is_some_and(|p| p.provenance == Provenance::Placeholder))
        }
        _ => false,
    });
    assert!(bought);
}

#[test]
fn stop_and_resume_equals_one_long_run() {
    let (whole, _) = run_fresh(11, 50, d(2019, 9, 1));

    let db = tmp("resume");
    let mut first = Sim::create(&db, pack(), 11, 50, brain()).unwrap();
    first.run_until(d(2019, 4, 15)).unwrap();
    drop(first);
    let mut second = Sim::open(&db, pack(), brain()).unwrap();
    second.run_until(d(2019, 9, 1)).unwrap();
    assert_eq!(whole.world.digest(), second.world.digest());
}

#[test]
fn fork_continues_identically_unless_reseeded() {
    let (base, db) = run_fresh(5, 50, d(2019, 3, 1));
    let same = tmp("fork-same");
    let other = tmp("fork-other");
    base.fork(&same, None).unwrap();
    base.fork(&other, Some(999)).unwrap();
    let mut base = base;
    base.run_until(d(2019, 8, 1)).unwrap();

    let mut same = Sim::open(&same, pack(), brain()).unwrap();
    same.run_until(d(2019, 8, 1)).unwrap();
    let mut other = Sim::open(&other, pack(), brain()).unwrap();
    other.run_until(d(2019, 8, 1)).unwrap();

    assert_eq!(base.world.digest(), same.world.digest(), "a fork without changes must follow the same future");
    assert_ne!(base.world.digest(), other.world.digest(), "a reseeded fork must diverge");
    let _ = db;
}

struct PanicMind;
impl Mind for PanicMind {
    fn name(&self) -> &str {
        "mock-v1" // same cache identity as the mind that recorded the calls
    }
    fn reflect(&self, _: &ReflectRequest) -> anyhow::Result<ReflectResponse> {
        panic!("the model must not be called during replay")
    }
    fn decompose(&self, _: &DecomposeRequest) -> anyhow::Result<Vec<Primitive>> {
        panic!("the model must not be called during replay")
    }
    fn social(&self, _: &SocialRequest) -> anyhow::Result<f64> {
        panic!("the model must not be called during replay")
    }
}

#[test]
fn replay_from_recorded_calls_needs_no_model() {
    let (recorded, rec_db) = run_fresh(21, 40, d(2019, 6, 1));
    assert!(recorded.store.llm_call_count().unwrap() > 0);

    let db = tmp("replay");
    let mut replay = Sim::create(&db, pack(), 21, 40, Brain::new(Box::new(PanicMind), CacheMode::Replay)).unwrap();
    replay.store.import_llm_calls(&rec_db).unwrap();
    replay.run_until(d(2019, 6, 1)).unwrap();
    assert_eq!(recorded.world.digest(), replay.world.digest());
}

#[test]
fn replay_miss_fails_cleanly_and_leaves_the_world_untouched() {
    let db = tmp("miss");
    let mut sim = Sim::create(&db, pack(), 2, 20, Brain::new(Box::new(PanicMind), CacheMode::Replay)).unwrap();
    let before = sim.world.digest();
    let err = sim.run_until(d(2019, 3, 1)).unwrap_err();
    assert!(format!("{err:#}").contains("replay miss"));
    drop(sim);
    let reopened = Sim::open(&db, pack(), brain()).unwrap();
    assert_eq!(reopened.world.digest(), before);
    assert_eq!(reopened.world.now, d(2019, 1, 1));
}

#[test]
fn a_world_refuses_to_run_on_changed_data() {
    let db = tmp("hash");
    Sim::create(&db, pack(), 1, 5, brain()).unwrap();
    let mut changed = pack();
    changed.hash ^= 1;
    let err = Sim::open(&db, changed, brain()).err().expect("must refuse");
    assert!(format!("{err:#}").contains("data changed"));
}

#[test]
fn debt_wakes_residents_and_death_happens() {
    let (sim, _) = run_fresh(9, 120, d(2020, 6, 1));
    let counts: std::collections::HashMap<_, _> = sim.store.event_counts().unwrap().into_iter().collect();
    assert!(counts.get("distress").copied().unwrap_or(0) > 0, "someone should run out of money in 17 months: {counts:?}");
    assert!(counts.get("died").copied().unwrap_or(0) > 0, "with 120 adults over 17 months someone should die: {counts:?}");
}
