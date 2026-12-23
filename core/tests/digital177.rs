//! Integration at the native saved-game/judge entry points. No external model.
use aiworld_core::{
    interventions::{self as q, Policy, Service},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
static N: AtomicU64 = AtomicU64::new(0);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let v = std::env::temp_dir().join(format!(
            "aiw177-test-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&v).unwrap();
        Self(v)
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
fn rule() -> Policy {
    Policy {
        service: Service::Public,
        open: true,
        city: None,
        days: 1,
        fee_minor: 300,
        ads: false,
        retention_days: 0,
        recommendation_pct: 0,
    }
}
fn open(dir: &Temp, p: &Policy) -> Sim {
    let src = dir.0.join("source.db");
    drop(Sim::create(&src, pack(), 17777, 12, brain()).unwrap());
    let b = q::preview(&src, "one", p).unwrap();
    let dst = dir.0.join("child.db");
    q::materialize(&src, &dst, "one", p, &b.token).unwrap();
    Sim::open_saved(&dst, pack(), brain()).unwrap()
}
#[test]
fn expiry_survives_restart_and_ordinary_posts_still_work() {
    let dir = Temp::new();
    let mut s = open(&dir, &rule());
    let actor = s.world.alive_ids()[0];
    let now = s.world.now;
    let p = Primitive::Post {
        text: "контрольная публикация".into(),
        topic: "кружок".into(),
    };
    let before = s.world.residents[&actor].cash_minor;
    let a = s
        .act_now(actor, "проверочный пост", vec![p.clone()], now)
        .unwrap();
    assert!(a[0].ok);
    assert_eq!(s.world.residents[&actor].cash_minor, before - 300);
    assert!(
        !s.world
            .digital_route(&s.world.residents[&actor], now)
            .unwrap()
            .ads
    );
    let id = s.world.posts.last().unwrap().id;
    drop(s);
    let mut s = Sim::open_saved(&dir.0.join("child.db"), pack(), brain()).unwrap();
    let post = s.world.posts.iter().find(|p| p.id == id).unwrap();
    for t in [now, now.plus_days(1), now.plus_days(10)] {
        assert!(
            !s.world
                .digital_visible(&s.world.residents[&actor], t, post, false)
        );
    }
    let end = now.plus_days(1);
    assert!(
        s.world
            .digital_route(&s.world.residents[&actor], end)
            .unwrap()
            .ads
    );
    let a = s.act_now(actor, "снова публикую", vec![p], end).unwrap();
    assert!(a[0].ok);
    assert_eq!(a[0].cash_delta_for(actor), 0);
    assert!(a[0].digital_expiry.is_none());
}
#[test]
fn damaged_charge_is_rejected_by_player_reload() {
    let d = Temp::new();
    let mut s = open(&d, &rule());
    let actor = s.world.alive_ids()[0];
    let at = s.world.now;
    s.act_now(
        actor,
        "проверка",
        vec![Primitive::Post {
            text: "проверка".into(),
            topic: "тема".into(),
        }],
        at,
    )
    .unwrap();
    drop(s);
    let path = d.0.join("child.db");
    let c = rusqlite::Connection::open(&path).unwrap();
    let (seq, raw): (i64, String) = c
        .query_row(
            "SELECT seq,payload FROM events WHERE kind='action_resolved' ORDER BY seq DESC LIMIT 1",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .unwrap();
    let mut v: serde_json::Value = serde_json::from_str(&raw).unwrap();
    v["actions"][0]["effects"]
        .as_array_mut()
        .unwrap()
        .push(serde_json::json!([actor, Delta::Cash { amount: -300 }]));
    c.execute(
        "UPDATE events SET payload=?1 WHERE seq=?2",
        rusqlite::params![v.to_string(), seq],
    )
    .unwrap();
    drop(c);
    assert!(Sim::open_saved(&path, pack(), brain()).is_err());
    assert!(Sim::open(&path, pack(), brain()).is_err());
}
#[test]
fn readonly_identity_preview_and_clone_guard() {
    let d = Temp::new();
    let src = d.0.join("a.db");
    drop(Sim::create(&src, pack(), 17779, 8, brain()).unwrap());
    let p = rule();
    let one = q::preview(&src, "first", &p).unwrap();
    let two = q::preview(&src, "second", &p).unwrap();
    assert_ne!(one.token, two.token);
    assert!(q::materialize(&src, &d.0.join("bad"), "second", &p, &one.token).is_err());
    let mut city = p.clone();
    city.city = Some("unknown".into());
    assert!(q::preview(&src, "first", &city).is_err());
    let s = Sim::open_saved(&src, pack(), brain()).unwrap();
    assert_eq!(s.world.now, SimTime(0));
    assert!(s.world.digital_window.is_none());
}
#[test]
fn preview_refuses_unimplemented_side_ledger_and_stale_catalog() {
    let d = Temp::new();
    let src = d.0.join("origin.db");
    drop(Sim::create(&src, pack(), 17780, 8, brain()).unwrap());
    let p = rule();
    let b = q::preview(&src, "origin", &p).unwrap();
    let db = rusqlite::Connection::open(&src).unwrap();
    db.execute(
        "INSERT INTO meta(key,value) VALUES('net97_catalog','{\"version\":1,\"mode\":\"empty\"}')",
        [],
    )
    .unwrap();
    assert_ne!(q::preview(&src, "origin", &p).unwrap().token, b.token);
    db.execute(
        "CREATE TABLE another_game_module(invoice INTEGER NOT NULL)",
        [],
    )
    .unwrap();
    db.execute("INSERT INTO another_game_module VALUES(235)", [])
        .unwrap();
    drop(db);
    assert!(
        q::preview(&src, "origin", &p)
            .err()
            .unwrap()
            .to_string()
            .contains("дополнительный игровой модуль")
    );
}

#[test]
fn city_closure_is_local_half_open_and_replays_actual_public_posts() {
    // Assigned actions, not a claim about natural posting frequency.
    // The fixed generated seed has both Kyiv and foreign residents.
    let dir = Temp::new();
    let src = dir.0.join("source-city.db");
    let seed = 17701;
    let original = Sim::create(&src, pack(), seed, 14, brain()).unwrap();
    let start = original.world.now;
    let kyiv = original.world.residents.values()
        .find(|r| r.city == "kyiv" && r.alive && !r.real && r.age(start) >= 18)
        .expect("the control must have an adult in Kyiv").id;
    let other = original.world.residents.values()
        .find(|r| r.city != "kyiv" && r.alive && !r.real && r.age(start) >= 18)
        .expect("the control must have an adult outside Kyiv").id;
    let other_city = original.world.residents[&other].city.clone();
    drop(original);
    let source_bytes = std::fs::read(&src).unwrap();
    let policy = Policy {
        service: Service::Public,
        open: false,
        city: Some("kyiv".into()),
        days: 30,
        fee_minor: 0,
        ads: false,
        retention_days: 21,
        recommendation_pct: 100,
    };
    let preview = q::preview(&src, "city-control", &policy).unwrap();
    assert!(preview.affected > 0 && preview.affected < preview.residents);
    assert!(preview.cities.contains(&other_city));
    let dst = dir.0.join("city-child.db");
    q::materialize(&src, &dst, "city-control", &policy, &preview.token).unwrap();
    let end = start.plus_days(30);
    assert_eq!(preview.end, end.0);

    fn publish(s: &mut Sim, actor: u32, at: SimTime, expected: bool) {
        let previous = s.world.posts.len();
        let cash = s.world.residents[&actor].cash_minor;
        let actions = s.act_now(actor, "назначенная проверка двух городов", vec![
            Primitive::Post { text: "Контрольная запись".into(), topic: "контроль".into() }
        ], at).unwrap();
        assert_eq!(actions.len(), 1);
        let a = &actions[0];
        assert_eq!(a.ok, expected, "actor {actor} at {at}: {}", a.note);
        let post_receipts: Vec<_> = a.effects.iter().filter_map(|(who, delta)| {
            match delta { Delta::Post { id, .. } => Some((*who, *id)), _ => None }
        }).collect();
        assert_eq!(post_receipts.len(), (expected as usize));
        assert_eq!(s.world.posts.len(), previous + (expected as usize));
        assert_eq!(s.world.residents[&actor].cash_minor, cash);
        assert!(a.digital_service.is_none() && a.digital_expiry.is_none());
        if expected {
            let p = s.world.posts.last().unwrap();
            assert_eq!((p.author, p.id, p.at), (actor, post_receipts[0].1, at));
            assert_eq!(post_receipts[0].0, actor);
            assert!(!s.world.independent_posts.contains(&p.id));
        } else {
            assert!(a.note.starts_with("Публикация недоступна в этом городе"), "{}", a.note);
            assert_eq!(a.minutes, 0);
        }
    }

    // Both actors use the native judge and persisted ActionResolved events in
    // the same copy at the same two times; reopen between sets of probes.
    let mut s = Sim::open_saved(&dst, pack(), brain()).unwrap();
    publish(&mut s, kyiv, start, false);
    publish(&mut s, other, start, true);
    drop(s);
    let mut s = Sim::open_saved(&dst, pack(), brain()).unwrap();
    assert_eq!(s.world.posts.len(), 1);
    publish(&mut s, kyiv, end.plus_minutes(-1), false);
    publish(&mut s, other, end.plus_minutes(-1), true);
    drop(s);

    let mut s = Sim::open_saved(&dst, pack(), brain()).unwrap();
    assert_eq!(s.world.posts.len(), 2);
    publish(&mut s, kyiv, end, true);
    drop(s);
    let mut s = Sim::open_saved(&dst, pack(), brain()).unwrap();
    assert_eq!(s.world.posts.len(), 3);
    publish(&mut s, kyiv, end.plus_days(1), true);
    drop(s);

    let s = Sim::open_saved(&dst, pack(), brain()).unwrap();
    let actual: Vec<_> = s.world.posts.iter().map(|p| (p.author, p.at)).collect();
    assert_eq!(actual, vec![(other, start), (other, end.plus_minutes(-1)),
                            (kyiv, end), (kyiv, end.plus_days(1))]);
    assert_eq!(s.world.residents[&kyiv].city, "kyiv");
    assert_eq!(s.world.residents[&other].city, other_city);
    assert!(s.world.independent_posts.is_empty());
    drop(s);
    // Verify the journal contains both attempted rejections, not only projection.
    let db = rusqlite::Connection::open_with_flags(&dst, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    let mut stmt = db.prepare("SELECT t, payload FROM events WHERE kind='action_resolved' ORDER BY seq").unwrap();
    let rows = stmt.query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?))).unwrap();
    let actual: Vec<_> = rows.map(|r| {
        let (t, raw) = r.unwrap();
        let e: serde_json::Value = serde_json::from_str(&raw).unwrap();
        (e["id"].as_u64().unwrap() as u32, t, e["actions"][0]["ok"].as_bool().unwrap())
    }).collect();
    assert_eq!(actual, vec![(kyiv, start.0, false), (other, start.0, true),
        (kyiv, end.0-1, false), (other, end.0-1, true), (kyiv, end.0, true),
        (kyiv, end.plus_days(1).0, true)]);
    assert_eq!(std::fs::read(&src).unwrap(), source_bytes);
    println!("assigned city control: kyiv={kyiv}, other={other}:{other_city}, window=[{},{}), denied=2, public=4, journal=6, source unchanged", start.0, end.0);
}
