use super::*;
use crate::events::Event;
use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn fixture() -> (Temp, Sim) {
    static N: AtomicU64 = AtomicU64::new(0);
    let tmp = Temp(std::env::temp_dir().join(format!(
        "net161-unit-{}-{}",
        std::process::id(),
        N.fetch_add(1, Ordering::Relaxed)
    )));
    fs::create_dir(&tmp.0).unwrap();
    let p = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let sim = Sim::create(
        &tmp.0.join("test.db"),
        Pack::load(&p).unwrap(),
        161011,
        5,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap();
    (tmp, sim)
}
#[test]
fn one_sided_is_byte_for_byte_indistinguishable() {
    let mut st = State::default();
    let s = Service::Tinder;
    let t = SimTime(4);
    let none = side(&st, s, 2, 1, t);
    st.pairs.entry(pair(s, 2, 1)).or_default().yes.insert(1);
    assert_eq!(none, side(&st, s, 2, 1, t));
    assert_eq!(side(&st, s, 1, 2, t)["interested"], true);
}
#[test]
fn old_world_has_no_private_state_or_marker_after_view() {
    let (d, sim) = fixture();
    drop(sim);
    let p = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let db = d.0.join("test.db");
    let h = handle(&db, &p, Input::Status).unwrap();
    assert_eq!(h["on"], false);
    let store = crate::store::Store::open(&db).unwrap();
    assert!(store.meta_get(KEY).unwrap().is_none());
    assert!(store.meta_get("connections161.active").unwrap().is_none());
}
#[test]
fn refuse_missing_or_inconsistent_sentinel_and_origin() {
    let (_d, sim) = fixture();
    let mut st = state(&sim).unwrap();
    assert_eq!(st.origin, 161011);
    save(&sim, &st).unwrap();
    assert!(state(&sim).is_err());
    sim.store.meta_set("connections161.active", "0").unwrap();
    assert!(state(&sim).is_ok());
    st.origin = 999;
    save(&sim, &st).unwrap();
    assert!(state(&sim).is_err());
}
#[test]
fn calendar_age_ancestry_and_protected_residents() {
    let (_d, mut sim) = fixture();
    let t = SimTime::from_ymd(2025, 2, 28);
    let r = sim.world.residents.get_mut(&1).unwrap();
    r.born = SimTime::from_ymd(2007, 3, 1);
    assert!(!adult(r, t));
    assert!(adult(r, t.plus_days(2)));
    r.real = true;
    assert!(!adult(r, t.plus_days(2)));
    r.real = false;
    for (id, year, parent) in [
        (1, 1940, None),
        (2, 1965, Some(1)),
        (3, 1990, Some(2)),
        (4, 1970, Some(1)),
        (5, 1995, Some(4)),
    ] {
        let r = sim.world.residents.get_mut(&id).unwrap();
        r.born = SimTime::from_ymd(year, 1, 1);
        r.mother = parent;
        r.father = None;
    }
    assert!(kin(&sim.world, 3, 1));
    assert!(kin(&sim.world, 3, 5));
    sim.world.residents.get_mut(&5).unwrap().mother = Some(999);
    assert!(kin(&sim.world, 2, 5));
}
#[test]
fn half_open_calendar_detects_a_future_native_action() {
    let (_d, sim) = fixture();
    let mut action = crate::model::ResolvedAction::new(Primitive::Noop);
    action.ok = true;
    action.minutes = 35;
    sim.store
        .append(
            SimTime(100),
            &Event::ActionResolved {
                id: 1,
                intent: "контроль интервала".into(),
                actions: vec![action],
            },
        )
        .unwrap();
    for (at, len, expected) in [
        (0, 100, false),
        (0, 101, true),
        (99, 2, true),
        (134, 1, true),
        (135, 1, false),
    ] {
        assert_eq!(
            sim.store
                .connection161_occupied(1, SimTime(at), len)
                .unwrap(),
            expected
        )
    }
}
