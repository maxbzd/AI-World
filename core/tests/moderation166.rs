#[path = "../../lab/internet-2027/166-moderation/rig.rs"]
mod rig;
use aiworld_core::{
    model::Primitive,
    moderation::{Action::*, Complaint, Finding, Host, Policy, View},
    sim::Sim,
    store::Store,
};
use rig::{Trial, brain, pack};
use rusqlite::Connection;
use std::{
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};
static NEXT: AtomicU64 = AtomicU64::new(0);
struct Folder(PathBuf);
impl Folder {
    fn create() -> Self {
        let p = std::env::temp_dir().join(format!(
            "mod166-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Folder {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn stage() -> (Folder, Trial) {
    let d = Folder::create();
    let db = d.0.join("world.db");
    drop(Sim::create(&db, pack(), 16601, 16, brain()).unwrap());
    let t = Trial::open(&db);
    (d, t)
}
fn elected() -> (Folder, Trial) {
    let (d, mut t) = stage();
    t.clubs();
    t.elect(1, Policy::CitedWelcome, vec![5, 6]);
    (d, t)
}
fn note() -> aiworld_core::moderation::Action {
    Note {
        text: "Учебный обжиг".into(),
    }
}
#[test]
fn controls_hold_across_appeal_and_revocation() {
    let (_d, mut t) = stage();
    t.prepare();
    let v = t.exercise();
    assert!(v["review"].as_i64() > v["appeal"].as_i64());
}
#[test]
fn vote_is_not_a_grant_and_double_vote_does_not_count() {
    let (_d, mut t) = stage();
    t.clubs();
    t.deny(
        2,
        1,
        Nominate {
            policy: Policy::CitedWelcome,
            moderators: vec![2, 3],
        },
    );
    t.deny(
        1,
        1,
        Nominate {
            policy: Policy::OriginalOnly,
            moderators: vec![5, 5],
        },
    );
    let proposal = t.write(
        1,
        1,
        Nominate {
            policy: Policy::OriginalOnly,
            moderators: vec![5, 6],
        },
    );
    for a in [2, 3, 4] {
        t.write(
            a,
            1,
            Ballot {
                proposal,
                approve: true,
            },
        );
    }
    t.deny(
        2,
        1,
        Ballot {
            proposal,
            approve: true,
        },
    );
    assert_eq!(t.deny(2, 1, note()).reason, "no_charter");
    for a in [1, 5, 6, 7] {
        t.write(
            a,
            1,
            Ballot {
                proposal,
                approve: false,
            },
        );
    }
    assert!(t.read(2, View::Wall { group: 1, after: 0 }).unwrap()["candidate"].is_null());
    t.deny(2, 1, note());
}
#[test]
fn untrusted_inputs_do_not_choose_another_world_or_principal() {
    let (d, t) = elected();
    let r = t.request(2, 1, note());
    let copy = d.0.join("copy.db");
    t.sim().fork(&copy, None).unwrap();
    let h = Host::open(&copy, &t.sim().pack, true).unwrap();
    assert_ne!(h.status().unwrap()["world_id"], t.key);
    assert!(!h.execute(2, &r).unwrap().accepted);
    assert!(h.read(&t.key, 2, View::Clubs { after: 0 }).is_err());
    assert!(!t.host.execute(3, &r).unwrap().accepted);
    assert!(Host::open(&t.db, &t.sim().pack, false).is_err());
    assert_eq!(t.host.status().unwrap()["revision"], r.expected_revision);
}
#[test]
fn exact_retry_and_stale_clock_and_competing_request() {
    let (_d, mut t) = elected();
    let req = t.request(2, 1, note());
    let other = t.request(3, 1, note());
    let first = t.host.execute(2, &req).unwrap();
    assert!(first.accepted);
    assert!(!t.host.execute(3, &other).unwrap().accepted);
    let mut changed = req.clone();
    changed.action = Note {
        text: "исправленная".into(),
    };
    assert_eq!(
        t.host.execute(2, &changed).unwrap().reason,
        "request_conflict"
    );
    let r = t.request(2, 1, note());
    assert_eq!(t.host.execute(2, &r).unwrap().reason, "busy");
    t.advance(first.cost_minutes);
    assert_eq!(t.host.execute(2, &r).unwrap().reason, "stale_revision");
    let prior = t.host.execute(2, &req).unwrap();
    assert!(prior.replayed && prior.cost_minutes == 0 && prior.event_ids == first.event_ids);
}
#[test]
fn rollback_does_not_create_a_receipt() {
    let (_d, t) = elected();
    let c = Connection::open(&t.db).unwrap();
    c.execute_batch("CREATE TRIGGER interrupt BEFORE INSERT ON events WHEN NEW.kind='moderation_v1' BEGIN SELECT RAISE(ABORT,'forced'); END;").unwrap();
    let r = t.request(2, 1, note());
    assert!(t.host.execute(2, &r).is_err());
    assert_eq!(t.host.status().unwrap()["revision"], r.expected_revision);
    c.execute_batch("DROP TRIGGER interrupt").unwrap();
    let good = t.host.execute(2, &r).unwrap();
    assert!(good.accepted && !good.replayed);
}
#[test]
fn corrupted_receipt_fails_saved_and_raw_replay() {
    let (_d, mut t) = elected();
    let item = t.write(2, 1, note());
    let c = Connection::open(&t.db).unwrap();
    assert_eq!(
        c.execute(
            "UPDATE events SET payload=replace(payload,'Учебный','Подменённый') WHERE seq=?",
            [item]
        )
        .unwrap(),
        1
    );
    assert!(t.host.status().is_err());
    assert!(Sim::open_saved(&t.db, pack(), brain()).is_err());
    assert!(Sim::open(&t.db, pack(), brain()).is_err());
}
#[test]
fn source_exit_rejoin_and_team_exit_do_not_resurrect_grants() {
    let (_d, mut t) = stage();
    t.prepare();
    let src = t.write(2, 1, note());
    let post = t.write(3, 3, Quote { source: src });
    let case = t.write(
        4,
        3,
        Report {
            item: post,
            complaint: Complaint::OffTopic,
        },
    );
    assert!(t.see(7, 3, post));
    t.group_action(7, Primitive::LeaveGroup { group: 1 });
    t.group_action(7, Primitive::JoinGroup { group: 1 });
    assert!(!t.see(7, 3, post));
    t.group_action(5, Primitive::LeaveGroup { group: 3 });
    t.group_action(5, Primitive::JoinGroup { group: 3 });
    t.deny(
        5,
        3,
        Decide {
            case,
            finding: Finding::OutsideTopic,
        },
    );
    assert!(t.read(5, View::Case { group: 3, case }).is_none());
    assert!(t.see(6, 3, post));
}
#[test]
fn muted_original_never_leaks_from_a_quote_or_appeal_desk() {
    let (_d, mut t) = stage();
    t.prepare();
    let source = t.write(2, 1, note());
    let item = t.write(3, 2, Quote { source });
    let case = t.write(
        4,
        2,
        Report {
            item,
            complaint: Complaint::Repost,
        },
    );
    t.write(
        5,
        1,
        Personal {
            item: source,
            hidden: true,
        },
    );
    assert!(t.read(5, View::Case { group: 2, case }).is_none());
    assert!(!t.see(5, 2, item) && t.see(6, 2, item));
    let desk = t.read(5, View::Desk { group: 2, after: 0 }).unwrap();
    assert!(desk["cases"].as_array().unwrap().is_empty());
    t.deny(
        5,
        2,
        Decide {
            case,
            finding: Finding::NoReposts,
        },
    );
    t.write(
        6,
        2,
        Decide {
            case,
            finding: Finding::NoReposts,
        },
    );
    t.write(
        5,
        1,
        Personal {
            item: source,
            hidden: false,
        },
    );
    assert!(!t.see(5, 2, item));
}
#[test]
fn hidden_content_and_read_queries_dont_write_or_grant() {
    let (_d, mut t) = elected();
    let item = t.write(2, 1, note());
    let status = t.host.status().unwrap();
    for viewer in [0, 8, 9, 999] {
        assert!(!t.see(viewer, 1, item));
        assert!(t.read(viewer, View::Wall { group: 1, after: 0 }).is_none());
    }
    assert_eq!(t.host.status().unwrap(), status);
    t.deny(3, 2, Withdraw { item });
    t.deny(3, 1, Withdraw { item });
    t.deny(
        2,
        1,
        Report {
            item,
            complaint: Complaint::OffTopic,
        },
    );
    t.deny(3, 1, Note { text: "  ".into() });
    assert_eq!(t.host.status().unwrap(), status);
}
#[test]
fn pending_studio_is_never_implicitly_activated() {
    let d = Folder::create();
    let db = d.0.join("draft.db");
    drop(Sim::create_studio(&db, pack(), 16601, 16, brain()).unwrap());
    let s = Store::open(&db).unwrap();
    s.meta_set("studio", "pending").unwrap();
    let h = Host::open(&db, &pack(), true).unwrap();
    assert!(h.status().is_err());
    assert_eq!(s.meta_get("studio").unwrap().as_deref(), Some("pending"));
}

#[test]
fn a_false_report_cannot_shield_another_ground_or_open_its_private_removal() {
    let (_d, mut t) = elected();
    let item = t.write(2, 1, note());
    let false_alarm = t.write(
        3,
        1,
        Report {
            item,
            complaint: Complaint::Repost,
        },
    );
    t.write(
        5,
        1,
        Decide {
            case: false_alarm,
            finding: Finding::Original,
        },
    );
    t.deny(
        4,
        1,
        Report {
            item,
            complaint: Complaint::Repost,
        },
    );
    let case = t.write(
        4,
        1,
        Report {
            item,
            complaint: Complaint::OffTopic,
        },
    );
    t.write(
        5,
        1,
        Decide {
            case,
            finding: Finding::OutsideTopic,
        },
    );
    assert!(!t.see(3, 1, item));
    assert!(
        t.read(
            3,
            View::Case {
                group: 1,
                case: false_alarm
            }
        )
        .is_none()
    );
    assert!(t.read(3, View::Case { group: 1, case }).is_none());
    t.write(2, 1, Appeal { case });
    t.write(
        6,
        1,
        Review {
            case,
            finding: Finding::OnTopic,
        },
    );
    assert!(t.see(3, 1, item));
    t.deny(2, 1, Appeal { case });
    // The losing reporter may request an independent review of a dismissal.
    t.write(3, 1, Appeal { case: false_alarm });
    t.write(
        6,
        1,
        Review {
            case: false_alarm,
            finding: Finding::Original,
        },
    );
    assert!(t.see(7, 1, item));
}

#[test]
fn scheduled_join_never_becomes_an_early_grant() {
    let (_d, mut t) = elected();
    let mut sim = Sim::open_saved(&t.db, pack(), brain()).unwrap();
    let at = sim.world.now.plus_minutes(30);
    let joined = sim
        .act_now(
            9,
            "Запланированное вступление",
            vec![Primitive::JoinGroup { group: 1 }],
            at,
        )
        .unwrap();
    assert!(joined[0].ok);
    drop(sim);
    assert!(t.read(9, View::Wall { group: 1, after: 0 }).is_none());
    assert!(
        !t.read(1, View::Clubs { after: 0 }).unwrap()["clubs"][0]["members"]
            .as_array()
            .unwrap()
            .contains(&serde_json::json!(9))
    );
    let old = t.write(2, 1, note());
    t.advance(30);
    let new = t.write(2, 1, note());
    assert!(t.see(9, 1, new));
    assert!(!t.see(9, 1, old));
}

#[test]
fn closed_original_cannot_be_reopened_by_review_of_its_quote() {
    let (_d, mut t) = stage();
    t.prepare();
    let source = t.write(2, 1, note());
    let quote = t.write(3, 3, Quote { source });
    let case = t.write(
        4,
        3,
        Report {
            item: quote,
            complaint: Complaint::OffTopic,
        },
    );
    t.write(
        5,
        3,
        Decide {
            case,
            finding: Finding::OutsideTopic,
        },
    );
    t.write(3, 3, Appeal { case });
    t.write(2, 1, Withdraw { item: source });
    t.deny(
        6,
        3,
        Review {
            case,
            finding: Finding::OnTopic,
        },
    );
    for viewer in 1..=8 {
        assert!(!t.see(viewer, 3, quote));
        assert!(t.read(viewer, View::Case { group: 3, case }).is_none());
    }
}

#[test]
fn daily_cap_rejects_without_extra_receipt() {
    let (_d, mut t) = elected();
    // One 1-minute ballot + eleven 5-minute notes = 56. Next would be 61.
    for _ in 0..11 {
        t.write(2, 1, note());
    }
    assert_eq!(
        t.read(2, View::Wall { group: 1, after: 0 }).unwrap()["minutes_today"],
        56
    );
    assert_eq!(t.deny(2, 1, note()).reason, "daily_limit");
}

#[test]
fn simultaneous_resolutions_share_one_journal_slot() {
    use std::sync::Barrier;
    use std::thread;
    let (_d, mut t) = elected();
    let item = t.write(2, 1, note());
    let case = t.write(
        4,
        1,
        Report {
            item,
            complaint: Complaint::OffTopic,
        },
    );
    let a = t.request(
        5,
        1,
        Decide {
            case,
            finding: Finding::OutsideTopic,
        },
    );
    let b = t.request(
        6,
        1,
        Decide {
            case,
            finding: Finding::OnTopic,
        },
    );
    let before = t.host.status().unwrap();
    let gate = Barrier::new(2);
    let proposals = [a, b];
    let results = thread::scope(|scope| {
        let workers = proposals.each_ref().map(|r| {
            let host = &t.host;
            let start = &gate;
            scope.spawn(move || {
                start.wait();
                host.execute(r.actor, r)
            })
        });
        workers.map(|w| w.join().unwrap())
    });
    let mut committed = None;
    for (request, result) in proposals.iter().zip(results) {
        match result {
            Ok(row) if row.accepted => {
                assert!(committed.replace(request).is_none());
                assert_eq!(row.cost_minutes, 10);
            }
            Ok(row) => assert_eq!(row.reason, "stale_revision"),
            Err(e) => {
                let code = e
                    .downcast_ref::<rusqlite::Error>()
                    .and_then(|e| e.sqlite_error_code());
                assert!(
                    matches!(
                        code,
                        Some(
                            rusqlite::ErrorCode::DatabaseBusy | rusqlite::ErrorCode::DatabaseLocked
                        )
                    ),
                    "{e:?}"
                );
            }
        }
    }
    let winner = committed.unwrap();
    let replay = t.host.execute(winner.actor, winner).unwrap();
    assert!(replay.accepted && replay.replayed && replay.cost_minutes == 0);
    assert_eq!(replay.revision, before["revision"].as_i64().unwrap() + 1);
    t.reload();
    let resolved = t.read(2, View::Case { group: 1, case }).unwrap();
    assert_eq!(resolved["first"]["removed"], winner.actor == 5);
    assert_eq!(t.see(3, 1, item), winner.actor == 6);
}

#[test]
fn replaced_header_same_file_and_revision_cannot_reuse_old_authority() {
    let (_d, mut t) = stage();
    t.clubs();
    let request = t.request(
        1,
        1,
        Nominate {
            policy: Policy::OriginalOnly,
            moderators: vec![5, 6],
        },
    );
    // Simulate a different same-size roster written in place, with path
    // and file birth time unchanged, before the first moderation record.
    let c = Connection::open(&t.db).unwrap();
    assert_eq!(
        c.execute(
            "UPDATE events SET payload=json_set(payload,'$.seed',16602) WHERE seq=1",
            []
        )
        .unwrap(),
        1
    );
    let current = t.host.status().unwrap();
    assert_eq!(current["revision"], request.expected_revision);
    assert_eq!(current["at_minute"], request.expected_minute);
    assert_ne!(current["world_id"], request.world_id);
    assert!(
        t.host
            .read(&request.world_id, 1, View::Clubs { after: 0 })
            .is_err()
    );
    assert!(!t.host.execute(1, &request).unwrap().accepted);
    assert_eq!(t.host.status().unwrap(), current);
}
