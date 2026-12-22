use aiworld_core::{
    civic::{Action, Channel, Comment, Request, Service, slots},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use rusqlite::Connection;
use serde_json::Value;
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};
static NEXT: AtomicU32 = AtomicU32::new(1);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let p = std::env::temp_dir().join(format!(
            "civic162-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&p).unwrap();
        Self(p)
    }
    fn db(&self) -> PathBuf {
        self.0.join("world.db")
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn seed() -> u64 {
    std::env::var("CIVIC_TEST_SEED")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(16201)
}
fn start(d: &Temp) -> Sim {
    Sim::create(&d.db(), pack(), seed(), 18, brain()).unwrap()
}
fn open(d: &Temp) -> Sim {
    Sim::open_saved(&d.db(), pack(), brain()).unwrap()
}
fn ids(s: &Sim) -> Vec<u32> {
    s.civic_view("local", None).unwrap()["actors"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v["id"].as_u64().unwrap() as u32)
        .collect()
}
const TOOL: Service = Service::ToolLibrary;
const REPAIR: Service = Service::RepairDesk;
fn req(s: &Sim, actor: u32, service: Service, action: Action) -> Request {
    Request {
        world_id: "local".into(),
        request_id: format!("civic-id-{}", NEXT.fetch_add(1, Ordering::Relaxed)),
        actor,
        service,
        expected_minute: s.world.now.0,
        expected_revision: s.store.civic_head().unwrap(),
        action,
    }
}
fn ok(s: &mut Sim, a: u32, srv: Service, op: Action) -> Value {
    let q = req(s, a, srv, op);
    s.civic_command("local", q).unwrap()
}
fn reject(s: &mut Sim, a: u32, srv: Service, op: Action, why: &str) {
    let q = req(s, a, srv, op);
    let before = (s.store.civic_head().unwrap(), s.world.digest());
    let e = s.civic_command("local", q).unwrap_err();
    assert!(e.to_string().contains(why), "{e}");
    assert_eq!(before, (s.store.civic_head().unwrap(), s.world.digest()));
}
fn apply(slot: i64, channel: Channel) -> Action {
    Action::Apply { slot, channel }
}
fn desk(s: &Sim, a: u32) -> Value {
    s.civic_view("local", Some(a)).unwrap()["desk"].clone()
}
#[test]
fn shared_queues_budget_and_explicit_timed_visit() {
    let d = Temp::new();
    let mut s = start(&d);
    let people = ids(&s);
    let (a, b, c) = (people[0], people[1], people[2]);
    let at = slots(s.world.now.0)[0];
    let before = s.civic_view("local", None).unwrap();
    let first = ok(&mut s, a, TOOL, apply(at, Channel::Portal));
    let ticket = first["ticket"].as_i64().unwrap();
    assert_eq!(
        ok(&mut s, a, TOOL, apply(at, Channel::InPerson))["ticket"],
        ticket
    );
    assert_eq!(desk(&s, a).as_array().unwrap().len(), 1);
    let standby = ok(&mut s, b, TOOL, apply(at, Channel::InPerson));
    assert_eq!(standby["effect"], "queued");
    assert_eq!(desk(&s, b)[0]["status"], "waiting");
    reject(&mut s, c, TOOL, apply(at, Channel::Portal), "заполнены");
    reject(
        &mut s,
        b,
        REPAIR,
        apply(at, Channel::Portal),
        "на это время",
    );
    reject(&mut s, b, TOOL, Action::Attend { ticket }, "личная");
    assert!(s.world.civic.overlaps(a, at - 1, 2));
    assert!(!s.world.civic.overlaps(a, at - 1, 1));
    assert!(s.world.civic.overlaps(b, at, 30));
    for svc in [TOOL, REPAIR] {
        ok(&mut s, a, svc, Action::Propose);
        reject(&mut s, 0, svc, Action::Fund, "мнение");
        ok(
            &mut s,
            b,
            svc,
            Action::Discuss {
                point: Comment::MoreHours,
            },
        );
    }
    let after_post = s.civic_view("local", None).unwrap();
    assert_eq!(after_post["services"][0]["capacity"], 1);
    assert_eq!(before["budget_minor"], after_post["budget_minor"]);
    reject(&mut s, a, TOOL, Action::Fund, "учреждение");
    ok(&mut s, 0, TOOL, Action::Fund);
    reject(&mut s, 0, REPAIR, Action::Fund, "не хватает");
    let approved = s.civic_view("local", None).unwrap();
    assert_eq!(approved["budget_minor"], 2500);
    assert_eq!(approved["services"][0]["capacity"], 2);
    assert_eq!(approved["services"][1]["capacity"], 1);
    assert_eq!(desk(&s, b)[0]["status"], "booked");
    let target = standby["ticket"].as_i64().unwrap();
    reject(
        &mut s,
        b,
        TOOL,
        Action::Attend { ticket: target },
        "текущее время",
    );
    drop(s);
    let mut s = open(&d);
    let to = s
        .civic_arrival_target(
            "local",
            "local",
            b,
            target,
            s.store.civic_head().unwrap(),
            s.world.now.0,
        )
        .unwrap();
    s.run_until(SimTime(to)).unwrap();
    assert_eq!(desk(&s, b)[0]["status"], "booked");
    ok(&mut s, b, TOOL, Action::Attend { ticket: target });
    assert_eq!(desk(&s, b)[0]["status"], "in_service");
    s.run_until(SimTime(at + 31)).unwrap();
    assert_eq!(desk(&s, b)[0]["status"], "attended");
    assert_eq!(desk(&s, a)[0]["status"], "expired");
    let dig = s.world.digest();
    drop(s);
    let s = open(&d);
    assert_eq!(s.world.digest(), dig);
    assert!(s.civic_view("local", None).unwrap()["desk"].is_null());
    let conn = Connection::open(d.db()).unwrap();
    let visits: i64 = conn
        .query_row(
            "SELECT count(*) FROM events WHERE kind='civic' AND json_extract(payload,'$.record.effect')='attended'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(visits, 1);
}
#[test]
fn same_request_and_recovery_through_real_sqlite_failures() {
    let d = Temp::new();
    let mut s = start(&d);
    let a = ids(&s)[0];
    let at = slots(s.world.now.0)[0];
    let q = req(&s, a, TOOL, apply(at, Channel::Portal));
    let base = s.world.digest();
    let conn = Connection::open(d.db()).unwrap();
    conn.execute_batch("CREATE TRIGGER controlled_failure BEFORE INSERT ON events WHEN new.kind='civic' BEGIN SELECT RAISE(ABORT,'controlled failure'); END;").unwrap();
    assert!(
        s.civic_command("local", q.clone())
            .unwrap_err()
            .to_string()
            .contains("controlled failure")
    );
    assert_eq!(s.store.civic_head().unwrap(), q.expected_revision);
    assert_eq!(s.world.digest(), base);
    conn.execute_batch("DROP TRIGGER controlled_failure")
        .unwrap();
    let r = s.civic_command("local", q.clone()).unwrap();
    drop(s);
    let mut s = open(&d);
    let rr = s.civic_command("local", q.clone()).unwrap();
    assert_eq!(r["revision"], rr["revision"]);
    assert_eq!(rr["replayed"], true);
    assert!(s.civic_command("another", q.clone()).is_err());
    let mut mismatch = q.clone();
    mismatch.service = REPAIR;
    assert!(
        s.civic_command("local", mismatch)
            .unwrap_err()
            .to_string()
            .contains("Ключ")
    );
    let mut stale = q.clone();
    stale.request_id = "old-terms".into();
    assert!(
        s.civic_command("local", stale)
            .unwrap_err()
            .to_string()
            .contains("Журнал")
    );
    let ticket = r["ticket"].as_i64().unwrap();
    reject(&mut s, a, TOOL, Action::Attend { ticket }, "текущее время");
    ok(&mut s, a, TOOL, Action::Cancel { ticket });
    drop(s);
    let mut s = open(&d);
    s.run_until(SimTime(at + 31)).unwrap();
    assert_eq!(desk(&s, a)[0]["status"], "cancelled");
    drop(s);
    conn.execute(
        "UPDATE events SET payload=json_set(payload,'$.record.effect','funded') WHERE seq=?1",
        [ticket],
    )
    .unwrap();
    assert!(Sim::open_saved(&d.db(), pack(), brain()).is_err());
}
#[test]
fn cancellation_releases_capacity_and_waiter_and_no_private_desk_by_default() {
    let d = Temp::new();
    let mut s = start(&d);
    let p = ids(&s);
    let at = slots(s.world.now.0)[0];
    let t = ok(&mut s, p[0], TOOL, apply(at, Channel::InPerson))["ticket"]
        .as_i64()
        .unwrap();
    ok(&mut s, p[1], TOOL, apply(at, Channel::Portal));
    reject(&mut s, p[1], TOOL, Action::Cancel { ticket: t }, "личная");
    reject(
        &mut s,
        p[2],
        REPAIR,
        apply(i64::MAX, Channel::Portal),
        "интервалов",
    );
    ok(&mut s, p[0], TOOL, Action::Cancel { ticket: t });
    assert_eq!(desk(&s, p[1])[0]["status"], "booked");
    assert!(!s.world.civic.overlaps(p[0], at, 30));
    ok(&mut s, p[2], TOOL, apply(at, Channel::InPerson));
    assert_eq!(desk(&s, p[2])[0]["status"], "waiting");
    let public = s.civic_view("local", None).unwrap();
    assert!(public["desk"].is_null());
    assert_eq!(public["services"][0]["slots"][0]["waiting"], 1);
}
#[test]
fn stale_process_and_corrupt_index_are_not_accepted() {
    let d = Temp::new();
    let mut s = start(&d);
    let mut other = open(&d);
    let a = ids(&s)[0];
    let at = slots(0)[0];
    let r = ok(&mut s, a, TOOL, apply(at, Channel::Portal));
    assert!(other.civic_view("local", None).is_err());
    let mut q = req(&s, a, REPAIR, apply(at, Channel::Portal));
    q.expected_revision = s.store.civic_head().unwrap();
    assert!(
        other
            .civic_command("local", q)
            .unwrap_err()
            .to_string()
            .contains("другом процессе")
    );
    drop(s);
    drop(other);
    let conn = Connection::open(d.db()).unwrap();
    conn.execute(
        "update events set kind='god' where seq=?1",
        [r["ticket"].as_i64().unwrap()],
    )
    .unwrap();
    assert!(open(&d).civic_view("local", None).is_err());
}

#[test]
fn replay_same_commands_on_same_seed_and_unaffected_control() {
    let ds = [Temp::new(), Temp::new(), Temp::new()];
    let worlds = ds.iter().map(start).collect::<Vec<_>>();
    let mut digests = Vec::new();
    let mut original_cash = None;
    for (i, mut s) in worlds.into_iter().enumerate() {
        let who = ids(&s)[0];
        let at = slots(s.world.now.0)[0];
        let cash = s.world.residents[&who].cash_minor;
        if let Some(v) = original_cash {
            assert_eq!(cash, v)
        } else {
            original_cash = Some(cash)
        }
        if i < 2 {
            let mut q = req(&s, who, TOOL, apply(at, Channel::Portal));
            q.request_id = "same-scenario:book".into();
            let t = s.civic_command("local", q).unwrap()["ticket"]
                .as_i64()
                .unwrap();
            s.run_until(SimTime(at)).unwrap();
            let mut q = req(&s, who, TOOL, Action::Attend { ticket: t });
            q.request_id = "same-scenario:attend".into();
            s.civic_command("local", q).unwrap();
        }
        s.run_until(SimTime(at + 31)).unwrap();
        assert_eq!(s.civic_view("local", None).unwrap()["budget_minor"], 10_000);
        digests.push((s.world.digest(), s.store.civic_head().unwrap()));
        if i < 2 {
            assert_eq!(desk(&s, who)[0]["status"], "attended");
        } else {
            assert_eq!(desk(&s, who).as_array().unwrap().len(), 0);
        }
        let expected = s.world.digest();
        drop(s);
        assert_eq!(open(&ds[i]).world.digest(), expected);
    }
    assert_eq!(digests[0], digests[1]);
    assert_ne!(digests[0], digests[2]);
    println!(
        "seed={} controlled_digest={:016x} control={:016x} event_heads={:?}",
        seed(),
        digests[0].0,
        digests[2].0,
        digests.iter().map(|x| x.1).collect::<Vec<_>>()
    );
}

#[test]
fn exact_start_late_refusal_and_full_interval_survive_reopen() {
    let d = Temp::new();
    let mut s = start(&d);
    let p = ids(&s);
    let at = slots(s.world.now.0)[0];
    let a = ok(&mut s, p[0], TOOL, apply(at, Channel::Portal))["ticket"].as_i64().unwrap();
    let b = ok(&mut s, p[1], REPAIR, apply(at, Channel::InPerson))["ticket"].as_i64().unwrap();
    s.run_until(SimTime(at)).unwrap();
    let q = req(&s,p[0],TOOL,Action::Attend{ticket:a});
    let receipt=s.civic_command("local",q.clone()).unwrap();
    assert_eq!(desk(&s,p[0])[0]["status"],"in_service");
    assert_eq!(desk(&s,p[1])[0]["status"],"booked");
    s.run_until(SimTime(at+29)).unwrap();
    drop(s);
    let mut s=open(&d);
    assert_eq!(desk(&s,p[0])[0]["status"],"in_service");
    assert!(s.world.civic.overlaps(p[0],at+29,1));
    assert_eq!(desk(&s,p[1])[0]["status"],"expired");
    reject(&mut s,p[1],REPAIR,Action::Attend{ticket:b},"назначенную минуту");
    let replay=s.civic_command("local",q).unwrap();
    assert_eq!(replay["revision"],receipt["revision"]);
    assert_eq!(replay["replayed"],true);
    s.run_until(SimTime(at+30)).unwrap();
    drop(s);
    let mut s=open(&d);
    assert_eq!(desk(&s,p[0])[0]["status"],"attended");
    assert!(!s.world.civic.overlaps(p[0],at+30,1));
    assert_eq!(desk(&s,p[1])[0]["status"],"expired");
    reject(&mut s,p[1],REPAIR,Action::Attend{ticket:b},"назначенную минуту");
}

#[test]
fn historic_draft_late_receipt_keeps_its_actual_duration() {
    use aiworld_core::civic::{Effect, Record};
    use aiworld_core::events::Event;
    let d = Temp::new();
    let mut s = start(&d);
    let a = ids(&s)[0];
    let at = slots(s.world.now.0)[0];
    let t = ok(&mut s, a, TOOL, apply(at, Channel::Portal))["ticket"].as_i64().unwrap();
    s.run_until(SimTime(at + 29)).unwrap();
    let old = req(&s, a, TOOL, Action::Attend { ticket: t });
    assert!(s.civic_command("local", old.clone()).is_err());
    // Fixture in the previous draft's historical receipt format. No live command can create it.
    let seq = old.expected_revision + 1;
    s.store.append(SimTime(at + 29), &Event::Civic { record: Box::new(Record {
        seq, request: old, effect: Effect::Attended
    }) }).unwrap();
    drop(s);
    let mut s = open(&d);
    s.run_until(SimTime(at + 30)).unwrap();
    assert_eq!(desk(&s, a)[0]["status"], "in_service");
    s.run_until(SimTime(at + 58)).unwrap();
    assert!(s.world.civic.overlaps(a, at + 58, 1));
    assert_eq!(desk(&s, a)[0]["status"], "in_service");
    s.run_until(SimTime(at + 59)).unwrap();
    drop(s);
    let s = open(&d);
    assert!(!s.world.civic.overlaps(a, at + 59, 1));
    assert_eq!(desk(&s, a)[0]["status"], "attended");
}
