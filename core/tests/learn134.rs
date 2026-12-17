//! Course boundary regressions. Clock-only tests use a test fixture; for the
//! actual scheduler and published post see lab/internet-2027/134-learn.
use aiworld_core::{
    learn::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    store::Store,
};
use rusqlite::Connection;
use std::path::{Path, PathBuf};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Fixture {
    db: PathBuf,
    pupil: u32,
    teacher: u32,
}
impl Fixture {
    fn new(tag: &str) -> Self {
        let db = std::env::temp_dir().join(format!("learn134-{}-{tag}.db", std::process::id()));
        let s = Sim::create(&db, pack(), 13421, 24, brain()).unwrap();
        let mut users = s
            .world
            .residents
            .values()
            .filter(|r| r.alive && !r.real && r.age(s.world.now) >= 18 && r.cash_minor > 5000);
        let pupil = users.next().unwrap().id;
        let teacher = users.next().unwrap().id;
        s.store.meta_set("now", "1260").unwrap();
        Self { db, pupil, teacher }
    }
    fn owner(&self, actor: u32) -> FileOwner {
        FileOwner::open(&self.db, &pack(), actor, true).unwrap()
    }
    fn open(&self) -> Sim {
        Sim::open_saved(&self.db, pack(), brain()).unwrap()
    }
    fn at(&self, minute: i64) {
        Store::open(&self.db)
            .unwrap()
            .meta_set("now", &minute.to_string())
            .unwrap()
    }
    fn publish(&self) -> i64 {
        let teacher = self.owner(self.teacher);
        let x = teacher
            .submit(request(&teacher, "publish", publish(345)))
            .unwrap();
        assert!(x.accepted, "{}", x.reason);
        x.receipt.unwrap().course
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.db);
    }
}
fn request(owner: &FileOwner, id: &str, action: Action) -> Request {
    let d = owner.desk().unwrap();
    Request {
        actor: d.actor,
        expected_revision: d.revision,
        expected_minute: d.now_minute,
        world_id: d.world_id,
        request_id: id.into(),
        action,
    }
}
fn submit(course: i64, module: u8, copy: &str, quoted_minor: i64) -> Action {
    Action::Submit {
        course,
        module,
        copy: copy.into(),
        quoted_minor,
    }
}
fn publish(fee_minor: i64) -> Action {
    Action::Publish {
        brief: Brief {
            title: "Лекция в студии".into(),
            places: 40,
            taken: 10,
            ticket_minor: 755,
            fee_minor,
        },
    }
}
fn first() -> Action {
    submit(1, 1, "Свободно: 25", 0)
}
#[test]
fn heading_is_not_study_and_off_is_closed() {
    let f = Fixture::new("off");
    let before = f.open().world.digest();
    assert!(FileOwner::open(&f.db, &pack(), f.pupil, false).is_err());
    let o = f.owner(f.pupil);
    let titles = o.titles().unwrap();
    assert_eq!(titles.len(), 2);
    assert!(!titles[&1].contains("Свободно:"));
    let d = o.desk().unwrap();
    assert_eq!(d.cards.len(), 2);
    assert_eq!(d.cards[0].course.service_key, "khan_academy");
    assert_eq!(d.cards[1].course.service_key, "coursera");
    assert_ne!(d.cards[0].course.platform, d.cards[1].course.platform);
    assert_eq!(d.cards[0].modules, 2);
    assert_eq!(d.cards[0].next_exercise, d.cards[1].next_exercise);
    assert_ne!(d.cards[0].next_lesson, d.cards[1].next_lesson);
    for c in &d.cards {
        assert!(!c.next_lesson.as_ref().unwrap().contains("Свободно: 25"));
    }
    assert_eq!(o.desk().unwrap().revision, d.revision);
    assert_eq!(f.open().world.digest(), before);
}
#[test]
fn no_credit_for_mistake_or_skipping_and_no_immediate_retry() {
    let f = Fixture::new("incorrect");
    let o = f.owner(f.pupil);
    let d = o.desk().unwrap();
    let skip = submit(1, 2, "За двоих: 246,90 грн", 0);
    assert_eq!(
        o.submit(request(&o, "skip", skip)).unwrap().reason,
        "WrongStep"
    );
    let wrong = o
        .submit(request(&o, "wrong", submit(1, 1, "Свободно: 36", 0)))
        .unwrap();
    assert_eq!(wrong.receipt.unwrap().passed, Some(false));
    assert_eq!((wrong.cost_minutes, wrong.amount_minor), (30, 0));
    assert_eq!(o.desk().unwrap().writing, d.writing);
    assert_eq!(
        o.submit(request(&o, "busy", first())).unwrap().reason,
        "Busy"
    );
    assert!(
        f.open().world.paths[&f.pupil]
            .skills
            .get("writing")
            .is_none()
    );
    f.at(2700);
    assert!(o.submit(request(&o, "again", first())).unwrap().accepted);
}
#[test]
fn same_seed_copies_different_actors_and_rekeyed_commands() {
    let f = Fixture::new("one");
    let other = Fixture::new("two");
    let o = f.owner(f.pupil);
    let q = request(&o, "one", first());
    assert!(!other.owner(f.pupil).submit(q.clone()).unwrap().accepted);
    assert!(!f.owner(f.teacher).submit(q.clone()).unwrap().accepted);
    assert!(o.submit(q.clone()).unwrap().accepted);
    let mut bad = q.clone();
    bad.action = publish(40);
    assert_eq!(o.submit(bad).unwrap().reason, "Conflict");
    let mut changed = q;
    changed.request_id = "another".into();
    assert_eq!(o.submit(changed).unwrap().reason, "Stale");
}
#[test]
fn late_quote_and_cancel_cannot_lose_progress_or_double_charge() {
    let f = Fixture::new("paid");
    let course = f.publish();
    let o = f.owner(f.pupil);
    let balance = || {
        let s = f.open();
        (
            s.world.residents[&f.pupil].cash_minor,
            s.world.residents[&f.teacher].cash_minor,
        )
    };
    let (a, b) = balance();
    assert_eq!(
        o.submit(request(&o, "low", submit(course, 1, "Свободно: 30", 344)))
            .unwrap()
            .reason,
        "PriceChanged"
    );
    let q = request(&o, "paid", submit(course, 1, "Свободно: 30", 345));
    let got = o.submit(q.clone()).unwrap();
    assert_eq!(got.amount_minor, 345);
    assert_eq!(balance(), (a - 345, b + 345));
    let pause = o
        .submit(request(&o, "pause", Action::Pause { course }))
        .unwrap();
    assert!(pause.accepted);
    f.at(1260 + 7 * 1440);
    let o = f.owner(f.pupil);
    assert_eq!(
        o.submit(request(
            &o,
            "paused",
            submit(course, 2, "За двоих: 15,10 грн", 0)
        ))
        .unwrap()
        .reason,
        "WrongStep"
    );
    assert!(
        o.submit(request(&o, "resume", Action::Resume { course }))
            .unwrap()
            .accepted
    );
    let done = o
        .submit(request(
            &o,
            "done",
            submit(course, 2, "За двоих: 15,10 грн", 0),
        ))
        .unwrap();
    let p = done.receipt.unwrap().progress.unwrap();
    assert_eq!((p.passed, p.attempts, p.paid_minor), (2, 2, 345));
    assert!(p.completed_at.is_some());
    let retry = o.submit(q).unwrap();
    assert_eq!(retry.receipt, got.receipt);
    assert_eq!(
        (
            retry.reason.as_str(),
            retry.amount_minor,
            retry.cost_minutes
        ),
        ("Replayed", 0, 0)
    );
    assert_eq!(balance(), (a - 345, b + 345));
    assert!(
        !o.submit(request(
            &o,
            "after",
            submit(course, 2, "За двоих: 15,10 грн", 0)
        ))
        .unwrap()
        .accepted
    );
}
#[test]
fn closure_and_teacher_are_not_purchases() {
    let f = Fixture::new("close");
    let c = f.publish();
    let o = f.owner(f.pupil);
    let t = f.owner(f.teacher);
    assert!(
        !o.submit(request(&o, "misuse", Action::Close { course: c }))
            .unwrap()
            .accepted
    );
    assert!(
        !t.submit(request(&t, "self", submit(c, 1, "Свободно: 30", 345)))
            .unwrap()
            .accepted
    );
    let old = request(&o, "old", submit(c, 1, "Свободно: 30", 345));
    assert!(
        t.submit(request(&t, "close", Action::Close { course: c }))
            .unwrap()
            .accepted
    );
    assert_eq!(o.submit(old).unwrap().reason, "Stale");
    assert_eq!(o.desk().unwrap().cards.len(), 2);
    assert!(
        !o.submit(request(&o, "new", submit(c, 1, "Свободно: 30", 345)))
            .unwrap()
            .accepted
    );
}
#[test]
fn injection_of_extra_credit_is_rejected_by_both_replays() {
    let f = Fixture::new("mutate");
    let o = f.owner(f.pupil);
    assert!(o.submit(request(&o, "good", first())).unwrap().accepted);
    let c = Connection::open(&f.db).unwrap();
    assert_eq!(c.execute("UPDATE events SET payload=json_set(payload,'$.record.receipt.amount_minor',1) WHERE kind='learn_v1'",[]).unwrap(),1);
    assert!(Sim::open_saved(&f.db, pack(), brain()).is_err());
    assert!(Sim::open(&f.db, pack(), brain()).is_err());
    assert!(o.desk().is_err());
}
#[test]
fn trigger_failure_leaves_neither_transfer_nor_grade() {
    let f = Fixture::new("failure");
    let c = f.publish();
    let o = f.owner(f.pupil);
    let q = request(&o, "buy", submit(c, 1, "Свободно: 30", 345));
    let before = f.open().world.digest();
    let db = Connection::open(&f.db).unwrap();
    db.execute_batch(
        "CREATE TRIGGER stop BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'stop'); END",
    )
    .unwrap();
    assert!(o.submit(q.clone()).is_err());
    assert_eq!(before, f.open().world.digest());
    db.execute_batch("DROP TRIGGER stop").unwrap();
    assert_eq!(o.submit(q).unwrap().amount_minor, 345);
}
#[test]
fn time_alone_can_stale_the_view_and_drafts_are_read_only() {
    let f = Fixture::new("clock");
    let o = f.owner(f.pupil);
    let q = request(&o, "old", first());
    f.at(1261);
    assert_eq!(o.submit(q).unwrap().reason, "Stale");
    f.at(0);
    assert_eq!(
        o.submit(request(&o, "night", first())).unwrap().reason,
        "Asleep"
    );
    Store::open(&f.db)
        .unwrap()
        .meta_set("studio", "pending")
        .unwrap();
    assert!(o.desk().is_err());
}
#[test]
fn malformed_program_and_answer_fail_closed() {
    let f = Fixture::new("bounds");
    let o = f.owner(f.pupil);
    let before = o.desk().unwrap().revision;
    for action in [
        publish(-1),
        publish(i64::MAX),
        submit(1, 1, "", 0),
        submit(1, 1, "Чужая\nстрока", 0),
        submit(i64::MAX, 1, "x", 0),
    ] {
        assert!(!o.submit(request(&o, "bad", action)).unwrap().accepted);
    }
    assert_eq!(before, o.desk().unwrap().revision);
}

