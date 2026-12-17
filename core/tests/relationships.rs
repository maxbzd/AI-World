//! Controlled edge cases. Every database and character is synthetic.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Marital, Portrait, Primitive, ResolvedAction, Sex},
    pack::Pack,
    relationships::{self as policy, Activity, Frequency, Interest, Options, State},
    sim::Sim,
    time::SimTime,
    world::{Group, World},
};
use anyhow::Result;
use std::path::Path;
const STANDARD: Options = Options {
    frequency: Frequency::Regular,
    different_only: false,
    activities: true,
    express: true,
};
const OFF: Options = Options {
    frequency: Frequency::Off,
    activities: false,
    express: false,
    different_only: true,
};
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}

fn two() -> Sim {
    let mut state = State::default();
    let seed = (1..=10_000)
        .find(|&s| {
            state.origin = s;
            [1, 2]
                .iter()
                .all(|&id| state.choice(id).interest == Interest::Either)
        })
        .unwrap();
    let mut sim = Sim::create_with_relationships(
        Path::new(":memory:"),
        pack(),
        seed,
        2,
        brain(),
        true,
        STANDARD,
    )
    .unwrap();
    for r in sim.world.residents.values_mut() {
        r.born = SimTime::from_ymd(1990, 2, 1);
        r.body.energy = 90.;
        r.cash_minor = 350_000;
        r.city = "kyiv".into();
        r.sex = Sex::Female;
        r.district = format!("ward-{}", r.id);
        r.portrait = Some(Portrait::default());
        r.portrait.as_mut().unwrap().daily_life.hobbies = vec![" ШАХМАТЫ ".into()];
    }
    sim
}

fn contact(w: &mut World, day: i64, d: f32) {
    let mut result = ResolvedAction::new(Primitive::Meet {
        who: 2,
        place: "шахматный разбор".into(),
    });
    result.ok = true;
    result.effects.push((1, Delta::Relation { with: 2, d }));
    if d >= 0. {
        result.effects.push((2, Delta::Relation { with: 1, d }));
    }
    w.apply(
        w.start.plus_days(day),
        &Event::ActionResolved {
            id: 1,
            intent: "test".into(),
            actions: vec![result],
        },
    );
}
fn acquainted() -> Sim {
    let mut sim = two();
    contact(&mut sim.world, 1, 0.2);
    contact(&mut sim.world, 9, 0.2);
    sim.world.now = sim.world.start.plus_days(24);
    sim
}
fn may(w: &World) -> bool {
    policy::gate(
        w,
        &w.residents[&1],
        &Primitive::Date { who: 2 },
        w.now,
        &mut false,
    )
    .is_ok()
}
#[test]
fn no_show_or_awkward_is_not_a_positive_day() {
    let mut s = two();
    let w = &mut s.world;
    let venue = w.view(1, w.start).shared_activity.unwrap();
    assert_eq!(venue.who, 2);
    assert!(venue.intent().contains("шахматный разбор"));
    contact(w, 0, -0.03);
    assert!(w.view(2, w.start.plus_days(15)).shared_activity.is_none());
    assert!(
        w.view(1, w.start.plus_days(21))
            .shared_activity
            .unwrap()
            .intent()
            .starts_with("Вместе")
    );
    contact(w, 21, 0.01);
    assert_eq!(w.relationships.track(1, 2).dates, 0);
    assert!(
        w.view(1, w.start.plus_days(28))
            .shared_activity
            .unwrap()
            .intent()
            .starts_with("Ещё раз")
    );
    contact(w, 28, 0.12);
    contact(w, 28, 0.12);
    assert_eq!(w.relationships.track(1, 2).dates, 1);
    w.now = w.start.plus_days(65);
    assert!(!may(w));
}

