//! Properties of opening temporary SQLite histories, independent of benchmark timing.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    store::Store,
    time::SimTime,
    world::World,
};
use rusqlite::Connection;
use std::path::{Path, PathBuf};

struct Fixture(PathBuf);

impl Fixture {
    fn new(label: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("scale22-{}-{label}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        Fixture(dir.join("world.db"))
    }

    fn open(&self) -> anyhow::Result<Sim> {
        Sim::open(&self.0, pack(), brain())
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(self.0.parent().unwrap());
    }
}

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

#[test]
fn empty_store_and_non_monotone_times_preserve_sequence_order() {
    let f = Fixture::new("order");
    {
        let db = Store::create(&f.0).unwrap();
        assert!(db.load_events().unwrap().is_empty());
        db.begin().unwrap();
        for seed in 1..=1025 {
            db.append(SimTime(1025 - seed as i64), &Event::Reseeded { seed })
                .unwrap();
        }
        db.meta_set("now", "3141").unwrap();
        db.commit().unwrap();
    }
    let sim = f.open().unwrap();
    let log = sim.store.load_events().unwrap();
    assert_eq!(log.len(), 1025);
    for (i, (t, ev)) in log.iter().enumerate() {
        assert_eq!(t.0, 1024 - i as i64);
        assert!(matches!(ev, Event::Reseeded {seed} if *seed == i as u64 + 1));
    }
    assert_eq!((sim.world.seed, sim.world.now.0), (1025, 3141));
}

#[test]
fn corrupt_tail_never_returns_a_partial_world_or_rewrites_the_log() {
    let f = Fixture::new("corrupt");
    let digest = Sim::create(&f.0, pack(), 3, 5, brain())
        .unwrap()
        .world
        .digest();
    let conn = Connection::open(&f.0).unwrap();
    let original: String = conn
        .query_row("SELECT payload FROM events WHERE seq=6", [], |r| r.get(0))
        .unwrap();
    for bad in ["'{'", "CAST(X'FF' AS TEXT)", "X'FF'"] {
        conn.execute(&format!("UPDATE events SET payload={bad} WHERE seq=6"), [])
            .unwrap();
        for _ in 0..2 {
            let err = f.open().err().expect("must reject the entire save");
            if bad == "'{'" {
                assert!(err.to_string().contains("corrupt event payload"));
            }
            assert!(Store::open(&f.0).unwrap().load_events().is_err());
        }
        assert_eq!(
            conn.execute("UPDATE events SET payload=?1 WHERE seq=6", [&original])
                .unwrap(),
            1
        );
        assert_eq!(f.open().unwrap().world.digest(), digest);
    }
}

#[test]
fn early_pack_rejection_releases_the_read_cursor() {
    let f = Fixture::new("pack");
    let sim = Sim::create(&f.0, pack(), 17, 7, brain()).unwrap();
    let hash = sim.world.digest();
    drop(sim);
    let mut different = pack();
    different.hash ^= 1;
    let err = Sim::open(&f.0, different, brain())
        .err()
        .expect("pack mismatch accepted");
    assert!(err.to_string().contains("data changed"));
    assert_eq!(f.open().unwrap().world.digest(), hash);
}

#[test]
fn reopening_and_continuing_matches_never_closed_including_all_actions() {
    let f = Fixture::new("continuous");
    let fork = Fixture::new("resumed");
    let mut live = Sim::create(&f.0, pack(), 22105, 14, brain()).unwrap();
    live.run_until(live.world.now.plus_days(35)).unwrap();
    live.fork(&fork.0, None).unwrap();
    let mut resumed = fork.open().unwrap();
    let mut eager = World::default();
    for (t, event) in resumed.store.load_events().unwrap() {
        eager.apply(t, &event);
    }
    assert_eq!(live.world.digest(), eager.digest());
    assert_eq!(live.world.digest(), resumed.world.digest());
    assert_eq!(live.world.now, resumed.world.now);
    let end = live.world.now.plus_days(14);
    live.run_until(end).unwrap();
    resumed.run_until(end).unwrap();
    assert_eq!(live.world.digest(), resumed.world.digest());
    let bytes = |sim: &Sim| serde_json::to_vec(&sim.store.load_events().unwrap()).unwrap();
    assert!(
        bytes(&live) == bytes(&resumed),
        "different event order or payload"
    );
}
