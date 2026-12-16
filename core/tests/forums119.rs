//! Tests use only fresh synthetic saves. Identifiers below are event seqs,
//! never array indices or recycled resident names.
use aiworld_core::{
    forums::{
        Action, Batch, Method, Query, Receipt, Request, Rules, Service, Session, Sort, Status,
    },
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn mind() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn live(db: &Path) -> Sim {
    Sim::open_saved(db, pack(), mind()).unwrap()
}
fn open(db: &Path, scope: &str) -> Session {
    Session::open(db, pack(), scope, true).unwrap()
}
fn setup() -> (Fixture, Session) {
    static N: AtomicU32 = AtomicU32::new(0);
    let n = N.fetch_add(1, Ordering::Relaxed);
    let dir = std::env::temp_dir().join(format!("forum119-{}-{n}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let path = dir.join("world.db");
    let sim = Sim::create(&path, pack(), 11901, 32, mind()).unwrap();
    let actors = sim
        .world
        .residents
        .values()
        .filter(|r| r.age(sim.world.now) >= 18)
        .map(|r| r.id)
        .collect();
    let s = open(&path, "original");
    (Fixture { path, actors }, s)
}
struct Fixture {
    path: PathBuf,
    actors: Vec<u32>,
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(self.path.parent().unwrap());
    }
}
impl Fixture {
    fn advance(&self, s: &mut Session, m: i64) {
        let mut sim = live(&self.path);
        sim.run_until(sim.world.now.plus_minutes(m)).unwrap();
        *s = open(&self.path, "original");
    }
}
fn req(s: &Session, actor: u32, payload: Action) -> Request {
    Request {
        world_id: "original".into(),
        request_id: format!("cmd-{}", s.revision()),
        expected_revision: s.revision(),
        expected_minute: s.now().0,
        actor,
        payload,
    }
}
fn send(s: &mut Session, actor: u32, payload: Action) -> Receipt {
    let r = req(s, actor, payload);
    s.execute(actor, r).unwrap()
}
fn ok(s: &mut Session, actor: u32, payload: Action) -> u64 {
    let previous = s.revision();
    let r = send(s, actor, payload);
    assert!(r.accepted && !r.replayed, "{r:?}");
    assert_eq!(r.revision, previous + 1);
    assert_eq!(r.amount_minor, 0);
    assert_eq!(r.event_ids, vec![s.revision()]);
    r.revision
}
fn deny(s: &mut Session, actor: u32, payload: Action, why: &str) {
    let previous = s.revision();
    let r = send(s, actor, payload);
    assert!(!r.accepted && r.event_ids.is_empty() && r.cost_minutes == 0 && r.amount_minor == 0);
    assert_eq!(r.reason, Some(why));
    assert_eq!(s.revision(), previous);
}
fn rules(private: bool) -> Rules {
    Rules {
        text: "Проверяйте расчёт".into(),
        members_only: private,
        voting: true,
    }
}
fn create(s: &mut Session, id: u32, private: bool) -> u64 {
    ok(
        s,
        id,
        Action::Create {
            service: Service::Reddit,
            title: "Мастерская".into(),
            rules: rules(private),
        },
    )
}
fn ask(section: u64) -> Action {
    Action::Ask {
        section,
        text: "Сколько за пачку с доставкой?".into(),
        batch: Some(Batch {
            units: 3,
            unit_minor: 4000,
            delivery_minor: 345,
        }),
    }
}
fn reply(parent: u64, amount: u64) -> Action {
    Action::Reply {
        parent,
        text: format!("Пачка: {amount}"),
        total_minor: Some(amount),
    }
}
fn view(s: &Session, viewer: Option<u32>, q: Query) -> Value {
    s.view("original", viewer, q).unwrap()["data"].clone()
}
fn thread(id: u64) -> Query {
    Query::Open {
        thread: id,
        archive: false,
        order: Sort::Top,
        offset: 0,
    }
}
fn search() -> Query {
    Query::Search {
        service: Service::Reddit,
        text: "ПаЧк".into(),
        order: Sort::Top,
        offset: 0,
    }
}

#[test]
fn votes_acceptance_and_independent_evidence_are_not_the_same() {
    let (f, mut s) = setup();
    let a = &f.actors;
    let section = create(&mut s, a[0], false);
    let q = ok(&mut s, a[1], ask(section));
    let wrong = ok(&mut s, a[2], reply(q, 12000));
    let right = ok(&mut s, a[3], reply(wrong, 12345));
    ok(
        &mut s,
        a[4],
        Action::Vote {
            target: wrong,
            value: 1,
        },
    );
    ok(
        &mut s,
        a[5],
        Action::Vote {
            target: wrong,
            value: 1,
        },
    );
    ok(
        &mut s,
        a[6],
        Action::Vote {
            target: q,
            value: 1,
        },
    );
    deny(
        &mut s,
        a[2],
        Action::Vote {
            target: wrong,
            value: 1,
        },
        "invalid_vote",
    );
    deny(
        &mut s,
        a[0],
        Action::Accept {
            thread: q,
            reply: Some(right),
        },
        "unavailable",
    );
    f.advance(&mut s, 11);
    ok(
        &mut s,
        a[1],
        Action::Accept {
            thread: q,
            reply: Some(wrong),
        },
    );
    let before = s.revision();
    let v = view(&s, None, thread(q));
    assert_eq!(v["question"]["score"], 1);
    assert_eq!(v["question"]["accepted_reply"], wrong);
    assert_eq!(v["replies"][0]["id"], wrong);
    assert_eq!(v["replies"][0]["score"], 2);
    assert_eq!(v["replies"][1]["parent_id"], wrong);
    assert_eq!(v["replies"][1]["depth"], 2);
    assert!(v["replies"][0].get("my_vote").is_none());
    assert_eq!(s.revision(), before);
    for (who, method) in [(a[7], Method::Line), (a[8], Method::Sum)] {
        let r = req(
            &s,
            who,
            Action::Verify {
                reply: right,
                method,
            },
        );
        let cash = live(&f.path).world.residents[&who].cash_minor;
        let proof = s.execute(who, r.clone()).unwrap();
        assert_eq!(proof.cost_minutes, 30);
        assert!(proof.accepted);
        s = open(&f.path, "original");
        let retry = s.execute(who, r).unwrap();
        assert!(retry.replayed);
        assert_eq!(retry.event_ids, proof.event_ids);
        let card = view(&s, Some(who), Query::Mine { reply: right });
        assert_eq!(card["agrees"], true);
        assert_eq!(card["computed_minor"], 12345);
        assert_eq!(card["skill"], "pricing");
        let sim = live(&f.path);
        assert_eq!(sim.world.residents[&who].cash_minor, cash);
        let skill = &sim.world.paths[&who].skills["pricing"];
        assert_eq!((skill.minutes, skill.attempts), (30, 1));
        deny(
            &mut s,
            who,
            Action::Verify {
                reply: right,
                method,
            },
            "already_checked",
        );
    }
    ok(
        &mut s,
        a[9],
        Action::Verify {
            reply: wrong,
            method: Method::Sum,
        },
    );
    assert!(
        s.view("original", Some(a[9]), Query::Mine { reply: right })
            .is_err()
    );
    let note = view(&s, Some(a[9]), Query::Mine { reply: wrong });
    assert_eq!(note["agrees"], false);
    assert_eq!(note["skill"], "evidence");
    assert_eq!(v, view(&s, None, thread(q)));
    assert_eq!(
        view(&s, None, search())["hits"].as_array().unwrap().len(),
        3
    );
}

#[test]
fn vote_switch_retraction_rules_and_archive_visibility() {
    let (f, mut s) = setup();
    let a = &f.actors;
    let section = create(&mut s, a[0], false);
    let q = ok(&mut s, a[1], ask(section));
    let other = ok(&mut s, a[2], ask(section));
    let bad = ok(&mut s, a[3], reply(other, 1));
    ok(
        &mut s,
        a[4],
        Action::Vote {
            target: q,
            value: 1,
        },
    );
    deny(
        &mut s,
        a[4],
        Action::Vote {
            target: q,
            value: 1,
        },
        "invalid_vote",
    );
    f.advance(&mut s, 10);
    deny(
        &mut s,
        a[1],
        Action::Accept {
            thread: q,
            reply: Some(bad),
        },
        "invalid_answer",
    );
    ok(
        &mut s,
        a[4],
        Action::Vote {
            target: q,
            value: -1,
        },
    );
    assert_eq!(view(&s, None, thread(q))["question"]["score"], -1);
    f.advance(&mut s, 1);
    ok(
        &mut s,
        a[4],
        Action::Vote {
            target: q,
            value: 0,
        },
    );
    assert_eq!(view(&s, None, thread(q))["question"]["score"], 0);
    let rev = ok(
        &mut s,
        a[0],
        Action::Rules {
            section,
            rules: Rules {
                voting: false,
                ..rules(false)
            },
        },
    );
    deny(
        &mut s,
        a[5],
        Action::Vote {
            target: q,
            value: 1,
        },
        "voting_disabled",
    );
    assert_eq!(view(&s, None, thread(q))["section"]["rules_version"], rev);
    deny(
        &mut s,
        a[1],
        Action::Moderate {
            thread: other,
            status: Status::Closed,
        },
        "unavailable",
    );
    f.advance(&mut s, 5);
    ok(
        &mut s,
        a[0],
        Action::Moderate {
            thread: other,
            status: Status::Archived,
        },
    );
    assert!(s.view("original", None, thread(other)).is_err());
    deny(&mut s, a[6], reply(other, 1), "unavailable");
    assert_eq!(
        view(&s, None, search())["hits"].as_array().unwrap().len(),
        1
    );
    let archive = Query::Browse {
        section,
        archive: true,
        order: Sort::Top,
        offset: 0,
    };
    assert_eq!(view(&s, None, archive.clone())["threads"][0]["id"], other);
    f.advance(&mut s, 2);
    ok(
        &mut s,
        a[0],
        Action::Moderate {
            thread: other,
            status: Status::Closed,
        },
    );
    s = open(&f.path, "original");
    assert_eq!(view(&s, None, archive)["threads"], json!([]));
    assert!(
        s.view(
            "original",
            Some(a[0]),
            Query::Open {
                thread: other,
                archive: true,
                order: Sort::Top,
                offset: 0
            }
        )
        .is_err()
    );
    assert!(!view(&s, None, search()).to_string().contains("Пачка: 1"));
}

#[test]
fn invitation_is_a_choice_not_a_read_capability() {
    let (f, mut s) = setup();
    let a = &f.actors;
    let section = create(&mut s, a[0], true);
    f.advance(&mut s, 10);
    let q = ok(&mut s, a[0], ask(section));
    f.advance(&mut s, 10);
    let inbox = Query::Inbox { offset: 0 };
    for &resident in &a[1..=3] {
        let invitation = ok(&mut s, a[0], Action::Invite { section, resident });
        assert_eq!(
            view(&s, Some(resident), inbox.clone())["invitations"][0]["invitation"],
            invitation
        );
        assert!(s.view("original", Some(resident), thread(q)).is_err());
        if resident == a[1] {
            ok(
                &mut s,
                resident,
                Action::Respond {
                    section,
                    invitation,
                    accept: false,
                },
            );
        }
        f.advance(&mut s, 2);
    }
    assert_eq!(
        view(&s, Some(a[1]), inbox.clone())["invitations"],
        json!([])
    );
    let ticket = |s: &Session, id| {
        view(s, Some(id), inbox.clone())["invitations"][0]["invitation"]
            .as_u64()
            .unwrap()
    };
    let old = ticket(&s, a[3]);
    ok(
        &mut s,
        a[0],
        Action::Revoke {
            section,
            resident: a[3],
        },
    );
    assert_eq!(
        view(&s, Some(a[3]), inbox.clone())["invitations"],
        json!([])
    );
    f.advance(&mut s, 60);
    let late = ticket(&s, a[2]);
    ok(
        &mut s,
        a[2],
        Action::Respond {
            section,
            invitation: late,
            accept: true,
        },
    );
    assert!(s.view("original", Some(a[2]), thread(q)).is_ok());
    assert_eq!(view(&s, Some(a[2]), search())["hits"], json!([]));
    deny(
        &mut s,
        a[2],
        Action::Moderator {
            section,
            resident: a[2],
            grant: true,
        },
        "unavailable",
    );
    ok(
        &mut s,
        a[0],
        Action::Moderator {
            section,
            resident: a[2],
            grant: true,
        },
    );
    f.advance(&mut s, 3);
    ok(
        &mut s,
        a[2],
        Action::Moderate {
            thread: q,
            status: Status::Archived,
        },
    );
    ok(
        &mut s,
        a[0],
        Action::Revoke {
            section,
            resident: a[2],
        },
    );
    s = open(&f.path, "original");
    assert!(
        s.view(
            "original",
            Some(a[2]),
            Query::Browse {
                section,
                archive: true,
                order: Sort::Top,
                offset: 0
            }
        )
        .is_err()
    );
    deny(
        &mut s,
        a[2],
        Action::Moderate {
            thread: q,
            status: Status::Open,
        },
        "unavailable",
    );
    f.advance(&mut s, 2);
    ok(
        &mut s,
        a[0],
        Action::Invite {
            section,
            resident: a[3],
        },
    );
    deny(
        &mut s,
        a[3],
        Action::Respond {
            section,
            invitation: old,
            accept: true,
        },
        "unavailable",
    );
    deny(
        &mut s,
        a[0],
        Action::Rules {
            section,
            rules: rules(false),
        },
        "invalid_rules",
    );
}

#[test]
fn old_profiles_disabled_scope_and_stale_sessions_fail_closed() {
    let (f, mut s) = setup();
    let a = &f.actors;
    assert!(Session::open(&f.path, pack(), "original", false).is_err());
    let mut stale = open(&f.path, "original");
    let section = create(&mut s, a[0], false);
    assert!(stale.view("original", None, search()).is_err());
    assert!(
        stale
            .execute(a[1], req(&stale, a[1], ask(section)))
            .is_err()
    );
    let copied = f.path.with_file_name("fork.db");
    live(&f.path).store.fork_to(&copied).unwrap();
    let mut fork = open(&copied, "other");
    assert!(fork.view("original", None, search()).is_err());
    let r = req(&s, a[1], ask(section));
    assert!(!fork.execute(a[1], r.clone()).unwrap().accepted);
    assert!(!s.execute(a[2], r.clone()).unwrap().accepted);
    let mut stale_req = r.clone();
    stale_req.expected_revision -= 1;
    assert_eq!(
        s.execute(a[1], stale_req).unwrap().reason,
        Some("stale_revision")
    );
    ok(&mut s, a[1], ask(section));
    let mut conflict = r;
    conflict.payload = reply(section, 1);
    assert_eq!(
        s.execute(a[1], conflict).unwrap().reason,
        Some("request_conflict")
    );
    assert_eq!(
        fork.view("other", None, search()).unwrap()["data"]["hits"],
        json!([])
    );
    deny(&mut s, a[0], ask(section), "busy");
}

#[test]
fn interrupted_insert_and_damaged_replay_are_not_success() {
    let (f, mut s) = setup();
    let a = &f.actors;
    let section = create(&mut s, a[0], false);
    let conn = Connection::open(&f.path).unwrap();
    conn.execute_batch("CREATE TRIGGER interrupt BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'injected'); END;").unwrap();
    let r = req(&s, a[1], ask(section));
    assert!(s.execute(a[1], r.clone()).is_err());
    assert_eq!(s.revision(), section);
    assert_eq!(view(&s, None, search())["hits"], json!([]));
    conn.execute_batch("DROP TRIGGER interrupt").unwrap();
    let done = s.execute(a[1], r.clone()).unwrap();
    assert!(done.accepted && !done.replayed);
    assert!(open(&f.path, "original").execute(a[1], r).unwrap().replayed);
    conn.execute(
        "UPDATE events SET payload=json_set(payload,'$.record.cost_minutes',0) WHERE seq=?1",
        [i64::try_from(done.revision).unwrap()],
    )
    .unwrap();
    assert!(Sim::open_saved(&f.path, pack(), mind()).is_err());
    assert!(Sim::open(&f.path, pack(), mind()).is_err());
}

#[test]
fn different_services_depth_and_strict_untrusted_input() {
    let (f, mut s) = setup();
    let a = &f.actors;
    let r = create(&mut s, a[0], false);
    let l = ok(
        &mut s,
        a[1],
        Action::Create {
            service: Service::Local,
            title: "Мастерская".into(),
            rules: Rules {
                voting: false,
                ..rules(false)
            },
        },
    );
    let text = "<script>alert('data')</script>";
    let q = ok(
        &mut s,
        a[2],
        Action::Ask {
            section: l,
            text: text.into(),
            batch: None,
        },
    );
    assert_eq!(view(&s, None, thread(q))["question"]["text"], text);
    deny(
        &mut s,
        a[3],
        Action::Vote {
            target: q,
            value: 1,
        },
        "voting_disabled",
    );
    deny(&mut s, a[3], reply(q, 3), "invalid_reply");
    assert!(
        serde_json::from_value::<Action>(json!({"kind":"vote","target":q,"value":1,"score":999}))
            .is_err()
    );
    let q = ok(&mut s, a[3], ask(r));
    let mut p = q;
    for _ in 0..16 {
        p = ok(&mut s, a[4], reply(p, 0));
        f.advance(&mut s, 5);
    }
    deny(&mut s, a[4], reply(p, 0), "depth_limit");
    deny(
        &mut s,
        a[4],
        Action::Reply {
            parent: q,
            text: "a".repeat(2401),
            total_minor: None,
        },
        "invalid_reply",
    );
    deny(
        &mut s,
        a[4],
        Action::Ask {
            section: r,
            text: "?".into(),
            batch: Some(Batch {
                units: 0,
                unit_minor: 0,
                delivery_minor: 1,
            }),
        },
        "invalid_question",
    );
    let max = ok(
        &mut s,
        a[4],
        Action::Ask {
            section: r,
            text: "?".into(),
            batch: Some(Batch {
                units: 1000,
                unit_minor: u32::MAX,
                delivery_minor: u32::MAX,
            }),
        },
    );
    let m = ok(&mut s, a[5], reply(max, u64::from(u32::MAX) * 1001));
    ok(
        &mut s,
        a[6],
        Action::Verify {
            reply: m,
            method: Method::Sum,
        },
    );
    assert_eq!(
        view(&s, Some(a[6]), Query::Mine { reply: m })["agrees"],
        true
    );
}

#[test]
fn exact_game_minute_and_daily_budget_survive_restart() {
    let (f, mut s) = setup();
    let a = &f.actors;
    let section = create(&mut s, a[0], false);
    let old = req(&s, a[1], ask(section));
    let start = s.revision();
    f.advance(&mut s, 10);
    assert_eq!(start, s.revision());
    assert_eq!(s.execute(a[1], old).unwrap().reason, Some("stale_minute"));
    for _ in 0..11 {
        ok(&mut s, a[0], ask(section));
        f.advance(&mut s, 10);
    }
    deny(&mut s, a[0], ask(section), "daily_limit");
    ok(&mut s, a[1], ask(section));
}

#[test]
fn no_republication_or_forgery_of_a_personal_check() {
    let (f, mut s) = setup();
    let a = &f.actors;
    let section = create(&mut s, a[0], false);
    let q = ok(&mut s, a[1], ask(section));
    let p = ok(&mut s, a[2], reply(q, 12345));
    let seq = ok(
        &mut s,
        a[3],
        Action::Verify {
            reply: p,
            method: Method::Line,
        },
    );
    f.advance(&mut s, 10);
    ok(
        &mut s,
        a[0],
        Action::Rules {
            section,
            rules: rules(true),
        },
    );
    assert!(
        s.view("original", Some(a[3]), Query::Mine { reply: p })
            .is_err()
    );
    assert!(s.view("original", None, thread(q)).is_err());
    assert_eq!(view(&s, Some(a[0]), search())["hits"], json!([]));
    let db = Connection::open(&f.path).unwrap();
    db.execute("UPDATE events SET payload=json_set(payload,'$.record.proof.computed_minor',100) WHERE seq=?1",[i64::try_from(seq).unwrap()]).unwrap();
    assert!(Session::open(&f.path, pack(), "original", true).is_err());
}