#[test]
fn completed_work_is_not_an_extra_simultaneous_action() {
    use aiworld_core::model::Primitive;
    let f = Fixture::new("simultaneous");
    let o = f.owner(f.pupil);
    assert!(o.submit(request(&o, "checked", first())).unwrap().accepted);
    let mut sim = f.open();
    let post = Primitive::Post {
        text: "Афиша".into(),
        topic: "culture".into(),
    };
    let now = sim.world.now;
    assert!(
        !sim.act_now(f.pupil, "афиша", vec![post.clone()], now.plus_minutes(29))
            .unwrap()[0]
            .ok
    );
    assert!(
        sim.act_now(f.pupil, "афиша", vec![post], now.plus_minutes(30))
            .unwrap()[0]
            .ok
    );
}
#[test]
fn receipt_cannot_be_relabelled_as_a_public_record() {
    let f = Fixture::new("label");
    let o = f.owner(f.pupil);
    assert!(o.submit(request(&o, "session", first())).unwrap().accepted);
    let db = Connection::open(&f.db).unwrap();
    db.execute(
        "UPDATE events SET kind='effects',subject=7 WHERE kind='learn_v1'",
        [],
    )
    .unwrap();
    assert!(o.desk().is_err());
    assert!(Sim::open_saved(&f.db, pack(), brain()).is_err());
}
#[test]
fn no_leak_of_an_unpublished_assignment_after_first_pass() {
    let f = Fixture::new("removed");
    let c = f.publish();
    let o = f.owner(f.pupil);
    let t = f.owner(f.teacher);
    assert!(
        o.submit(request(&o, "study", submit(c, 1, "Свободно: 30", 345)))
            .unwrap()
            .accepted
    );
    assert!(
        t.submit(request(&t, "withdraw", Action::Close { course: c }))
            .unwrap()
            .accepted
    );
    let d = o.desk().unwrap();
    assert!(!o.titles().unwrap().contains_key(&c));
    let item = d.cards.iter().find(|x| x.course.id == c).unwrap();
    assert!(!item.open && item.next_exercise.is_none() && item.course.teacher.is_none());
    assert!(item.next_lesson.is_none());
    assert_eq!(item.progress.paid_minor, 345);
    assert!(
        serde_json::to_value(item).unwrap()["course"]
            .get("brief")
            .is_none()
    );
    assert!(
        !serde_json::to_string(&d)
            .unwrap()
            .contains("Лекция в студии")
    );
}