#[test]
fn no_shared_topic_no_activity_or_name_leak() {
    let mut s = two();
    let w = &mut s.world;
    w.residents
        .get_mut(&2)
        .unwrap()
        .portrait
        .as_mut()
        .unwrap()
        .daily_life
        .hobbies = vec!["секрет персонального досье".into()];
    assert!(w.view(1, w.now).shared_activity.is_none());
    let club = Group {
        id: 5,
        name: "private".into(),
        topic: "private".into(),
        founder: 1,
        members: [1, 2].into_iter().collect(),
        founded: w.start,
    };
    w.groups.insert(5, club);
    let first = w.view(1, w.now).shared_activity.unwrap();
    assert!(first.intent().contains("клуба #5"));
    assert!(!first.intent().contains("private"));
    let mut action = ResolvedAction::new(first.action());
    action.ok = true;
    action.effects = vec![
        (1, Delta::Relation { with: 2, d: 0.1 }),
        (2, Delta::Relation { with: 1, d: 0.1 }),
    ];
    w.apply(
        w.now,
        &Event::ActionResolved {
            id: 1,
            intent: first.intent(),
            actions: vec![action],
        },
    );
    assert!(w.view(1, w.now).shared_activity.is_none());
    let mut other = w.groups.remove(&5).unwrap();
    other.id = 6;
    w.groups.insert(6, other);
    let next = w.view(1, w.now).shared_activity.unwrap();
    assert!(next.intent().starts_with("Вместе"));
    assert!(next.intent().contains("#6"));
    assert_ne!(
        Activity::from_place("занятие клуба #5"),
        Activity::from_place("занятие клуба #6")
    );
    assert_eq!(Activity::from_place("занятие клуба #0"), None);
}

#[test]
fn filtering_is_not_friendship_or_backdating() {
    let mut s = acquainted();
    let w = &mut s.world;
    let now = w.now;
    assert!(may(w));
    assert!(w.view(1, now).nearby.is_empty());
    assert!(w.view(1, now).express_interest.is_some());
    let activity = w.view(1, now).shared_activity.unwrap();
    w.relationships.options.as_mut().unwrap().different_only = true;
    assert!(!may(w));
    assert!(w.view(1, now).express_interest.is_none());
    assert_eq!(w.view(1, now).shared_activity, Some(activity.clone()));
    w.relationships.options = Some(Options {
        frequency: Frequency::Off,
        ..STANDARD
    });
    assert!(!may(w));
    assert_eq!(w.view(1, now).shared_activity, Some(activity));
    w.relationships.options = Some(OFF);
    assert!(w.view(1, now).shared_activity.is_none());
    assert_eq!(w.relationships.track(1, 2).dates, 2);
    w.relationships.options = Some(STANDARD);
    assert!(may(w));
}

#[test]
fn senders_choice_does_not_read_the_reply_or_bypass_pause() -> Result<()> {
    let mut s = acquainted();
    let now = s.world.now;
    let before = s.world.view(1, now).express_interest;
    s.world
        .residents
        .get_mut(&2)
        .unwrap()
        .relations
        .insert(1, 0.);
    assert_eq!(s.world.view(1, now).express_interest, before);
    let result = s.act_now(1, "test", vec![Primitive::Date { who: 2 }], now)?;
    assert!(policy::refused(&result[0]));
    s.world
        .residents
        .get_mut(&2)
        .unwrap()
        .relations
        .insert(1, 0.9);
    s.change_relationships(STANDARD, OFF)?;
    s.change_relationships(OFF, STANDARD)?;
    for (id, who) in [(1, 2), (2, 1)] {
        let again = s.act_now(
            id,
            "again",
            vec![Primitive::Date { who }],
            now.plus_days(29),
        )?;
        assert!(!again[0].ok && !policy::refused(&again[0]));
        assert!(
            s.world
                .view(id, now.plus_days(30))
                .express_interest
                .is_none()
        );
    }
    contact(&mut s.world, 55, 0.1);
    assert!(
        s.world
            .view(1, now.plus_days(32))
            .express_interest
            .is_some()
    );
    Ok(())
}

