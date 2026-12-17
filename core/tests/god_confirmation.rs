//! No HTTP queue: race two independent Sim/SQLite connections and test
//! that a failed receipt or committed retry cannot mutate the world twice.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::{
        Sim,
        god_confirmation::{Command, Confirmation, Outcome},
    },
};
use std::{
    path::{Path, PathBuf},
    sync::Barrier,
};

struct Fixture(PathBuf);

impl Fixture {
    fn new(label: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("god196-{}-{label}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("world.db");
        Sim::create(&path, pack(), 196031, 12, brain()).unwrap();
        Self(path)
    }

    fn open(&self) -> Sim {
        Sim::open(&self.0, pack(), brain()).unwrap()
    }

    fn ignore_insert(&self, table: &str) {
        rusqlite::Connection::open(&self.0).unwrap().execute_batch(&format!(
            "CREATE TRIGGER ignore_insert BEFORE INSERT ON {table} BEGIN SELECT RAISE(IGNORE); END"
        )).unwrap();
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

fn key(sim: &Sim, n: i64) -> Confirmation {
    let (scope, revision) = sim.god_revision().unwrap();
    Confirmation {
        id: format!("{n:032x}"),
        scope,
        revision,
        minute: sim.world.now.0,
        digest: format!("{:016x}", sim.world.digest()),
    }
}

fn add() -> Command {
    Command {
        targets: Some(vec![1]),
        ops: vec![GodOp::AddCash { uah: 13.37 }],
        note: "test".into(),
        wire: 0,
    }
}

#[test]
fn two_connections_one_receipt_and_no_fresh_write_on_stale_replica() {
    let db = Fixture::new("race");
    let original = db.open();
    let before = original.world.residents[&1].cash_minor;
    let rev = key(&original, 1).revision;
    let sync = Barrier::new(2);
    let worker = || {
        let mut sim = db.open();
        let confirmation = key(&sim, 1);
        sync.wait();
        let Outcome::Done(r) = sim.confirm_god(confirmation, add()).unwrap() else {
            panic!()
        };
        if r.replayed {
            // Even a fresh key built from this connection's stale in-memory
            // view + the new DB tail must not append another payment.
            assert!(matches!(
                sim.confirm_god(key(&sim, 2), add()).unwrap(),
                Outcome::Stale
            ));
        }
        (r.seq, r.replayed)
    };
    let (a, b) = std::thread::scope(|s| {
        let first = s.spawn(worker);
        let second = worker();
        (first.join().unwrap(), second)
    });
    assert_eq!(a.0, b.0);
    assert_ne!(a.1, b.1);
    let after = db.open();
    assert_eq!(after.god_revision().unwrap().1, rev + 1);
    assert_eq!(after.world.residents[&1].cash_minor, before + 1337);
}

#[test]
fn silently_ignored_writes_are_not_success() {
    for table in ["events", "meta"] {
        let db = Fixture::new(table);
        db.ignore_insert(table);
        let mut sim = db.open();
        let before = key(&sim, 1);
        assert!(sim.confirm_god(key(&sim, 1), add()).is_err(), "{table}");
        assert_eq!(sim.god_revision().unwrap().1, before.revision);
        assert_eq!(format!("{:016x}", sim.world.digest()), before.digest);
        assert_eq!(db.open().world.digest(), sim.world.digest());
    }
}

#[test]
fn all_replays_original_group_after_state_changes_and_typed_comparison_wins() {
    let db = Fixture::new("all");
    let mut sim = db.open();
    let all = || Command {
        targets: None,
        ops: vec![
            GodOp::SetCash { uah: 123.45 },
            GodOp::Shock { percent: 10 },
            GodOp::SetStat {
                stat: "mood".into(),
                value: 75.0,
            },
        ],
        ..add()
    };
    let original = || key(&db.open(), 1);
    let used = original();
    let changed = original();
    let receipt = sim.confirm_god(original(), all()).unwrap();
    assert!(matches!(receipt, Outcome::Done(r) if !r.replayed && r.touched==12));
    assert_eq!(sim.world.residents[&1].cash_minor, 11111);
    sim.god(vec![2], vec![GodOp::Kill], "").unwrap();
    assert_eq!(sim.world.alive_ids().len(), 11);
    let mut reopened = db.open();
    let state = reopened.world.digest();
    let receipt = reopened.confirm_god(used, all()).unwrap();
    assert!(matches!(receipt, Outcome::Done(r) if r.replayed && r.touched==12));
    let mismatch = Command {
        note: "different".into(),
        ..all()
    };
    assert!(matches!(
        reopened.confirm_god(changed, mismatch).unwrap(),
        Outcome::Conflict
    ));
    assert_eq!(reopened.world.digest(), state);
}
