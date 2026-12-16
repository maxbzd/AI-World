use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::path::Path;

fn world() -> (World, u32) {
    let pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    let w = Sim::create(
        Path::new(":memory:"),
        pack,
        103001,
        16,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap()
    .world;
    let id = w
        .residents
        .values()
        .find(|r| r.age(w.now) >= 18)
        .unwrap()
        .id;
    (w, id)
}

#[test]
fn no_read_when_off_or_ineligible() {
    let (mut w, id) = world();
    assert_eq!(propose(&w, 0, Mode::default(), &[]), Err(Decline::Disabled));
    assert_eq!(
        propose(&w, u32::MAX, Mode::Local, &[]),
        Err(Decline::Unavailable)
    );
    for case in 0..6 {
        let original = w.residents[&id].clone();
        let r = w.residents.get_mut(&id).unwrap();
        match case {
            0 => r.real = true,
            1 => r.alive = false,
            2 => r.born = w.now,
            3 => r.jail_until = Some(SimTime(w.now.0 + 1)),
            4 => r.deployed = true,
            _ => r.id = id + 10,
        }
        assert_eq!(propose(&w, id, Mode::Local, &[]), Err(Decline::Unavailable));
        w.residents.insert(id, original);
    }
}
#[test]
fn language_threshold_and_unknown() {
    let (mut w, id) = world();
    for (code, v) in [("uk", 0.49), ("de", f32::NAN), ("es", 1.0), ("pt", 1.1)] {
        w.residents.get_mut(&id).unwrap().languages = [(code.into(), v)].into();
        assert_eq!(propose(&w, id, Mode::Local, &[]), Err(Decline::NoLanguage));
    }
    for code in CODES {
        w.residents.get_mut(&id).unwrap().languages = [(code.into(), 0.5)].into();
        assert_eq!(propose(&w, id, Mode::Local, &[]).unwrap().language, code);
    }
}
#[test]
fn no_substitution_of_untrusted_text() {
    let (mut w, id) = world();
    let r = w.residents.get_mut(&id).unwrap();
    r.profession = None;
    let before = propose(&w, id, Mode::Local, &[]).unwrap();
    let token = "<FAKE> 5 million reviews \u{202e} https://invalid.test";
    let r = w.residents.get_mut(&id).unwrap();
    r.name = token.into();
    r.profession = Some(token.into());
    r.followers = u32::MAX;
    r.diary.push(token.into());
    r.portrait = Some(crate::model::Portrait {
        secrets: vec![token.into()],
        ..Default::default()
    });
    assert_eq!(propose(&w, id, Mode::Local, &[]).unwrap(), before);
    assert!(!serde_json::to_string(&before).unwrap().contains("FAKE"));
}
#[test]
fn composition_is_ordered_and_bounded() {
    use Goal::*;
    let (w, id) = world();
    for bad in [&[Club, Club][..], &[Guide, Diary, Club, Portfolio, Guide]] {
        assert_eq!(
            propose(&w, id, Mode::Local, bad),
            Err(Decline::InvalidCombination)
        );
    }
    let goals = [Diary, Guide, Portfolio, Club];
    for &a in &goals {
        for &b in &goals {
            for &c in &goals {
                for &d in &goals {
                    let custom = [a, b, c, d];
                    for n in 1..=4 {
                        if (0..n).any(|i| custom[..i].contains(&custom[i])) {
                            continue;
                        }
                        let p = propose(&w, id, Mode::Local, &custom[..n]).unwrap();
                        assert_eq!(p.goals, &custom[..n]);
                        assert_eq!(p.payload.route, a.route());
                        assert!(p.payload.content.blocks.len() <= 24);
                        assert!(serde_json::to_vec(&p.payload).unwrap().len() <= 32768);
                    }
                }
            }
        }
    }
}

#[test]
fn profession_resources_and_taste_each_matter() {
    let (mut w, id) = world();
    let r = w.residents.get_mut(&id).unwrap();
    r.traits = crate::model::Traits {
        openness: 0.5,
        conscientiousness: 0.5,
        extraversion: 0.5,
        agreeableness: 0.5,
        neuroticism: 0.5,
    };
    r.profession = Some("teacher".into());
    let auto = |w: &World| propose(w, id, Mode::Local, &[]).unwrap();
    assert_eq!(auto(&w).goals[0], Goal::Guide);
    w.residents.get_mut(&id).unwrap().profession = Some("cook".into());
    assert_eq!(auto(&w).goals[0], Goal::Club);
    let r = w.residents.get_mut(&id).unwrap();
    r.body.energy = 70.0;
    r.skill = 25.0;
    r.traits.openness = 0.70;
    assert_eq!(auto(&w).goals, [Goal::Portfolio, Goal::Club]);
    w.residents.get_mut(&id).unwrap().body.energy = 45.0;
    assert_eq!(auto(&w).goals, [Goal::Portfolio]);
}

#[test]
fn studio_fields_are_not_freely_authored_titles() {
    use crate::model::{Occupation, WorkSchedule};
    let (mut w, id) = world();
    let r = w.residents.get_mut(&id).unwrap();
    r.profession = Some("<arbitrary title>".into());
    for key in [
        "coding",
        "music",
        "design",
        "repair",
        "engineering",
        "evidence",
        "teaching",
        "mentoring",
        "planning",
        "logistics",
        "transport",
        "navigation",
        "mechanics",
        "construction",
        "retail",
        "negotiation",
        "cooking",
        "hospitality",
        "operations",
        "service",
        "projects",
        "editing",
        "agriculture",
    ] {
        r.occupation = Some(Occupation {
            field: key.into(),
            schedule: WorkSchedule::Freelance,
        });
        assert_ne!(topic(r).0, PLACE, "unmapped Studio field {key}");
    }
}

#[test]
fn no_fake_distinction_from_an_id_or_seed() {
    let (mut w, id) = world();
    let mut clone = w.residents[&id].clone();
    clone.traits.extraversion = 0.1;
    w.residents.insert(id, clone.clone());
    let first = propose(&w, id, Mode::Local, &[Goal::Guide]).unwrap();
    clone.id = 500;
    w.residents.insert(500, clone);
    w.seed += 1;
    assert_eq!(
        propose(&w, 500, Mode::Local, &[Goal::Guide]).unwrap(),
        first
    );
}

#[test]
fn real_weak_language_cases_get_short_cards_not_fluency() {
    let (mut w, id) = world();
    for level in [0.46143848, 0.47650662] {
        w.residents.get_mut(&id).unwrap().languages =
            [("en".into(), level), ("es".into(), 0.12)].into();
        assert_eq!(propose(&w, id, Mode::Local, &[]), Err(Decline::NoLanguage));
        let p = propose(
            &w,
            id,
            Mode::WithCards,
            &[Goal::Guide, Goal::Diary, Goal::Club, Goal::Portfolio],
        )
        .unwrap();
        assert!(p.cards);
        assert_eq!(p.language, "en");
        assert!(p.payload.content.blocks.iter().all(|b| match b {
            Block::Text { text } | Block::Document { text, .. } => text.chars().count() < 35,
            Block::Portfolio { description, .. } => description.chars().count() < 35,
            _ => true,
        }));
    }
    for (code, level) in [
        ("en", 0.0),
        ("pl", -0.3),
        ("ja", f32::NAN),
        ("pt", 1.2),
        ("fr", 0.93),
    ] {
        w.residents.get_mut(&id).unwrap().languages = [(code.into(), level)].into();
        assert_eq!(
            propose(&w, id, Mode::WithCards, &[]),
            Err(Decline::NoLanguage)
        );
    }
    w.residents.get_mut(&id).unwrap().languages = [("en".into(), 0.8)].into();
    assert_eq!(
        propose(&w, id, Mode::Local, &[]),
        propose(&w, id, Mode::WithCards, &[])
    );
}
