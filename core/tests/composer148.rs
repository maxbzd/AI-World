//! Each fixture uses a new, synthetic R6 world. No desktop or outside services.
use aiworld_core::{
    composer::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
    world::World,
};
use rusqlite::Connection;
use std::{
    cell::Cell,
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Temp {
    dir: PathBuf,
    db: PathBuf,
    p: Pack,
    ids: Vec<u32>,
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.dir);
    }
}
impl Temp {
    fn new(at: i64) -> Self {
        static N: AtomicUsize = AtomicUsize::new(0);
        let dir = std::env::temp_dir().join(format!(
            "composer-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&dir).unwrap();
        let db = dir.join("a.db");
        let mut sim = Sim::create(&db, pack(), 148001, 16, brain()).unwrap();
        if at > 0 {
            sim.run_until(SimTime(at)).unwrap();
        }
        let p = pack();
        let ids = sim
            .world
            .residents
            .values()
            .filter(|r| r.age(sim.world.now) >= 18 && r.alive && !r.real)
            .map(|r| r.id)
            .collect::<Vec<_>>();
        assert!(ids.len() >= 4);
        Self { dir, db, p, ids }
    }
    fn owner(&self, n: usize) -> Owner<'_> {
        Owner::open(&self.db, &self.p, self.ids[n], true).unwrap()
    }
    fn sql(&self, sql: &str) {
        Connection::open(&self.db)
            .unwrap()
            .execute_batch(sql)
            .unwrap();
    }
}
fn sample() -> Spec {
    Spec {
        name: "Круг".into(),
        local_city: false,
        slots: vec![Slot {
            role: "member".into(),
            limit: 2,
            founder_only: false,
        }],
        routes: vec![Route {
            key: "do".into(),
            for_role: "member".into(),
            needs: vec![Need {
                role: "member".into(),
                people: 2,
                units: 3,
            }],
            window: Window {
                weekdays: (0..7).collect(),
                from: 420,
                until: 1380,
            },
            output: Output::Exercise {},
        }],
    }
}
fn req(owner: &Owner<'_>, intent: Intent) -> Request {
    let d = owner.desk(0).unwrap();
    Request {
        actor: d.actor,
        world_id: d.world_id,
        expected_revision: d.revision,
        expected_minute: d.now_minute,
        request_id: format!("r{}", d.revision),
        intent,
    }
}
fn issue(owner: &Owner<'_>, intent: Intent, expected: &str) -> Reply {
    let q = req(owner, intent);
    let r = owner.submit(q.clone()).unwrap();
    assert_eq!(r.reason, expected, "{q:?}");
    if !r.accepted {
        assert!(r.event_refs.is_empty());
        assert_eq!(owner.desk(0).unwrap().revision, q.expected_revision);
        assert_eq!(r.cost_minutes, 0);
    }
    r
}
fn publish(a: &Owner<'_>) -> Target {
    issue(
        a,
        Intent::Publish {
            spec: sample(),
            source: None,
        },
        "Applied",
    )
    .target
    .unwrap()
}
fn pledge(target: Target, units: u16) -> Intent {
    Intent::Pledge {
        target,
        role: "member".into(),
        units,
    }
}
fn run(target: Target) -> Intent {
    Intent::Run {
        target,
        route: "do".into(),
    }
}
fn ready(a: &Owner<'_>, b: &Owner<'_>) -> Target {
    let t = publish(a);
    issue(a, pledge(t, 1), "Applied");
    issue(b, pledge(t, 2), "Applied");
    t
}
#[test]
fn rejects_scripts_unknown_effects_dangling_roles_and_impossible_totals() {
    for raw in [
        r#"{"kind":"exercise","script":"move"}"#,
        r#"{"kind":"cash"}"#,
        r#"{"kind":"rest","kind":"exercise"}"#,
    ] {
        assert!(serde_json::from_str::<Output>(raw).is_err());
    }
    let mut s = sample();
    s.slots[0].founder_only = true;
    assert_eq!(s.validate(), Err("ImpossibleQuorum"));
    let mut s = sample();
    s.routes[0].needs[0].units = u16::MAX;
    assert_eq!(s.validate(), Err("ImpossibleQuorum"));
    let mut s = sample();
    s.routes[0].window.from = 1366;
    assert_eq!(s.validate(), Err("InvalidWindow"));
    let mut s = sample();
    s.routes[0].needs[0].role = "other".into();
    assert_eq!(s.validate(), Err("UnknownRole"));
    let mut s = sample();
    s.name = "<script>".into();
    assert_eq!(s.validate(), Err("InvalidShape"));
    let mut s = sample();
    s.routes[0].output = Output::Language { code: "xxx".into() };
    assert_eq!(s.validate(), Err("UnsupportedLanguage"));
}
#[test]
fn changing_data_changes_availability_not_just_text() {
    let x = Temp::new(1335);
    let a = x.owner(0);
    let b = x.owner(1);
    let t = publish(&a);
    issue(&a, run(t), "WrongRole");
    issue(&a, pledge(t, 0), "OutOfRange");
    issue(&a, pledge(t, 3), "OutOfRange");
    issue(&a, pledge(t, 1), "Applied");
    issue(&a, pledge(t, 2), "AlreadyPledged");
    issue(&b, pledge(t, 1), "Applied");
    issue(&a, run(t), "MissingQuorum");
    issue(&b, Intent::Withdraw { target: t }, "Applied");
    issue(&b, pledge(t, 2), "Applied");
    assert!(a.desk(0).unwrap().cards[0].steps[0].available);
    issue(&b, Intent::Withdraw { target: t }, "Applied");
    issue(&a, run(t), "MissingQuorum");
    issue(&b, pledge(t, 2), "Applied");
    let q = req(&a, run(t));
    let before = a.personal().unwrap();
    let r = a.submit(q.clone()).unwrap();
    assert_eq!((r.accepted, r.cost_minutes, r.amount_minor), (true, 15, 0));
    assert_eq!(
        r.event_refs,
        vec![q.expected_revision + 1, q.expected_revision + 2]
    );
    let after = x.owner(0).personal().unwrap();
    assert!(after.body.fitness > before.body.fitness && after.body.energy < before.body.energy);
    assert_eq!(after.cash_minor, before.cash_minor);
    let repeat = x.owner(0).submit(q.clone()).unwrap();
    assert_eq!(repeat.reason, "Replayed");
    assert_eq!(repeat.event_refs, r.event_refs);
    assert_eq!(repeat.cost_minutes, 0);
    assert_eq!(x.owner(0).personal().unwrap().body, after.body);
    issue(&a, run(t), "AlreadyDone");
    let mut changed = q;
    changed.intent = Intent::Close { target: t };
    assert_eq!(a.submit(changed).unwrap().reason, "Conflict");
    let other = ready(&a, &b);
    issue(&a, run(other), "Busy");
}
#[test]
fn revisions_need_new_consent_and_recheck_founder() {
    let x = Temp::new(1335);
    let a = x.owner(0);
    let b = x.owner(1);
    let t = ready(&a, &b);
    let mut s = sample();
    s.slots.push(Slot {
        role: "owner".into(),
        limit: 1,
        founder_only: true,
    });
    s.routes[0].needs.push(Need {
        role: "owner".into(),
        people: 1,
        units: 1,
    });
    let rev = Intent::Revise { target: t, spec: s };
    issue(&b, rev.clone(), "Unavailable");
    let n = issue(&a, rev, "Applied").target.unwrap();
    assert_eq!(n.version, 2);
    issue(&a, run(t), "Unavailable");
    issue(&a, run(n), "WrongRole");
    let proprietor = Intent::Pledge {
        target: n,
        role: "owner".into(),
        units: 1,
    };
    issue(&b, proprietor.clone(), "FounderOnly");
    issue(&a, proprietor, "Applied");
    issue(&b, Intent::Close { target: n }, "Unavailable");
    issue(&a, Intent::Close { target: n }, "Applied");
    assert!(b.desk(0).unwrap().cards.is_empty());
    issue(&b, pledge(n, 1), "Unavailable");
}
#[test]
fn disabled_wrong_actor_fork_stale_clock_and_race() {
    let x = Temp::new(0);
    let a = x.owner(0);
    let b = x.owner(1);
    assert!(Owner::open(&x.db, &x.p, x.ids[0], false).is_err());
    assert!(Owner::open(&x.db, &x.p, 0, true).unwrap().desk(0).is_err());
    let t = ready(&a, &b);
    issue(&a, run(t), "OutsideWindow");
    let q = req(&a, run(t));
    assert_eq!(b.submit(q.clone()).unwrap().reason, "Unavailable");
    let other = x.dir.join("fork.db");
    Sim::open_saved(&x.db, pack(), brain())
        .unwrap()
        .fork(&other, None)
        .unwrap();
    let fork = Owner::open(&other, &x.p, x.ids[0], true).unwrap();
    assert_eq!(fork.submit(q.clone()).unwrap().reason, "Unavailable");
    let mut wrong = q.clone();
    wrong.expected_minute += 1;
    assert_eq!(a.submit(wrong).unwrap().reason, "Stale");
    issue(&b, Intent::Withdraw { target: t }, "Applied");
    assert_eq!(a.submit(q).unwrap().reason, "Stale");
}
#[test]
fn interrupted_second_insert_rolls_back_the_first() {
    let x = Temp::new(1335);
    let a = x.owner(0);
    let t = ready(&a, &x.owner(1));
    let q = req(&a, run(t));
    let before = a.personal().unwrap();
    x.sql("CREATE TRIGGER fail BEFORE INSERT ON events WHEN NEW.kind='action_resolved' BEGIN SELECT RAISE(ABORT,'test'); END;");
    assert!(a.submit(q.clone()).is_err());
    assert_eq!(a.desk(0).unwrap().revision, q.expected_revision);
    assert_eq!(a.personal().unwrap().body, before.body);
    x.sql("DROP TRIGGER fail;");
    assert!(a.submit(q).unwrap().accepted);
}
#[test]
fn corrupt_and_truncated_saves_fail_closed() {
    for sql in [
        "UPDATE events SET payload=replace(payload,'Круг','Двор') WHERE kind='composer_v1';",
        "UPDATE events SET payload=json_set(payload,'$.actions[0].minutes',30) WHERE seq=(SELECT MAX(seq) FROM events);",
        "DELETE FROM events WHERE seq=(SELECT MAX(seq) FROM events); UPDATE sqlite_sequence SET seq=(SELECT MAX(seq) FROM events) WHERE name='events';",
    ] {
        let x = Temp::new(1335);
        let a = x.owner(0);
        let t = ready(&a, &x.owner(1));
        issue(&a, run(t), "Applied");
        x.sql(sql);
        assert!(a.desk(0).is_err(), "{sql}");
        assert!(Sim::open_saved(&x.db, pack(), brain()).is_err());
        assert!(Sim::open(&x.db, pack(), brain()).is_err());
    }
}
#[test]
fn outside_capability_is_never_a_json_flag() {
    struct TestHost(Cell<u32>, Cell<i64>);
    impl Host for TestHost {
        fn permits(
            &self,
            _: &World,
            _: SimTime,
            _: &Pin,
            _: u32,
            viewer: u32,
            pledge: Option<i64>,
        ) -> bool {
            self.0.get() != viewer && pledge.is_none_or(|seq| seq > self.1.get())
        }
    }
    let x = Temp::new(1335);
    let h = TestHost(Cell::new(0), Cell::new(0));
    let a = Owner::with_host(&x.db, &x.p, x.ids[0], true, &h).unwrap();
    let b = Owner::with_host(&x.db, &x.p, x.ids[1], true, &h).unwrap();
    let src = Some(Pin {
        app_id: 1,
        app_version: 1,
        site_id: 1,
        page_id: 1,
        page_version: 1,
        published_seq: 3,
        form_id: 1,
        form_version: 1,
    });
    let p = Intent::Publish {
        spec: sample(),
        source: src,
    };
    issue(&x.owner(0), p.clone(), "Unavailable");
    let t = issue(&a, p, "Applied").target.unwrap();
    assert!(x.owner(0).desk(0).unwrap().cards.is_empty());
    issue(&a, pledge(t, 2), "Applied");
    issue(&b, pledge(t, 1), "Applied");
    h.0.set(x.ids[1]);
    issue(&a, run(t), "MissingQuorum");
    h.0.set(0);
    h.1.set(b.desk(0).unwrap().revision);
    issue(&b, run(t), "RenewPledge");
    h.0.set(x.ids[0]);
    assert!(b.desk(0).unwrap().cards.is_empty());
    issue(&b, run(t), "Unavailable");
    issue(&b, Intent::Withdraw { target: t }, "Applied");
}
#[test]
fn resident_proposals_are_deterministic_data_not_side_effects() {
    let x = Temp::new(0);
    let before = x.owner(0).desk(0).unwrap().revision;
    let mut proposals = std::collections::BTreeSet::new();
    for i in 0..x.ids.len() {
        let a = x.owner(i);
        let p = a.proposal().unwrap();
        p.validate().unwrap();
        assert_eq!(p, a.proposal().unwrap());
        proposals.insert(serde_json::to_string(&p).unwrap());
    }
    assert!(proposals.len() > 1);
    assert_eq!(x.owner(0).desk(0).unwrap().revision, before);
}

#[test]
fn two_submitters_cannot_double_spend_on_the_same_snapshot() {
    use std::{
        sync::{Arc, Barrier},
        thread,
    };
    let x = Temp::new(1335);
    let a = x.owner(0);
    let t = ready(&a, &x.owner(1));
    let q = req(&a, run(t));
    let start = Arc::new(Barrier::new(2));
    let mut handles = Vec::new();
    for _ in 0..2 {
        let path = x.db.clone();
        let c = q.clone();
        let wait = start.clone();
        handles.push(thread::spawn(move || {
            let p = pack();
            let writer = Owner::open(&path, &p, c.actor, true).unwrap();
            wait.wait();
            writer.submit(c)
        }));
    }
    let mut applied = 0;
    for h in handles {
        match h.join().unwrap() {
            Ok(r) if r.reason == "Applied" => applied += 1,
            Ok(r) => assert_eq!(r.reason, "Replayed"),
            Err(e) => assert!(e.to_string().contains("locked"), "{e:?}"),
        }
    }
    assert_eq!(applied, 1);
    assert_eq!(a.personal().unwrap().revision, q.expected_revision + 2);
    assert_eq!(a.submit(q).unwrap().cost_minutes, 0);
}
#[test]
fn native_minutes_block_overlap_and_day_overflow() {
    use aiworld_core::model::{Activity, Primitive};
    for (times, reason) in [
        (vec![(1330, 30)], "Busy"),
        (vec![(0, 600), (600, 600)], "DayBudget"),
    ] {
        let x = Temp::new(0);
        let mut sim = Sim::open_saved(&x.db, pack(), brain()).unwrap();
        for (when, duration) in times {
            sim.run_until(SimTime(when)).unwrap();
            let taken = sim
                .act_now(
                    x.ids[0],
                    "Проверка времени",
                    vec![Primitive::SpendTime {
                        activity: Activity::Relax,
                        minutes: duration,
                    }],
                    SimTime(when),
                )
                .unwrap();
            assert!(taken[0].ok);
            assert_eq!(taken[0].minutes, duration);
        }
        sim.run_until(SimTime(1335)).unwrap();
        drop(sim);
        let a = x.owner(0);
        let t = ready(&a, &x.owner(1));
        issue(&a, run(t), reason);
    }
}
#[test]
fn profiles_of_minors_and_real_people_are_unavailable() {
    use aiworld_core::{casting::CastBrief, model::Sex, sim::PersonSpec};
    let x = Temp::new(0);
    let mut sim = Sim::open_saved(&x.db, pack(), brain()).unwrap();
    for (age, real) in [(17, false), (31, true)] {
        let id = sim
            .add_person(PersonSpec {
                name: "Синтетический контроль".into(),
                age,
                sex: Sex::Female,
                district: None,
                profession: None,
                cash_uah: None,
                traits: None,
                real,
                brief: CastBrief::Realistic,
                about: String::new(),
            })
            .unwrap();
        let o = Owner::open(&x.db, &x.p, id, true).unwrap();
        assert!(o.desk(0).is_err());
        assert!(o.personal().is_err());
        assert!(o.proposal().is_err());
    }
}
