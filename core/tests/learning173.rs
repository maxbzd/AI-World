use aiworld_core::{
    learning::{Op, game},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use rusqlite::Connection;
use std::{
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};
static SERIAL: AtomicU64 = AtomicU64::new(0);
struct Lab {
    dir: PathBuf,
    db: PathBuf,
    pack: PathBuf,
    key: String,
    a: u32,
    b: u32,
    z: u32,
}
impl Drop for Lab {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}
impl Lab {
    fn new() -> Self {
        let dir = std::env::temp_dir().join(format!(
            "r6-learning173-{}-{}",
            std::process::id(),
            SERIAL.fetch_add(1, Ordering::SeqCst)
        ));
        std::fs::create_dir(&dir).unwrap();
        let db = dir.join("world.db");
        let pack = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        let sim = Sim::create(&db, Pack::load(&pack).unwrap(), 173001, 16, brain()).unwrap();
        let ids = sim
            .world
            .residents
            .values()
            .filter(|r| r.age(sim.world.now) >= 19 && r.cash_minor >= 20000)
            .map(|r| r.id)
            .collect::<Vec<_>>();
        drop(sim);
        assert!(game::status(&db).unwrap().0.is_none());
        let key = game::enable(&db, &pack).unwrap().0;
        Self {
            dir,
            db,
            pack,
            key,
            a: ids[0],
            b: ids[1],
            z: ids[2],
        }
    }
    fn act(&self, n: u32, id: &str, op: Op) -> anyhow::Result<aiworld_core::learning::Receipt> {
        let (ticket, rev, t) = game::status(&self.db)?;
        game::execute(
            &self.db,
            &self.pack,
            &ticket.unwrap_or_default(),
            rev,
            t,
            n,
            id,
            op,
        )
    }
    fn course(&self) -> i64 {
        let origin = self
            .act(
                self.b,
                "intro",
                Op::Introduce {
                    learner: self.a,
                    sourced: true,
                },
            )
            .unwrap()
            .seq;
        self.act(
            self.a,
            "enroll",
            Op::Enroll {
                origin,
                peer: self.b,
                sourced: true,
            },
        )
        .unwrap()
        .seq
    }
    fn day(&self, d: i64) {
        let mut sim = Sim::open_saved(&self.db, Pack::load(&self.pack).unwrap(), brain()).unwrap();
        sim.run_until(SimTime(1440 * d)).unwrap();
    }
    fn view(&self, n: u32) -> anyhow::Result<Vec<serde_json::Value>> {
        game::view(&self.db, &self.pack, &self.key, n)
    }
    fn tip(&self) -> i64 {
        game::status(&self.db).unwrap().1
    }
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
#[test]
fn replay_conflict_clock_and_insufficient_rights() {
    let l = Lab::new();
    let course = l.course();
    let before = l.tip();
    let old = l
        .act(
            l.a,
            "enroll",
            Op::Enroll {
                origin: course - 2,
                peer: l.b,
                sourced: true,
            },
        )
        .unwrap();
    assert_eq!(old.seq, course);
    assert!(
        l.act(
            l.a,
            "enroll",
            Op::Enroll {
                origin: course - 2,
                peer: l.b,
                sourced: false
            }
        )
        .is_err()
    );
    let attempt = Op::Try {
        lesson: course,
        case: 4,
        seen: None,
    };
    for actor in [l.a, l.b, l.z] {
        assert!(l.act(actor, "wrong", attempt.clone()).is_err())
    }
    assert!(l.view(l.z).unwrap().is_empty());
    assert!(
        game::execute(
            &l.db,
            &l.pack,
            &l.key,
            before,
            1,
            l.b,
            "early",
            Op::Counter {
                lesson: course,
                case: 4
            }
        )
        .is_err()
    );
    assert_eq!(l.tip(), before);
}
#[test]
fn ordinary_actor_receipt_is_only_created_with_real_practice() {
    let l = Lab::new();
    let course = l.course();
    l.day(1);
    let r = l
        .act(
            l.a,
            "try",
            Op::Try {
                lesson: course,
                case: 4,
                seen: None,
            },
        )
        .unwrap();
    assert!(r.attempt.unwrap().accepts);
    let before = l.tip();
    assert!(
        l.act(
            l.z,
            "no",
            Op::Counter {
                lesson: course,
                case: 2
            }
        )
        .is_err()
    );
    assert!(
        l.act(
            l.b,
            "no",
            Op::Counter {
                lesson: course,
                case: 6
            }
        )
        .is_err()
    );
    assert_eq!(before, l.tip());
    let fix = l
        .act(
            l.b,
            "errata",
            Op::Counter {
                lesson: course,
                case: 2,
            },
        )
        .unwrap();
    assert_eq!(l.view(l.a).unwrap().last().unwrap()["shared"], fix.seq);
    let view = l.view(l.b).unwrap();
    assert!(
        view.iter()
            .filter(|x| x["shared"] == r.seq)
            .all(|x| x.get("attempt").is_none() && x.get("operation").is_none())
    );
}
#[test]
fn wrong_world_same_seed_disable_and_branch_copy() {
    let a = Lab::new();
    let b = Lab::new();
    assert!(game::view(&a.db, &a.pack, &b.key, a.a).is_err());
    let dst = a.dir.join("fork.db");
    let sim = Sim::open_saved(&a.db, Pack::load(&a.pack).unwrap(), brain()).unwrap();
    sim.fork(&dst, None).unwrap();
    drop(sim);
    assert!(game::view(&dst, &a.pack, &a.key, a.a).is_err());
    let rev = a.tip();
    game::disable(&a.db, &a.key).unwrap();
    assert!(a.view(a.a).is_err());
    let new = game::enable(&a.db, &a.pack).unwrap().0;
    assert_ne!(a.key, new);
    assert!(a.view(a.a).is_err());
    assert_eq!(a.tip(), rev);
}
#[test]
fn damaged_pair_or_consequence_fails_closed() {
    for test in 0..6 {
        let l = Lab::new();
        let seq = l.course();
        let c = Connection::open(&l.db).unwrap();
        let get = |seq| -> serde_json::Value {
            serde_json::from_str(
                &c.query_row("select payload from events where seq=?1", [seq], |r| {
                    r.get::<_, String>(0)
                })
                .unwrap(),
            )
            .unwrap()
        };
        let mut event = get(seq);
        let cause = event["cause"]
            .as_str()
            .unwrap()
            .strip_prefix("learning173/v1:")
            .unwrap();
        let mut row: serde_json::Value = serde_json::from_str(cause).unwrap();
        if test <= 2 {
            match test {
                0 => row["out"]["plan"] = 55.into(),
                1 => row["out"]["peer"] = l.z.into(),
                _ => row["out"]["at"] = 1440.into(),
            };
            event["cause"] = format!("learning173/v1:{row}").into();
            c.execute(
                "UPDATE events SET payload=?1 WHERE seq=?2",
                rusqlite::params![event.to_string(), seq],
            )
            .unwrap();
        } else if test == 3 {
            let mut e = get(seq - 1);
            e["actions"][0]["effects"]
                .as_array_mut()
                .unwrap()
                .push(serde_json::json!([l.a,{"type":"cash","amount":50000}]));
            c.execute(
                "UPDATE events SET payload=?1 WHERE seq=?2",
                rusqlite::params![e.to_string(), seq - 1],
            )
            .unwrap();
        } else if test == 4 {
            c.execute("DELETE FROM events WHERE seq=?1", [seq]).unwrap();
        } else {
            c.execute(
                "UPDATE events SET subject=?1 WHERE seq=?2",
                rusqlite::params![l.z, seq - 1],
            )
            .unwrap();
        }
        drop(c);
        assert!(l.view(l.a).is_err(), "tamper {test}");
        assert!(
            game::enable(&l.db, &l.pack).is_err(),
            "enable damaged profile {test}"
        );
    }
}
#[test]
fn rollback_second_insert_and_race_same_session() {
    let lab = Lab::new();
    let intro = Op::Introduce {
        learner: lab.a,
        sourced: true,
    };
    let (_, rev, t) = game::status(&lab.db).unwrap();
    let c = Connection::open(&lab.db).unwrap();
    c.execute_batch("CREATE TRIGGER t173 BEFORE INSERT ON events WHEN NEW.kind='effects' BEGIN SELECT RAISE(ABORT,'interrupted'); END;").unwrap();
    assert!(lab.act(lab.b, "same", intro.clone()).is_err());
    assert_eq!(lab.tip(), rev);
    c.execute_batch("DROP TRIGGER t173").unwrap();
    drop(c);
    let results = std::thread::scope(|s| {
        let workers = (0..2)
            .map(|_| {
                s.spawn(|| {
                    game::execute(
                        &lab.db,
                        &lab.pack,
                        &lab.key,
                        rev,
                        t,
                        lab.b,
                        "same",
                        intro.clone(),
                    )
                })
            })
            .collect::<Vec<_>>();
        workers
            .into_iter()
            .map(|w| w.join().unwrap().unwrap())
            .collect::<Vec<_>>()
    });
    assert_eq!(results[0], results[1]);
    assert_eq!(lab.tip(), rev + 2);
}
#[test]
fn rejection_of_report_cannot_revoke_private_practice_and_retry_is_idempotent() {
    let l = Lab::new();
    let lesson = l.course();
    l.day(1);
    let first = l
        .act(
            l.a,
            "apply-one",
            Op::Apply {
                lesson,
                case: 4,
                seen: None,
            },
        )
        .unwrap();
    assert!(first.attempt.as_ref().unwrap().accepts);
    let report = Op::Report { attempt: first.seq };
    let before = l.tip();
    for who in [l.a, l.b, l.z] {
        assert!(l.act(who, "early", report.clone()).is_err())
    }
    assert_eq!(before, l.tip());
    assert!(
        !l.view(l.b)
            .unwrap()
            .iter()
            .any(|r| r["shared"] == first.seq)
    );
    assert!(l.view(l.z).unwrap().is_empty());
    let counter = l
        .act(l.b, "new-example", Op::Counter { lesson, case: 2 })
        .unwrap();
    l.day(2);
    assert!(l.act(l.b, "steal", report.clone()).is_err());
    let sent = l.act(l.a, "report-one", report.clone()).unwrap();
    assert!(sent.attempt.is_none());
    assert_eq!(l.act(l.a, "report-one", report.clone()).unwrap(), sent);
    assert!(l.act(l.a, "duplicate", report).is_err());
    assert_eq!(l.tip(), sent.seq);
    l.day(30);
    let correct = l
        .act(
            l.a,
            "apply-two",
            Op::Apply {
                lesson,
                case: 17,
                seen: Some(counter.seq),
            },
        )
        .unwrap();
    assert!(
        !correct.attempt.as_ref().unwrap().accepts && correct.attempt.as_ref().unwrap().correct
    );
    let event: String = Connection::open(&l.db)
        .unwrap()
        .query_row(
            "SELECT payload FROM events WHERE seq=?1",
            [correct.action],
            |r| r.get(0),
        )
        .unwrap();
    assert!(event.contains("Копия: править") && event.contains("editing"));
    assert!(
        !l.view(l.b)
            .unwrap()
            .iter()
            .any(|r| r["shared"] == correct.seq)
    );
    assert!(
        l.view(l.a)
            .unwrap()
            .iter()
            .any(|r| r["receipt"]["seq"] == correct.seq)
    );
}

#[test]
fn restoring_different_valid_continuation_same_path_tip_and_minute_rejects_old_ticket() {
    let l = Lab::new();
    let other = l.dir.join("other.db");
    {
        let sim = Sim::open_saved(&l.db, Pack::load(&l.pack).unwrap(), brain()).unwrap();
        sim.fork(&other, None).unwrap();
    }
    let intro = Op::Introduce {
        learner: l.a,
        sourced: true,
    };
    let received = l.act(l.b, "history-A", intro.clone()).unwrap();
    let (w, r, t) = game::status(&other).unwrap();
    let distinct =
        game::execute(&other, &l.pack, &w.unwrap(), r, t, l.b, "history-B", intro).unwrap();
    assert_eq!(received, distinct);
    let (stale, r, t) = game::status(&l.db).unwrap();
    // All DB handles are closed; use SQLite's own backup snapshot, not WAL file copying.
    let file = l.dir.join("restore.db");
    {
        let sim = Sim::open_saved(&other, Pack::load(&l.pack).unwrap(), brain()).unwrap();
        sim.fork(&file, None).unwrap();
    }
    std::fs::rename(file, &l.db).unwrap();
    let (current, r2, t2) = game::status(&l.db).unwrap();
    assert_eq!((r, t), (r2, t2));
    assert_ne!(stale, current);
    let stale_view = stale.as_deref().unwrap();
    let new_view = current.as_deref().unwrap();
    assert!(
        game::view(&l.db, &l.pack, stale_view, l.a).is_err(),
        "no practice from the restored neighbor"
    );
    assert!(
        game::disable(&l.db, stale_view).is_err(),
        "stale caller cannot disable the new line"
    );
    assert_eq!(game::status(&l.db).unwrap().0, current);
    assert!(game::view(&l.db, &l.pack, new_view, l.a).is_ok());
    // The original common ancestor is still a valid view on its own continuation,
    // not authorization to switch it off after new events.
    assert!(game::view(&l.db, &l.pack, &l.key, l.a).is_ok());
    assert!(game::disable(&l.db, &l.key).is_err());
    let op = Op::Enroll {
        origin: received.seq,
        peer: l.b,
        sourced: true,
    };
    assert!(
        game::execute(
            &l.db,
            &l.pack,
            &stale.unwrap(),
            r,
            t,
            l.a,
            "from-old-branch",
            op.clone()
        )
        .is_err()
    );
    assert_eq!(l.tip(), r);
    assert!(
        game::execute(
            &l.db,
            &l.pack,
            &current.unwrap(),
            r,
            t,
            l.a,
            "fresh-choice",
            op
        )
        .is_ok()
    );
}

#[test]
fn immediately_use_and_inspect_vacuum_fork_without_changing_sqlite_journal_mode() {
    let l = Lab::new();
    let lesson = l.course();
    l.day(1);
    let child = l.dir.join("pristine.db");
    {
        let sim = Sim::open_saved(&l.db, Pack::load(&l.pack).unwrap(), brain()).unwrap();
        sim.fork(&child, None).unwrap();
    }
    let journal = || {
        Connection::open_with_flags(&child, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
            .unwrap()
            .query_row("PRAGMA journal_mode", [], |row| row.get::<_, String>(0))
            .unwrap()
    };
    assert_eq!(journal(), "delete");
    let (w, r, t) = game::status(&child).unwrap();
    let ticket = w.unwrap();
    assert!(
        !game::view(&child, &l.pack, &ticket, l.a)
            .unwrap()
            .is_empty()
    );
    assert_eq!(journal(), "delete");
    let got = game::execute(
        &child,
        &l.pack,
        &ticket,
        r,
        t,
        l.a,
        "right-after-fork",
        Op::Apply {
            lesson,
            case: 17,
            seen: None,
        },
    )
    .unwrap();
    assert_eq!(got.minutes, 90);
    assert_eq!(journal(), "delete");
    assert!(
        game::view(&child, &l.pack, &ticket, l.a)
            .unwrap()
            .iter()
            .any(|r| r["receipt"]["seq"] == got.seq)
    );
    assert!(
        l.view(l.a)
            .unwrap()
            .iter()
            .all(|row| row["receipt"]["seq"] != got.seq)
    );
}