#[test]
fn neutral_activity_is_not_a_romance_shortcut() {
    let w = acquainted().world;
    for variant in 0..9 {
        let mut v = w.clone();
        let r = v.residents.get_mut(&2).unwrap();
        match variant {
            0 => r.real = true,
            1 => r.born = SimTime::from_ymd(2001, 12, 31),
            2 => r.mother = Some(1),
            3 => r.father = Some(99999),
            4 => r.jail_until = Some(w.now.plus_days(2)),
            5 => r.deployed = true,
            6 => r.city = "berlin".into(),
            7 => r.alive = false,
            _ => r.away = Some(("london".into(), w.now.plus_days(1))),
        }
        assert!(!may(&v));
        assert!(v.view(1, w.now).express_interest.is_none());
        if !matches!(variant, 2 | 3) {
            assert!(v.view(1, w.now).shared_activity.is_none());
        }
    }
}

#[test]
fn true_singleness_is_not_public_and_survives_a_fork() {
    let mut sim = acquainted();
    let w = &mut sim.world;
    for seed in 1..=10_000 {
        w.relationships.origin = seed;
        if w.relationships.choice(1).interest == Interest::Alone {
            break;
        }
    }
    let private = w.relationships.choice(1);
    assert_eq!(private.interest, Interest::Alone);
    assert!(!may(w));
    let view = w.view(1, w.now);
    assert!(view.express_interest.is_none() && view.shared_activity.is_some());
    let value = serde_json::to_value(view).unwrap();
    for key in ["relationships", "express_interest", "shared_activity"] {
        assert!(value.get(key).is_none());
    }
    w.apply(w.now, &Event::Reseeded { seed: 176 });
    assert_eq!(w.relationships.choice(1), private);
}

#[test]
fn refuse_stale_and_uncommitted_writes() -> Result<()> {
    let mut s = two();
    s.store.begin()?;
    assert!(s.change_relationships(STANDARD, OFF).is_err());
    s.store.rollback()?;
    assert_eq!(s.world.relationships.options, policy::load(&s.store)?);
    s.change_relationships(STANDARD, OFF)?;
    assert!(s.change_relationships(STANDARD, STANDARD).is_err());
    assert_eq!(policy::load(&s.store)?, Some(OFF));
    s.store.meta_set(policy::KEY, "null")?;
    assert!(s.change_relationships(OFF, STANDARD).is_err());
    assert!(policy::load(&s.store).is_err());
    Ok(())
}

