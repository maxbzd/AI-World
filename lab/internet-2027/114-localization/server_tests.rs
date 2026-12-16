use super::*;
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
};
use std::path::Path;

fn create() -> (tempfile::TempDir, Sim) {
    let dir = tempfile::tempdir().unwrap();
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let mut sim = Sim::create(
        &dir.path().join("probe.db"),
        Pack::load(&root).unwrap(),
        11401,
        24,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap();
    for (id, p) in [
        (
            1,
            Primitive::Message {
                to: 2,
                text: "never_show_DM".into(),
            },
        ),
        (
            1,
            Primitive::Post {
                text: "Варшава · Зіна: Майстерня відкрита. Цена: 12,50 zł".into(),
                topic: "#Киев".into(),
            },
        ),
        (
            2,
            Primitive::Post {
                text: "Київ · Magda: Pracownia nie jest otwarta. Cena: 23 PLN".into(),
                topic: "Варшава".into(),
            },
        ),
    ] {
        let actions = sim.act_now(id, "test", vec![p], sim.world.now).unwrap();
        assert!(actions[0].ok);
    }
    (dir, sim)
}

fn read(sim: &Sim, body: Value, mode: Mode) -> Result<Value, Rejection> {
    project(sim, "w-a", mode, serde_json::from_value(body).unwrap())
}
fn body() -> Value {
    json!({"world_id":"w-a","reader":2,"region":"warsaw","language":"mixed","query":"ЗІНА"})
}

#[test]
fn cross_filter_recheck_and_replay() {
    let (_dir, mut s) = create();
    let before = s.store.load_events().unwrap();
    let a = read(&s, body(), Mode::Local).unwrap();
    assert_eq!(a["rows"].as_array().unwrap().len(), 1);
    let row = &a["rows"][0];
    assert_eq!(row["source"]["author"], 1);
    assert!(row.get("translation").is_none());
    let mut tr = body();
    let mut pin = row["source"].clone();
    pin["revision"] = a["revision"].clone();
    pin["target"] = json!("pl");
    tr["translate"] = pin;
    let b = read(&s, tr.clone(), Mode::Local).unwrap();
    assert_eq!(
        b["rows"][0]["translation"]["text"],
        "Варшава · Зіна: Pracownia jest otwarta. Cena: 12,50 zł"
    );
    assert_eq!(b["amount_minor"], 0);
    assert_eq!(b["cost_minutes"], 0);
    assert_eq!(b, read(&s, tr.clone(), Mode::Local).unwrap());
    assert_eq!(before, s.store.load_events().unwrap());
    let denied = read(&s, tr.clone(), Mode::Original).unwrap();
    assert_eq!(
        denied["rows"][0]["translation"],
        json!({"status":"unavailable"})
    );
    for field in [
        "author",
        "app_id",
        "version",
        "post_id",
        "revision",
        "published_minute",
    ] {
        let mut changed = tr.clone();
        changed["translate"][field] = json!(98);
        assert!(read(&s, changed, Mode::Local).is_err());
    }
    s.act_now(
        3,
        "test",
        vec![Primitive::Post {
            text: "Київ".into(),
            topic: "".into(),
        }],
        s.world.now,
    )
    .unwrap();
    assert!(read(&s, tr, Mode::Local).is_err());
}

#[test]
fn no_private_or_future_hits_no_substitution() {
    let (_dir, mut s) = create();
    let all = json!({"world_id":"w-a"});
    let result = read(&s, all.clone(), Mode::Local).unwrap();
    assert_eq!(result["rows"].as_array().unwrap().len(), 2);
    assert!(!result.to_string().contains("never_show_DM"));
    for query in ["#Киев", "never_show_DM"] {
        let r = read(&s, json!({"world_id":"w-a","query":query}), Mode::Local).unwrap();
        assert_eq!(r["rows"], json!([]));
    }
    assert!(read(&s, json!({"world_id":"w-b"}), Mode::Local).is_err());
    assert!(read(&s, json!({"world_id":"w-a","reader":9999}), Mode::Local).is_err());
    assert!(serde_json::from_value::<Lookup>(json!({"world_id":"w-a","text":"forged"})).is_err());
    assert!(read(&s, all.clone(), Mode::Off).is_err());
    s.world.posts[0].at = s.world.now.plus_days(1);
    assert_eq!(read(&s, body(), Mode::Local).unwrap()["rows"], json!([]));
    s.world.residents.get_mut(&1).unwrap().real = true;
    assert!(read(&s, all, Mode::Local).is_err());
}

#[test]
fn no_partial_snapshots_or_v7_fallback() {
    let (dir, s) = create();
    s.store.begin().unwrap();
    assert!(read(&s, body(), Mode::Local).is_err());
    s.store.rollback().unwrap();
    assert!(read(&s, body(), Mode::Local).is_ok());
    s.store.meta_set("studio", "pending").unwrap();
    assert!(read(&s, body(), Mode::Local).is_err());
    s.store.meta_set("studio", "complete").unwrap();
    let conn = rusqlite::Connection::open(dir.path().join("probe.db")).unwrap();
    conn.execute(
        "INSERT INTO events(t,kind,payload) VALUES(0,'boundary_v7','{}')",
        [],
    )
    .unwrap();
    assert!(read(&s, body(), Mode::Local).is_err());
}

#[test]
fn skills_are_scoped_to_the_selected_reader() {
    let (_dir, mut s) = create();
    let r = s.world.residents.get_mut(&2).unwrap();
    r.languages = std::collections::BTreeMap::from([
        ("ru".into(), 0.59),
        ("uk".into(), 0.6),
        ("en".into(), 1.0),
    ]);
    let out = read(&s, body(), Mode::Local).unwrap();
    assert_eq!(out["skills"], json!({"ru":false,"uk":true,"pl":null}));
    assert_eq!(out["rows"][0]["risk"], "higher");
    let observer = read(&s, json!({"world_id":"w-a"}), Mode::Local).unwrap();
    assert!(observer["skills"].is_null() && observer["rows"][0]["risk"].is_null());
    s.world.residents.get_mut(&2).unwrap().alive = false;
    assert!(read(&s, body(), Mode::Local).is_err());
}
