use super::*;
use aiworld_core::{initiatives::Card, mind::sample_view};
use std::collections::BTreeSet;

const NEED: &str = "Сменная работа мешает закончить курс";

fn sample(v: &ResidentView) -> Situation<'_> {
    Situation {
        view: v,
        at: SimTime::parse(&v.date).unwrap(),
        need: NEED,
        track: Track::Research,
        invite: None,
        practice: BTreeMap::new(),
    }
}
fn pick(s: &Situation<'_>, lib: &Library) -> Result<Action, &'static str> {
    s.propose(lib, &mut Rng::keyed(41, &[1]))
}

#[test]
fn all_variants_fit_real_fields_and_all_four_tracks() {
    let l = Library::load();
    let mut names = BTreeSet::new();
    let mut bodies = BTreeSet::new();
    assert_eq!((l.common.len(), l.city.len()), (20, 48));
    for (key, methods) in l.city.iter().chain(&l.common) {
        let local = l.local.iter().find(|n| n.id == *key);
        let limit = local.map_or("", |n| n.game.constraints.as_str());
        assert_eq!(methods.len(), if local.is_some() { 2 } else { 5 });
        for m in methods {
            assert!(
                names.insert(m.title) && bodies.insert(m.step),
                "{}",
                m.title
            );
            assert!(m.title.chars().count() <= 64);
            assert!(life::SUBJECTS.iter().any(|s| s.0 == m.field));
            if let Some(n) = local {
                assert!(n.game.skills.iter().any(|s| s == m.field));
            }
            for track in [Track::Research, Track::Venture, Track::Art, Track::Civic] {
                let method = m.describe(track, limit);
                assert!(
                    method.chars().count() <= 240 && !method.chars().any(char::is_control),
                    "{method}"
                );
                assert!(method.ends_with(limit) && method.contains(m.stop));
            }
        }
    }
}

#[test]
fn unknown_problem_age_and_insufficient_reserve_abstain() {
    let l = Library::load();
    let mut v = sample_view();
    for need in ["", "   ", "Другая нужда", "kyiv.central-walk"] {
        assert!(pick(&Situation { need, ..sample(&v) }, &l).is_err());
    }
    v.age = 17;
    assert!(pick(&sample(&v), &l).is_err());
    v.age = 35;
    v.cash_uah = 50.;
    assert!(pick(&sample(&v), &l).is_err());
    assert!(
        pick(
            &Situation {
                track: Track::Civic,
                ..sample(&v)
            },
            &l
        )
        .is_ok()
    );
}

#[test]
fn city_time_and_constraint_filter() {
    let l = Library::load();
    let mut v = sample_view();
    let n = &l.local[0];
    v.city = n.city.clone();
    let at = SimTime::from_ymd(n.available_year, 1, 1);
    v.date = at.date_string();
    let need = &n.problem;
    let Action::Propose { method, .. } = pick(&Situation { need, ..sample(&v) }, &l).unwrap()
    else {
        panic!()
    };
    assert!(method.ends_with(&n.game.constraints));
    v.date = at.plus_minutes(-1).date_string();
    assert!(pick(&Situation { need, ..sample(&v) }, &l).is_err());
    assert!(
        pick(
            &Situation {
                at,
                need,
                ..sample(&v)
            },
            &l
        )
        .is_err()
    );
    v.date = at.date_string();
    v.city = "другой".into();
    assert!(pick(&Situation { need, ..sample(&v) }, &l).is_err());
}

fn publication(m: &Method, at: SimTime) -> Card {
    Card {
        id: 7,
        owner: 2,
        partner: None,
        invite: None,
        title: m.title.into(),
        need: "Иная нужда".into(),
        method: m.describe(Track::Research, ""),
        field: m.field.into(),
        track: Track::Research,
        parent: None,
        stage: Stage::Published,
        created: at,
        updated: at,
        attempts: 3,
        fee_uah: 0,
        users: 0,
        owner_work: true,
        partner_work: false,
    }
}

#[test]
fn private_future_or_unlearned_cards_do_not_teach() {
    let l = Library::load();
    let mut v = sample_view();
    let m = &l.common[NEED][0];
    let at = sample(&v).at;
    let base = sample(&v).score(m);
    let choice = pick(&sample(&v), &l).unwrap();
    v.initiatives.push(publication(m, at));
    assert_eq!(sample(&v).score(m), base);
    v.sources.push(7);
    assert!(sample(&v).score(m) > base);
    v.initiatives[0].updated = at.plus_minutes(1);
    v.initiatives[0].need = NEED.into();
    assert_eq!(sample(&v).score(m), base);
    assert_eq!(pick(&sample(&v), &l).unwrap(), choice);
    v.initiatives[0].updated = at;
    assert_eq!(sample(&v).score(m), 0.);
    v.initiatives = l.common[NEED]
        .iter()
        .enumerate()
        .map(|(i, m)| Card {
            id: i as u32 + 1,
            need: NEED.into(),
            ..publication(m, at)
        })
        .collect();
    assert!(pick(&sample(&v), &l).is_err());
}

#[test]
fn experience_changes_weights_not_titles_or_fields() {
    let l = Library::load();
    let v = sample_view();
    let mut s = sample(&v);
    let m = &l.common[NEED][0];
    let base = s.score(m);
    let other = s.score(&l.common[NEED][1]);
    s.practice.insert(m.field, 95.);
    assert!(s.score(m) > base);
    assert_eq!(s.score(&l.common[NEED][1]), other);
    let results: BTreeSet<_> = (0..120)
        .map(|seed| {
            let Action::Propose {
                title,
                method,
                field,
                ..
            } = s.propose(&l, &mut Rng::keyed(seed, &[])).unwrap()
            else {
                panic!()
            };
            let candidate = l.common[NEED].iter().find(|m| m.title == title).unwrap();
            assert_eq!(field, candidate.field);
            assert!(method.starts_with(candidate.step));
            candidate.family
        })
        .collect();
    assert_eq!(results.len(), 5);
}

#[test]
fn reproducible_world_and_prefix() -> Result<()> {
    let l = Library::load();
    let first = run(&l, 17101, 12, 5)?;
    let again = run(&l, 17101, 12, 5)?;
    let longer = run(&l, 17101, 12, 7)?;
    assert_eq!(first, again);
    let prefix = first["rows"].as_array().unwrap();
    assert!(!prefix.is_empty());
    assert_eq!(
        prefix.as_slice(),
        &longer["rows"].as_array().unwrap()[..prefix.len()]
    );
    Ok(())
}

#[test]
fn real_judge_rejects_invalid_skill_and_overflow() -> Result<()> {
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let sim = Sim::create(
        Path::new(":memory:"),
        Pack::load(&pack)?,
        17101,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let w = &sim.world;
    let at = w.now;
    let id = *w
        .residents
        .iter()
        .find(|(_, r)| r.age(at) >= 18 && !r.real && life::available(r, at))
        .unwrap()
        .0;
    let lib = Library::load();
    // Все 196 × 4 проверяем без записи. Географию и дату выбирает не судья,
    // а отдельный фильтр: это проверка только игровых правил и контракта.
    for (key, methods) in lib.common.iter().chain(&lib.city) {
        let local = lib.local.iter().find(|n| n.id == *key);
        let need = local.map_or(*key, |n| &n.problem);
        let constraints = local.map_or("", |n| &n.game.constraints);
        for m in methods {
            for track in [Track::Research, Track::Venture, Track::Art, Track::Civic] {
                let action = Action::Propose {
                    title: m.title.into(),
                    need: need.into(),
                    method: m.describe(track, constraints),
                    field: m.field.into(),
                    track,
                    parent: None,
                    invite: None,
                };
                assert_eq!(judge(w, id, at, &action)?, None, "{action:?}");
            }
        }
    }
    let mut action = pick(&sample(&sample_view()), &lib).unwrap();
    assert_eq!(judge(w, id, at, &action)?, None);
    if let Action::Propose { field, .. } = &mut action {
        *field = "invented".into()
    }
    assert!(judge(w, id, at, &action)?.is_some());
    if let Action::Propose { field, method, .. } = &mut action {
        *field = "teaching".into();
        *method = "Я".repeat(241)
    }
    assert!(judge(w, id, at, &action)?.is_some());
    Ok(())
}
