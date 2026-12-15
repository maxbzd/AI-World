use aiworld_core::{
    casting::CastBrief,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    studio::{Founder, MAX_FOUNDERS},
};
use std::{collections::BTreeSet, path::PathBuf};

fn studio(seed: u64, n: u32) -> Sim {
    let pack = Pack::load(&PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
        .unwrap();
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let sim = Sim::create_studio(":memory:".as_ref(), pack, seed, n, brain).unwrap();
    sim.store.meta_set("studio", "pending").unwrap();
    sim
}

fn batch(sim: &mut Sim, limit: Option<u32>) -> u32 {
    sim.cast_batch(CastBrief::Realistic, limit, true, |_, _, _| {}).unwrap()
}

fn founders(sim: &Sim) -> Vec<Founder> {
    sim.world.residents.values()
        .map(|p| Founder::from_resident(p, sim.world.now))
        .collect()
}

#[test]
fn a_fixed_code_even_zero_reproduces_portraits_across_batch_boundaries() {
    let mut first = studio(0, 500);
    let mut second = studio(0, 500);
    let mut third = studio(2052, 500);
    assert_eq!(batch(&mut first, None), 500);
    for n in [53, 100, 100, 100, 100, 47] {
        assert_eq!(batch(&mut second, Some(n)), n);
    }
    assert_eq!(batch(&mut second, None), 0);
    assert_eq!(batch(&mut third, None), 500);
    assert_eq!(founders(&first), founders(&second));
    assert_ne!(founders(&first), founders(&third));
    assert_eq!(first.world.digest(), second.world.digest());
    let people = founders(&third);
    assert!(people.iter().map(|p| &p.portrait.headline).collect::<BTreeSet<_>>().len() > 350);
    assert!(people.iter().map(|p| &p.portrait.goals.short_term[0]).collect::<BTreeSet<_>>().len() > 300);
    assert!(people.iter().filter_map(|p| p.profession.as_ref()).collect::<BTreeSet<_>>().len() > 72);
    assert!(people.iter().all(|p| !p.portrait.biography.contains("teacher")));
}

#[test]
fn large_cast_has_distinct_names_and_playable_specialties_in_bundled_pack() {
    assert_eq!(MAX_FOUNDERS, 2_000);
    for seed in [2052, 278_967_303] {
        let sim = studio(seed, MAX_FOUNDERS as u32);
        let people = founders(&sim);
        assert_eq!(people.iter().map(|p| &p.name).collect::<BTreeSet<_>>().len(), MAX_FOUNDERS);
        let specialties: Vec<_> = people.iter().filter_map(|p| p.occupation.as_ref()).collect();
        assert!(specialties.iter().map(|o| &o.field).collect::<BTreeSet<_>>().len() >= 30);
        assert!(specialties.iter().map(|o| o.schedule.label()).collect::<BTreeSet<_>>().len() >= 3);
        assert!(people.iter().all(|p| p.validate(&sim).is_ok()));
    }
}
