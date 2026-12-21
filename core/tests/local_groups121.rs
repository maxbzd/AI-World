use aiworld_core::{
    local_groups::io,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};
static ID: AtomicU32 = AtomicU32::new(0);
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn fresh() -> (Temp, PathBuf, Sim) {
    let p = std::env::temp_dir().join(format!(
        "aiworld121-{}-{}",
        std::process::id(),
        ID.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir(&p).unwrap();
    let f = p.join("world.db");
    let pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    let sim = Sim::create(
        &f,
        pack,
        121212,
        18,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap();
    (Temp(p), f, sim)
}
fn req(db: &Path, a: u32, key: &str, op: Value) -> Value {
    let v = io::view(db, 0).unwrap();
    json!({"world":v["world"],"revision":v["revision"],"actor":a,"key":key,"action":op})
}
fn act(db: &Path, v: Value) -> anyhow::Result<Value> {
    io::act(db, serde_json::from_value(v)?)
}
fn found(db: &Path) -> Value {
    req(
        db,
        1,
        "create",
        json!({"op":"found","name":"Клуб","surface":"facebook","topic":"garden"}),
    )
}
#[test]
fn duplicate_is_idempotent_and_stale_simulation_fails_closed() {
    let (_d, f, mut sim) = fresh();
    io::switch(&f, true).unwrap();
    let r = found(&f);
    let v = act(&f, r.clone()).unwrap();
    assert_eq!(v["event"], 20);
    assert_eq!(act(&f, r).unwrap()["replayed"], true);
    assert!(sim.run_until(SimTime(1440)).is_err());
    assert_eq!(io::view(&f, 0).unwrap()["revision"], 20);
}
#[test]
fn old_save_needs_no_migration_to_view() {
    let (_d, f, _) = fresh();
    let v = io::view(&f, 0).unwrap();
    assert_eq!(v["enabled"], false);
    let c = Connection::open(&f).unwrap();
    let n: i64 = c
        .query_row(
            "select count(*) from meta where key like 'local121.%'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(n, 0);
}
#[test]
fn privacy_fail_closed_corrupt_subject_or_cost() {
    let (_d, f, _) = fresh();
    io::switch(&f, true).unwrap();
    act(&f, found(&f)).unwrap();
    let c = Connection::open(&f).unwrap();
    c.execute("update events set subject=1 where kind='local121'", [])
        .unwrap();
    assert!(io::view(&f, 1).is_err());
    c.execute("update events set subject=null,payload=json_set(payload,'$.record.spent',321) where kind='local121'",[]).unwrap();
    assert!(io::view(&f, 1).is_err());
}
#[test]
fn changed_request_key_or_foreign_world_is_not_an_ack() {
    let (d, f, sim) = fresh();
    io::switch(&f, true).unwrap();
    let r = found(&f);
    act(&f, r.clone()).unwrap();
    let other = d.0.join("other.db");
    sim.fork(&other, None).unwrap();
    assert!(act(&other, r.clone()).is_err());
    let mut changed = r;
    changed["action"]["name"] = json!("Другое");
    assert!(act(&f, changed).is_err());
}

#[test]
fn corrupt_flag_or_identity_is_not_a_silent_feature_toggle() {
    let (_d,f,mut sim)=fresh();
    io::switch(&f,true).unwrap();
    let c=Connection::open(&f).unwrap();
    c.execute("update meta set value='x' where key='local121.on'",[]).unwrap();
    assert!(io::view(&f,1).is_err());
    assert!(io::switch(&f,true).is_err());
    c.execute("update meta set value='1' where key='local121.on'",[]).unwrap();
    c.execute("delete from meta where key='local121.scope'",[]).unwrap();
    assert!(sim.run_until(SimTime(1440)).is_err());
    assert!(io::switch(&f,true).is_err());
}
#[test]
fn disabling_does_not_let_an_old_simulation_overwrite_new_history(){
    let (_d,f,mut sim)=fresh(); io::switch(&f,true).unwrap();
    act(&f,found(&f)).unwrap(); io::switch(&f,false).unwrap();
    assert!(sim.run_until(SimTime(1440)).is_err());
    assert_eq!(io::view(&f,0).unwrap()["revision"],20);
}
