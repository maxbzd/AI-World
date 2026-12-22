use aiworld_core::{
    events::Event,
    life::{Choice, SUBJECTS, effective, willingness},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Primitive, Tier, WakeReason},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::path::Path;

fn pack() -> Pack {
    let mut pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    pack.start_cities.clear();
    pack
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn action(activity: &str) -> Choice {
    Choice {
        activity: activity.into(),
        subject: "sales".into(),
        ..Default::default()
    }
}
fn fixture(name: &str) -> (Sim, std::path::PathBuf) {
    let path = std::env::temp_dir().join(format!("life-{}-{name}.db", std::process::id()));
    (Sim::create(&path, pack(), 4, 10, brain()).unwrap(), path)
}
#[test]
fn a_hundred_books_cannot_replace_feedback() {
    let (mut s, path) = fixture("reading");
    let t = s.world.now;
    let r = s.world.residents.get_mut(&1).unwrap();
    r.cash_minor = 500_000_000;
    r.born = SimTime::from_ymd(1990, 1, 1);
    let initial = r.skill;
    let buy = Primitive::Buy {
        category: "books_purchase".into(),
        tier: Tier::Standard,
        seller: None,
    };
    assert!(s.act_now(1, "book", vec![buy], t).unwrap()[0].ok);
    assert_eq!(s.world.residents[&1].skill, initial);
    assert!(s.world.paths[&1].skills.is_empty());
    let mut misses = 0;
    let mut errors = 0;
    for n in 1..=400 {
        let r = s.world.residents.get_mut(&1).unwrap();
        r.body.energy = 92.;
        r.body.mood = 78.;
        s.world.paths.get_mut(&1).unwrap().fatigue = 0.;
        let a = s
            .act_now(
                1,
                "chapter",
                vec![action("book").primitive()],
                t.plus_days(n * 3),
            )
            .unwrap();
        assert!(a[0].ok);
        if a[0].note.contains("совет принят") {
            errors += 1
        }
        if a[0].note.contains("не хватило") || a[0].note.contains("мало") {
            misses += 1
        }
    }
    let p = &s.world.paths[&1];
    let x = &p.skills["sales"];
    assert_eq!(x.source, 100);
    assert_eq!(x.practice, 0.);
    assert!(errors > 0 && misses > 0);
    assert_eq!(s.world.residents[&1].skill, initial);
    assert!(p.history.len() <= 32);
    assert_eq!(p.skills.len(), 1);
    let before = effective(&s.world, &s.world.residents[&1], "sales", t.plus_days(1200));
    let wrong = x.error;
    println!(
        "100 books: theory {}, practice {}, error {}, bad chapters {errors}, misses {misses}, baseline {initial}, applied {before}",
        x.theory, x.practice, x.error
    );
    for n in 1..=50 {
        s.world.paths.get_mut(&1).unwrap().fatigue = 0.;
        s.world.residents.get_mut(&1).unwrap().body.energy = 95.;
        s.act_now(
            1,
            "feedback",
            vec![action("mentor").primitive()],
            t.plus_days(1200 + n * 4),
        )
        .unwrap();
    }
    let trained = &s.world.paths[&1].skills["sales"];
    assert!(trained.practice > 5. && trained.practice <= 40. && trained.error < wrong);
    let after = effective(&s.world, &s.world.residents[&1], "sales", t.plus_days(1400));
    println!(
        "After coaching: theory {}, practice {}, error {}, applied {after}",
        trained.theory, trained.practice, trained.error
    );
    assert!(after > before);
    assert!(effective(&s.world, &s.world.residents[&1], "sales", t.plus_days(2400)) < after);
    assert_eq!(
        effective(
            &s.world,
            &s.world.residents[&1],
            "marketing",
            t.plus_days(1400)
        ),
        initial
    );
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn turn_runs_once_survives_reload_and_releases_control() {
    let (mut s, path) = fixture("turn");
    let t = s.world.now;
    assert!(s.set_turn(1, Some(action("bogus"))).is_err());
    assert!(
        s.set_turn(
            1,
            Some(Choice {
                subject: "bogus".into(),
                ..action("book")
            })
        )
        .is_err()
    );
    s.set_turn(1, Some(action("party"))).unwrap();
    s.set_turn(1, None).unwrap();
    assert!(s.world.paths[&1].pending.is_none());
    s.set_turn(1, Some(action("practice"))).unwrap();
    drop(s);
    let mut s = Sim::open(&path, pack(), brain()).unwrap();
    s.run_until(t.plus_days(14)).unwrap();
    let p = &s.world.paths[&1];
    assert!(p.pending.is_none());
    assert_eq!(p.last_player.as_ref().unwrap().activity, "practice");
    assert!(p.skills["sales"].attempts > 0);
    let sources: Vec<_> = s
        .store
        .load_events()
        .unwrap()
        .into_iter()
        .filter_map(|(_, e)| match e {
            Event::Reflected {
                id: 1,
                reason: WakeReason::Weekly,
                source,
                ..
            } => source,
            _ => None,
        })
        .collect();
    assert_eq!(sources.len(), 2);
    assert_eq!(sources[0], "player");
    assert_ne!(sources[1], "player");
    let digest = s.world.digest();
    drop(s);
    assert_eq!(
        Sim::open(&path, pack(), brain()).unwrap().world.digest(),
        digest
    );
    std::fs::remove_file(path).unwrap();
}

#[test]
fn calendar_is_shared_and_resumes_after_reopen() {
    let (mut s, path) = fixture("calendar");
    let t = s.world.now;
    let mut accepted = None;
    for id in 2..=10 {
        let c = Choice {
            activity: "invite".into(),
            who: id,
            text: "Парк".into(),
            ..Default::default()
        };
        s.act_now(1, "walk", vec![c.primitive()], t.plus_days((id - 2) as i64))
            .unwrap();
        if let Some(b) = s.world.paths.get(&1).and_then(|p| p.booking.clone()) {
            accepted = Some(b);
            break;
        }
    }
    let b = accepted.unwrap();
    assert_eq!(s.world.paths[&b.guest].booking.as_ref(), Some(&b));
    drop(s);
    let mut s = Sim::open(&path, pack(), brain()).unwrap();
    s.run_until(b.when).unwrap();
    for id in [b.guest, b.host] {
        assert!(s.world.paths[&id].booking.is_none());
        assert!(
            s.world.paths[&id]
                .history
                .iter()
                .any(|e| e.at == b.when && matches!(e.activity.as_str(), "meeting" | "missed"))
        );
    }
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn adults_must_be_available_together() {
    let (s, path) = fixture("adults");
    let w = &s.world;
    let t = w.now;
    let mut a = w.residents[&1].clone();
    let mut b = w.residents[&2].clone();
    a.partner = Some(b.id);
    b.partner = Some(a.id);
    a.relations.insert(b.id, 0.9);
    b.relations.insert(a.id, 0.9);
    a.born = t.plus_days(-365 * 17);
    assert!(!willingness(w, &a, &b, t));
    a.born = t.plus_days(-365 * 22);
    b.real = true;
    assert!(!willingness(w, &a, &b, t));
    b.real = false;
    b.city = "elsewhere".into();
    assert!(!willingness(w, &a, &b, t));
    assert_eq!(SUBJECTS.len(), 92);
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn study_formats_resume_independently_and_cannot_stack() {
    let (mut s, path) = fixture("subjects");
    let t = s.world.now;
    let r = s.world.residents.get_mut(&1).unwrap();
    r.cash_minor = 2_000_000;
    let a = s
        .act_now(
            1,
            "read",
            vec![action("book").primitive(), action("book").primitive()],
            t,
        )
        .unwrap();
    assert!(a[0].ok && !a[1].ok);
    assert!(
        aiworld_core::life::free_time(
            &s.world,
            &s.world.residents[&1],
            t.plus_minutes(76),
            t.plus_days(1)
        )
        .is_none()
    );
    let title = s.world.paths[&1].skills["sales"].last_title.clone();
    for (i, k) in ["course", "video", "book"].iter().enumerate() {
        assert!(
            s.act_now(1, k, vec![action(k).primitive()], t.plus_days(i as i64 + 1))
                .unwrap()[0]
                .ok
        );
    }
    let x = &s.world.paths[&1].skills["sales"];
    assert_eq!(x.last_title, title);
    assert_eq!(x.part, 2);
    assert_eq!(x.paused["course"].1, 1);
    assert_eq!(x.practice, 0.);
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn model_and_player_choices_have_the_same_rules() {
    let raw = serde_json::json!({"kind":"leisure","activity":"mentor","subject":"sales"});
    let parsed = aiworld_core::llm::parse_action(&raw);
    assert_eq!(parsed, action("mentor").primitive());
    let (mut s, path) = fixture("models");
    let t = s.world.now;
    s.world.residents.get_mut(&1).unwrap().cash_minor = 0;
    assert!(!s.act_now(1, "feedback", vec![parsed], t).unwrap()[0].ok);
    assert!(!s.world.paths.contains_key(&1));
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn study_advice_is_private_to_one_resident_and_survives_replay() {
    use aiworld_core::lab;
    let (mut s, path) = fixture("study-setting");
    let t = s.world.now;
    let before = s.world.digest();
    let forecasts = lab::forecast(&s.world, &s.world.residents[&1], t, "sales");
    assert!(
        forecasts
            .iter()
            .all(|x| (0.0..=1.).contains(&x.probability) && x.gain.is_finite())
    );
    assert_eq!(s.world.digest(), before);
    assert!(s.set_study_model(999, true).is_err());
    s.set_turn(1, Some(action("book"))).unwrap();
    s.set_study_model(1, true).unwrap();
    assert!(!s.world.paths.get(&2).is_some_and(|p| p.study_model));
    let digest = s.world.digest();
    drop(s);
    let mut s = Sim::open(&path, pack(), brain()).unwrap();
    assert_eq!(digest, s.world.digest());
    assert!(s.world.paths[&1].study_model);
    assert_eq!(s.world.paths[&1].pending, Some(action("book")));
    s.run_until(t.plus_days(7)).unwrap();
    let played = s.world.paths[&1].last_player.as_ref().unwrap();
    assert_eq!((&*played.activity, &*played.subject), ("book", "sales"));
    s.set_study_model(1, false).unwrap();
    drop(s);
    let s = Sim::open(&path, pack(), brain()).unwrap();
    assert!(!s.world.paths[&1].study_model);
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn study_model_can_only_switch_to_a_shorter_or_equal_affordable_lesson() {
    use aiworld_core::{lab, life};
    let (mut s, path) = fixture("study-bounds");
    // Some residents have no qualifying alternatives at all. Exercise
    // the same bounds across ten different personalities and energy levels.
    let mut changed = 0;
    let mut retained = 0;
    for id in 1..=10 {
        s.world.residents.get_mut(&id).unwrap().cash_minor = 100_000_000;
        let r = &s.world.residents[&id];
        let t = s.world.now;
        let d = life::dossier(&s.world, r);
        let constraints = |k: &str| {
            let a = d["activities"]
                .as_array()
                .unwrap()
                .iter()
                .find(|a| a["id"] == k)
                .unwrap();
            (a["cost"].as_i64().unwrap(), a["minutes"].as_i64().unwrap())
        };
        let original: Vec<_> = (0..256)
            .map(|i| life::habit(&s.world, r, t.plus_days(i)))
            .collect();
        s.set_study_model(id, true).unwrap();
        let r = &s.world.residents[&id];

        for (i, a) in original.iter().enumerate() {
            let now = t.plus_days(i as i64);
            let b = life::habit(&s.world, r, now);
            if *a == b {
                retained += 1;
                continue;
            }
            changed += 1;
            assert_eq!(a.subject, b.subject);
            let from = lab::FORMATS.iter().position(|k| *k == a.activity).unwrap();
            let to = lab::FORMATS.iter().position(|k| *k == b.activity).unwrap();
            let prob = lab::forecast(&s.world, r, now, &a.subject);
            assert!(prob[to].probability - prob[from].probability > 0.10);
            assert!(prob[to].gain - prob[from].gain > 0.08);
            let (cost, duration) = constraints(&a.activity);
            let (new_cost, new_duration) = constraints(&b.activity);
            assert!(new_cost <= cost && new_duration <= duration);
        }
    }
    assert!(retained > 0);
    assert!(changed > 0);
    drop(s);
    std::fs::remove_file(path).unwrap();
}
