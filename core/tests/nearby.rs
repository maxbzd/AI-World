//! The first four neighbours also feed people[]; compare scores bit for bit.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use std::path::Path;

#[test]
fn same_score_cutoff_signed_zero_and_moving_peers() {
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let mut sim = Sim::create(
        Path::new(":memory:"),
        Pack::load(&pack).unwrap(),
        72001,
        20,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap();
    let w = &mut sim.world;
    let t = w.now;
    w.residents.remove(&3);
    for (id, r) in &mut w.residents {
        r.city = "a".into();
        r.district = "b".into();
        r.alive = *id != 2;
        r.jail_until = (*id == 4).then_some(t.plus_days(1));
        r.away = (*id == 5).then_some(("c".into(), t.plus_days(1)));
        r.deployed = *id == 6;
        r.relations.clear();
    }
    let peers = |w: &aiworld_core::world::World, at| {
        w.view(1, at)
            .nearby
            .into_iter()
            .map(|o| o.id)
            .collect::<Vec<_>>()
    };
    // Same positive and same negative scores, including more than eight way ties.
    for score in [0.4, -0.4] {
        w.residents.get_mut(&1).unwrap().relations = (1..=25).map(|id| (id, score)).collect();
        assert_eq!(peers(w, t), [7, 8, 9, 10, 11, 12, 13, 14]);
        assert_eq!(peers(w, t.plus_days(1)), [4, 5, 7, 8, 9, 10, 11, 12]);
    }
    // Missing is +0.0. A negative zero ranks equally but retains its original bits.
    w.residents.get_mut(&1).unwrap().relations = [
        (2, 1.0),
        (3, 1.0),
        (7, -0.5),
        (8, -0.0),
        (20, 0.2),
        (19, 0.2),
    ]
    .into();
    assert_eq!(peers(w, t), [19, 20, 8, 9, 10, 11, 12, 13]);
    assert_eq!(
        w.view(1, t).nearby[2].closeness.to_bits(),
        (-0.0f32).to_bits()
    );
    w.residents.get_mut(&19).unwrap().district = "d".into();
    assert_eq!(peers(w, t), [20, 8, 9, 10, 11, 12, 13, 14]);
    w.residents.get_mut(&1).unwrap().deployed = true;
    assert!(peers(w, t).is_empty());
}
