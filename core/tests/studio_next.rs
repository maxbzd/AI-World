use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Occupation, WorkSchedule},
    pack::Pack,
    sim::Sim,
    studio::{Founder, MAX_FOUNDERS, Scenario},
    time::SimTime,
};
use std::{collections::BTreeSet, path::PathBuf};

fn pack() -> Pack {
    Pack::load(&PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn rev(sim: &Sim) -> String {
    format!("{:016x}", sim.world.digest())
}

#[test]
fn original_and_preview_worlds_replay_with_their_own_professions() {
    let mut a = Sim::create_studio(
        ":memory:".as_ref(),
        pack(),
        8904,
        MAX_FOUNDERS as u32,
        brain(),
    )
    .unwrap();
    let b = Sim::create_studio(
        ":memory:".as_ref(),
        pack(),
        8904,
        MAX_FOUNDERS as u32,
        brain(),
    )
    .unwrap();
    assert_eq!(a.world.digest(), b.world.digest());
    assert_eq!(a.world.residents.len(), MAX_FOUNDERS);
    let roles: BTreeSet<_> = a
        .world
        .residents
        .values()
        .filter_map(|p| {
            p.occupation
                .as_ref()
                .map(|_| p.profession.as_deref().unwrap())
        })
        .collect();
    assert!(roles.len() >= 22, "{roles:?}");
    a.store.meta_set("studio", "pending").unwrap();
    a.cast_batch(
        aiworld_core::casting::CastBrief::Realistic,
        None,
        true,
        |_, _, _| {},
    )
    .unwrap();
    let roster: Vec<_> = a
        .world
        .residents
        .values()
        .map(|r| Founder::from_resident(r, a.world.now))
        .collect();
    assert!(
        roster
            .iter()
            .all(|p| p.validate(&a).is_ok() && p.portrait.biography.chars().count() > 160)
    );
    let education: BTreeSet<_> = roster
        .iter()
        .map(|p| p.portrait.mind.education.as_str())
        .collect();
    let goals: BTreeSet<_> = roster
        .iter()
        .map(|p| p.portrait.goals.short_term[0].as_str())
        .collect();
    assert!(
        education.len() >= 6 && goals.len() >= 12,
        "{education:?}, {goals:?}"
    );
    a.start_cast(roster, &rev(&a)).unwrap();
    assert_eq!(a.world.residents.len(), MAX_FOUNDERS);
}

#[test]
fn added_adult_keeps_free_title_profile_and_saves_without_replacing_others() {
    let dir =
        std::env::temp_dir().join(format!("aiworld-studio-next-{}.sqlite", std::process::id()));
    let result = (|| {
        let mut sim = Sim::create(&dir, pack(), 89, 5, brain()).unwrap();
        let now = sim.world.now;
        let before = Founder::from_resident(&sim.world.residents[&1], now);
        let mut p = sim.studio_random_founder(88);
        p.id = 6;
        p.age = 35;
        p.profession = Some("Реставратор звука кинотеатров".into());
        p.occupation = Some(Occupation {
            field: "music".into(),
            schedule: WorkSchedule::Freelance,
        });
        p.wage = 70.;
        let revision = rev(&sim);
        assert!(sim.admit_founders(vec![p.clone()], &revision).is_err());
        assert_eq!(rev(&sim), revision);
        p.wage = 0.;
        assert!(
            sim.admit_founders(vec![p.clone(), p.clone()], &revision)
                .is_err()
        );
        assert!(sim.admit_founders(vec![p.clone()], "old").is_err());
        sim.admit_founders(vec![p.clone()], &revision).unwrap();
        let after = rev(&sim);
        drop(sim);
        let sim = Sim::open(&dir, pack(), brain()).unwrap();
        assert_eq!(rev(&sim), after);
        assert_eq!(
            Founder::from_resident(&sim.world.residents[&1], now),
            before
        );
        assert_eq!(Founder::from_resident(&sim.world.residents[&6], now), p);
        assert_eq!(aiworld_core::life::field(&sim.world.residents[&6]), "music");
        assert_eq!(sim.world.view(6, now).occupation, p.occupation);
    })();
    let _ = std::fs::remove_file(dir);
    result
}

#[test]
fn schedule_controls_work_time_and_preserves_legacy_saves() {
    let start = SimTime::from_ymd(2019, 1, 1);
    let total = |s: WorkSchedule| (0..28).map(|d| s.minutes(start.plus_days(d))).sum::<i64>();
    assert_eq!(total(WorkSchedule::FullTime), 9600);
    assert_eq!(total(WorkSchedule::PartTime), 4800);
    assert_eq!(total(WorkSchedule::Shifts), 9240);
    assert_eq!(total(WorkSchedule::Freelance), 0);
    let mut sim = Sim::create(":memory:".as_ref(), pack(), 91, 5, brain()).unwrap();
    sim.store.meta_set("studio", "pending").unwrap();
    let mut p = sim.blank_founder();
    assert!(
        !serde_json::to_value(&p)
            .unwrap()
            .as_object()
            .unwrap()
            .contains_key("occupation")
    );
    p.age = 32;
    p.profession = Some("Реставратор звука".into());
    assert!(p.validate(&sim).is_err());
    p.occupation = Some(Occupation {
        field: "nonexistent".into(),
        schedule: WorkSchedule::PartTime,
    });
    assert!(p.validate(&sim).is_err());
    p.occupation.as_mut().unwrap().field = "music".into();
    p.profession = Some("doctor".into());
    assert!(p.validate(&sim).is_err());
    p.profession = Some("Реставратор звука".into());
    p.wage = 100.;
    sim.studio_validate(vec![p.clone()], &rev(&sim), Scenario::default())
        .unwrap();
    sim.start_cast(vec![p], &rev(&sim)).unwrap();
    let now = sim.world.now.plus_days(8);
    sim.run_until(now).unwrap();
    let profile = aiworld_core::life::dossier(&sim.world, &sim.world.residents[&1]);
    let music = profile["skills"]
        .as_array()
        .unwrap()
        .iter()
        .find(|s| s["id"] == "music")
        .unwrap();
    assert!(
        music["state"]["practice"].as_f64().unwrap_or(0.) > 0.,
        "{music}"
    );
    assert!(
        profile["history"]
            .as_array()
            .unwrap()
            .iter()
            .any(|e| e["event"]["activity"] == "work"
                && e["event"]["subject"] == "music"
                && e["event"]["minutes"] == 18)
    );
}