#[test]
fn one_kopeck_short_leaves_time_and_funds_for_a_free_alternative() {
    use aiworld_core::model::GodOp;
    let f = Fixture::new("short");
    let c = f.publish();
    f.open()
        .god(
            vec![f.pupil],
            vec![GodOp::SetCash { uah: 3.44 }],
            "Контрольный кошелёк",
        )
        .unwrap();
    let o = f.owner(f.pupil);
    let before = f.open().world.digest();
    let denied = o
        .submit(request(&o, "debit", submit(c, 1, "Свободно: 30", 345)))
        .unwrap();
    assert_eq!(denied.reason, "InsufficientFunds");
    assert_eq!((denied.amount_minor, denied.cost_minutes), (0, 0));
    assert_eq!(before, f.open().world.digest());
    let free = o.submit(request(&o, "free", first())).unwrap();
    assert_eq!(
        (free.accepted, free.amount_minor, free.cost_minutes),
        (true, 0, 30)
    );
    assert_eq!(f.open().world.residents[&f.pupil].cash_minor, 344);
}

#[test]
fn simultaneous_paid_commands_cannot_charge_twice() {
    use std::sync::{Arc, Barrier};
    let f = Fixture::new("race");
    let c = f.publish();
    let o = f.owner(f.pupil);
    let before = f.open().world.residents[&f.pupil].cash_minor;
    let q = request(&o, "payment", submit(c, 1, "Свободно: 30", 345));
    let gate = Arc::new(Barrier::new(2));
    let workers: Vec<_> = (0..2)
        .map(|_| {
            let q = q.clone();
            let gate = gate.clone();
            let handle = f.owner(f.pupil);
            std::thread::spawn(move || {
                gate.wait();
                handle.submit(q)
            })
        })
        .collect();
    let mut paid = 0;
    for worker in workers {
        match worker.join().unwrap() {
            Ok(r) => {
                assert!(r.accepted);
                paid += r.amount_minor;
            }
            // WAL can reject a competing reader promoted to a writer.
            Err(e) => assert!(e.to_string().contains("locked"), "{e:?}"),
        }
    }
    assert_eq!(paid, 345);
    let retried = o.submit(q).unwrap();
    assert_eq!(
        (retried.reason.as_str(), retried.amount_minor),
        ("Replayed", 0)
    );
    assert_eq!(f.open().world.residents[&f.pupil].cash_minor, before - 345);
    assert_eq!(o.desk().unwrap().cards.last().unwrap().progress.attempts, 1);
}