#[test]
fn no_old_world_rewrite_and_48_compatibility() -> Result<()> {
    let mut s = Sim::create_studio(Path::new(":memory:"), pack(), 77, 8, brain())?;
    assert_eq!(policy::load(&s.store)?, None);
    assert!(s.change_relationships(STANDARD, OFF).is_err());
    assert_eq!(s.store.meta_get(policy::KEY)?, None);
    s.store.meta_set(
        "lab48.v1",
        r#"{"frequency":"Occasional","different_only":true}"#,
    )?;
    assert!(policy::load(&s.store).is_err());
    s.store
        .meta_set("lab48.v1", r#"{"frequency":"Rare","different_only":true}"#)?;
    let old = Options {
        frequency: Frequency::Rare,
        different_only: true,
        activities: false,
        express: false,
    };
    assert_eq!(policy::load(&s.store)?, Some(old));
    assert_eq!(s.store.meta_get(policy::KEY)?, None);
    s.world.relationships.options = Some(old);
    assert_eq!(s.store.meta_get("relationships.required")?, None);
    s.change_relationships(old, OFF)?;
    assert_eq!(policy::load(&s.store)?, Some(OFF));
    assert_eq!(
        s.store.meta_get("relationships.required")?.as_deref(),
        Some("1")
    );
    for invalid in [
        "null",
        "{}",
        r#"{"frequency":"Rare","different_only":true}"#,
        r#"{"frequency":"Regular","different_only":true,"activities":true,"express":false,"wrong":false}"#,
    ] {
        s.store.meta_set(policy::KEY, invalid)?;
        assert!(policy::load(&s.store).is_err());
    }
    Ok(())
}

#[test]
fn off_and_filter_preserve_established_pair_and_log() -> Result<()> {
    let mut s = acquainted();
    let ev = Event::Effects {
        id: 1,
        cause: "fixture: existing pair".into(),
        effects: vec![(
            1,
            Delta::Couple {
                with: 2,
                status: Marital::Dating,
            },
        )],
    };
    s.world.apply(s.world.now, &ev);
    s.store.append(s.world.now, &ev)?;
    let db_before = serde_json::to_vec(&s.store.load_events()?)?;
    let digest = s.world.digest();
    s.change_relationships(STANDARD, OFF)?;
    assert_eq!(digest, s.world.digest());
    assert_eq!(db_before, serde_json::to_vec(&s.store.load_events()?)?);
    assert_eq!(s.world.residents[&1].partner, Some(2));
    assert_eq!(s.world.residents[&2].partner, Some(1));
    let end = s.act_now(1, "finish", vec![Primitive::Breakup], s.world.now)?;
    assert!(end[0].ok);
    s.change_relationships(OFF, STANDARD)?;
    assert!(!may(&s.world));
    assert_eq!(s.world.relationships.track(1, 2).dates, 0);
    Ok(())
}

#[test]
fn pace_only_gates_the_sender_and_cannot_be_rerolled() {
    let mut sim = acquainted();
    let w = &mut sim.world;
    w.relationships.options.as_mut().unwrap().frequency = Frequency::Occasional;
    let asks = |w: &World, a, b, at| {
        policy::gate(
            w,
            &w.residents[&a],
            &Primitive::Date { who: b },
            at,
            &mut false,
        )
        .is_ok()
    };
    let mut days = Vec::new();
    for day in 24..=78 {
        let at = w.start.plus_days(day);
        let allowed = asks(w, 1, 2, at);
        assert_eq!(w.view(1, at).express_interest.is_some(), allowed);
        assert_eq!(asks(w, 1, 2, SimTime(at.0 + 5)), allowed);
        assert!(w.view(1, at).shared_activity.is_some());
        days.push((at, allowed, asks(w, 2, 1, at)));
    }
    // If we applied the gate symmetrically, neither could ever be true.
    assert!(days.iter().any(|&(_, a, b)| a && !b));
    assert!(days.iter().any(|&(_, a, b)| b && !a));
    w.apply(w.now, &Event::Reseeded { seed: 446 });
    w.residents.get_mut(&2).unwrap().name = "Новое имя".into();
    for (at, a, b) in days {
        assert_eq!((asks(w, 1, 2, at), asks(w, 2, 1, at)), (a, b));
    }
    // The original-neighbour path (not just the cross-town fallback).
    w.residents.get_mut(&2).unwrap().district = "ward-1".into();
    for day in 24..=48 {
        let at = w.start.plus_days(day);
        let view = w.view(1, at);
        assert!(view.nearby.iter().any(|o| o.id == 2));
        assert_eq!(view.relationships.unwrap().contains(&2), asks(w, 1, 2, at));
    }
}

#[test]
fn no_extra_fare_under_pressure_but_local_hobbies_remain() {
    let mut s = two();
    let w = &mut s.world;
    w.residents.get_mut(&1).unwrap().cash_minor = 299_999;
    assert!(w.view(1, w.now).shared_activity.is_none());
    // It is not the guest who would have to pay.
    assert!(w.view(2, w.now).shared_activity.is_some());
    w.residents.get_mut(&1).unwrap().cash_minor = 300_000;
    assert!(w.view(1, w.now).shared_activity.is_some());
    w.residents.get_mut(&1).unwrap().cash_minor = 0;
    w.residents.get_mut(&2).unwrap().district = "ward-1".into();
    assert!(w.view(1, w.now).shared_activity.is_some());
    w.residents.get_mut(&2).unwrap().district = "ward-2".into();
    assert!(w.view(1, w.now).shared_activity.is_none());
}

#[test]
fn both_calendars_take_priority_over_extra_suggestions() {
    for who in [1, 2] {
        let mut s = acquainted();
        let w = &mut s.world;
        let now = w.now;
        let path = w.paths.entry(who).or_default();
        path.booking = Some(aiworld_core::life::Booking {
            host: who,
            guest: 3 - who,
            when: SimTime(now.0 + 119),
            place: "read".into(),
        });
        let v = w.view(1, now);
        assert!(v.shared_activity.is_none());
        assert!(v.express_interest.is_none());
        w.paths
            .get_mut(&who)
            .unwrap()
            .booking
            .as_mut()
            .unwrap()
            .when = SimTime(now.0 + 120);
        let v = w.view(1, now);
        assert!(v.shared_activity.is_none()); // different district: allow 190 minutes
        assert!(v.express_interest.is_some());
        w.paths
            .get_mut(&who)
            .unwrap()
            .booking
            .as_mut()
            .unwrap()
            .when = SimTime(now.0 + 190);
        assert!(w.view(1, now).shared_activity.is_some());
    }
}

#[test]
fn loss_of_one_setting_must_not_reactivate_romance() -> Result<()> {
    let temp = std::env::temp_dir().join(format!(
        "settings76-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)?
            .as_nanos()
    ));
    std::fs::create_dir(&temp)?;
    let db = temp.join("test.db");
    let sim = Sim::create_with_relationships(&db, pack(), 760001, 6, brain(), true, OFF)?;
    drop(sim);
    let opened = Sim::open_saved(&db, pack(), brain())?;
    assert_eq!(opened.world.relationships.options, Some(OFF));
    drop(opened);
    let sql = rusqlite::Connection::open(&db)?;
    assert_eq!(
        sql.execute("DELETE FROM meta WHERE key=?1", [policy::KEY])?,
        1
    );
    drop(sql);
    assert!(Sim::open_saved(&db, pack(), brain()).is_err());
    std::fs::remove_file(&db)?;
    std::fs::remove_dir(&temp)?;
    Ok(())
}

#[test]
fn adults_cannot_date_a_parent_even_after_shared_hobbies() -> Result<()> {
    // Different generations, both of age, no broken ancestry and both willing.
    // Without the known parent, the same two adults can ask each other.
    for mother in [true, false] {
        let mut sim = acquainted();
        let at = sim.world.now;
        let w = &mut sim.world;
        let p = w.residents.get_mut(&1).unwrap();
        p.born = SimTime::from_ymd(1965, 1, 1);
        p.sex = if mother { Sex::Female } else { Sex::Male };
        w.residents.get_mut(&2).unwrap().born = SimTime::from_ymd(1993, 1, 1);
        w.residents.get_mut(&2).unwrap().district = "ward-1".into();
        assert!(may(w));
        assert_eq!(w.view(1, at).relationships, Some(vec![2]));
        assert_eq!(w.view(2, at).relationships, Some(vec![1]));
        w.apply(
            at,
            &Event::Effects {
                id: 2,
                cause: "family".into(),
                effects: vec![(2, Delta::Parent { parent: 1, mother })],
            },
        );
        for (id, who) in [(1, 2), (2, 1)] {
            let v = sim.world.view(id, at);
            assert_eq!(v.relationships, Some(Vec::new()));
            assert!(v.express_interest.is_none());
            assert_eq!(v.shared_activity.unwrap().who, who);
            let result = sim.act_now(id, "direct request", vec![Primitive::Date { who }], at)?;
            assert!(!result[0].ok && !policy::refused(&result[0]));
            assert_eq!(result[0].note, "связь недоступна");
            assert!(sim.world.residents[&id].partner.is_none());
        }
    }
    Ok(())
}
