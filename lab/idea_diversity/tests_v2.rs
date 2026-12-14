use super::*;
use aiworld_core::{initiatives::Card, mind::sample_view};

const NEED: &str = "Сменная работа мешает закончить курс";

fn simple(v: &ResidentView) -> Situation<'_> {
    Situation {
        view: v,
        at: SimTime::parse(&v.date).unwrap(),
        need: NEED,
        track: Track::Research,
        invite: None,
        practice: BTreeMap::new(),
    }
}

fn card(m: &Method, at: SimTime) -> Card {
    Card {
        id: 20,
        owner: 2,
        partner: None,
        invite: None,
        title: m.title.into(),
        need: NEED.into(),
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

fn world() -> Result<Sim> {
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    Sim::create(
        Path::new(":memory:"),
        Pack::load(&pack)?,
        17101,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}

#[test]
fn candidate_rejects_duplicates_but_not_another_step_with_shared_prefix() -> Result<()> {
    let lib = Library::load();
    let policy = Policy::load(&lib)?;
    let mut v = sample_view();
    let m = lib.common[NEED].last().unwrap();
    let at = simple(&v).at;
    let existing = card(m, at);
    v.initiatives.push(existing);
    let mut s = simple(&v);
    s.practice.insert("teaching", f32::NAN);
    let options = policy.options(&lib, &s, true).unwrap();
    assert!(
        options
            .iter()
            .all(|c| c.w.is_finite() && c.w > 0. && c.m.title != m.title)
    );
    for seed in 0..32 {
        let (choice, _) = policy
            .suggest(&lib, &s, &mut Rng::keyed(seed, &[]), true)
            .unwrap();
        assert!(matches!(choice,Action::Propose{title,..} if title!=m.title));
    }
    v.initiatives[0].method = format!("{} через иное ведомство. Иная проверка.", m.step);
    assert!(
        policy
            .options(&lib, &simple(&v), true)
            .unwrap()
            .iter()
            .any(|x| x.m.title == m.title)
    );
    v.initiatives[0].owner = v.id;
    assert!(
        policy
            .options(&lib, &simple(&v), true)
            .unwrap()
            .iter()
            .all(|x| x.m.title != m.title)
    );
    Ok(())
}

#[test]
fn grouping_balances_slots_not_titles_and_practice_affects_one_field() -> Result<()> {
    let lib = Library::load();
    let policy = Policy::load(&lib)?;
    let mut v = sample_view();
    v.job = None;
    let flat = policy.options(&lib, &simple(&v), false).unwrap();
    let mut mass = BTreeMap::new();
    for c in flat {
        let w = mass.entry(c.category).or_insert(0.);
        *w += c.w;
    }
    assert_eq!(mass[&Broad::Coordination], 0.65);
    assert!(
        mass.iter()
            .filter(|(g, _)| **g != Broad::Coordination)
            .all(|(_, w)| *w == 1.)
    );
    let mut s = simple(&v);
    let normal = policy.options(&lib, &s, true).unwrap();
    s.practice.insert("teaching", 60.);
    let better = policy.options(&lib, &s, true).unwrap();
    assert!(
        normal
            .iter()
            .zip(better)
            .all(|(a, b)| if a.m.field == "teaching" {
                b.w > a.w && b.evidence.practice > 0.
            } else {
                b.w == a.w && b.evidence.practice == 0.
            })
    );
    Ok(())
}

#[test]
fn current_learning_is_not_private_future_or_unadopted() -> Result<()> {
    let lib = Library::load();
    let policy = Policy::load(&lib)?;
    let mut v = sample_view();
    let m = &lib.common[NEED][0];
    let at = simple(&v).at;
    let reference = |v: &ResidentView| {
        policy
            .options(&lib, &simple(v), true)
            .unwrap()
            .into_iter()
            .find(|p| p.m.title == m.title)
            .unwrap()
            .evidence
            .learned
    };
    v.initiatives.push(Card {
        need: "другая задача".into(),
        ..card(m, at)
    });
    assert_eq!(reference(&v), None);
    v.sources.push(20);
    assert_eq!(reference(&v), Some(20));
    v.initiatives[0].updated = at.plus_minutes(1);
    assert_eq!(reference(&v), None);
    v.initiatives[0].updated = at;
    v.initiatives[0].stage = Stage::Testing;
    assert_eq!(reference(&v), None);
    Ok(())
}

#[test]
fn missing_feasible_context_gives_no_action() -> Result<()> {
    let lib = Library::load();
    let policy = Policy::load(&lib)?;
    let mut v = sample_view();
    let pick = |s: &Situation<'_>| policy.suggest(&lib, s, &mut Rng::keyed(1, &[]), true);
    for need in ["", " ", "неизвестная задача"] {
        assert_eq!(
            pick(&Situation { need, ..simple(&v) }).unwrap_err(),
            "нет видимой задачи"
        );
    }
    v.energy = 12.99;
    assert_eq!(pick(&simple(&v)).unwrap_err(), "нет готовности");
    v.energy = 13.;
    v.cash_uah = 10.;
    assert_eq!(pick(&simple(&v)).unwrap_err(), "нет резерва");
    let local = &lib.local[0];
    v.city = local.city.clone();
    v.cash_uah = 500.;
    v.date = SimTime::from_ymd(local.available_year - 1, 12, 31).date_string();
    assert_eq!(
        pick(&Situation {
            need: &local.problem,
            ..simple(&v)
        })
        .unwrap_err(),
        "нет видимой задачи"
    );
    v.date = SimTime::from_ymd(local.available_year, 1, 1).date_string();
    let (p, _) = pick(&Situation {
        need: &local.problem,
        ..simple(&v)
    })
    .unwrap();
    assert!(matches!(p,Action::Propose{method,..} if method.ends_with(&local.game.constraints)));
    v.city = "другой".into();
    assert_eq!(
        pick(&Situation {
            need: &local.problem,
            ..simple(&v)
        })
        .unwrap_err(),
        "нет видимой задачи"
    );
    Ok(())
}

#[test]
fn all_784_v2_methods_and_failure_text_pass_real_judge() -> Result<()> {
    let lib = Library::load();
    let policy = Policy::load(&lib)?;
    let sim = world()?;
    let w = &sim.world;
    let at = w.now;
    let id = *w
        .residents
        .iter()
        .find(|(_, r)| r.age(at) >= 18 && !r.real && life::available(r, at))
        .unwrap()
        .0;
    for (key, pool) in lib.common.iter().chain(&lib.city) {
        let local = lib.local.iter().find(|n| n.id == *key);
        let need = local.map_or(*key, |n| &n.problem);
        let constraints = local.map_or("", |n| &n.game.constraints);
        let mut unique = std::collections::BTreeSet::new();
        for m in pool {
            assert!(unique.insert(policy.text(m).0));
            let (_, stop) = policy.text(m);
            for track in [Track::Venture, Track::Research, Track::Civic, Track::Art] {
                let method = policy.describe(m, track, constraints);
                assert!(
                    method.contains(&format!("Стоп: {stop}.")) && method.ends_with(constraints)
                );
                let p = Action::Propose {
                    title: m.title.into(),
                    need: need.into(),
                    method,
                    field: m.field.into(),
                    track,
                    parent: None,
                    invite: None,
                };
                assert_eq!(judge(w, id, at, &p)?, None, "{p:?}");
            }
        }
    }
    Ok(())
}

#[test]
fn protected_lineage_is_not_rewritten_or_fabricated() -> Result<()> {
    let lib = Library::load();
    let policy = Policy::load(&lib)?;
    let sim = world()?;
    let mut v = sample_view();
    v.id = *sim
        .world
        .residents
        .iter()
        .find(|(_, r)| r.age(sim.world.now) >= 18 && !r.real && life::available(r, sim.world.now))
        .unwrap()
        .0;
    v.date = sim.world.now.date_string();
    let s = simple(&v);
    let (mut a, _) = policy
        .suggest(&lib, &s, &mut Rng::keyed(8, &[]), true)
        .unwrap();
    let open = policy.outcome(&lib, &s, 8, &a, None, &sim.world, true)?;
    assert_eq!(open["mode"], "candidate");
    assert!(open["action"]["parent"].is_null());
    if let Action::Propose { parent, .. } = &mut a {
        *parent = Some(3);
    }
    let error = judge(&sim.world, v.id, s.at, &a)?;
    assert!(error.is_some());
    let protected = policy.outcome(&lib, &s, 8, &a, error, &sim.world, true)?;
    assert_eq!(protected["mode"], "protected");
    assert_eq!(protected["action"], json!(a));
    assert_eq!(protected["error"], json!(error));
    Ok(())
}

#[test]
fn v2_two_replays_and_stationary_prefix() -> Result<()> {
    let lib = Library::load();
    let p = Policy::load(&lib)?;
    let w = run_ex(&lib, Some(&p), 17101, 12, 5)?;
    assert_eq!(w, run_ex(&lib, Some(&p), 17101, 12, 5)?);
    let longer = run_ex(&lib, Some(&p), 17101, 12, 7)?;
    let short = w["rows"].as_array().unwrap();
    assert!(!short.is_empty());
    assert_eq!(
        short.as_slice(),
        &longer["rows"].as_array().unwrap()[..short.len()]
    );
    Ok(())
}
