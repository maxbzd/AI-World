//! Deliberately constructed worlds. These are regressions, never prevalence data.
use super::*;
use aiworld_core::{
    lab48::{Interest, State},
    llm::parse_action,
    mind::DecomposeRequest,
    model::ResolvedAction,
    studio::{Founder, Scenario},
};

fn setup(arm: &str) -> Result<Sim> {
    let mut st = State::default();
    let seed = (1..=10000)
        .find(|seed| {
            st.origin = *seed;
            (1..=3).all(|i| st.choice(i).interest == Interest::Either)
        })
        .unwrap();
    let mut s = create(Path::new(":memory:"), seed, 4, arm)?;
    let w = &mut s.world;
    for (id, r) in &mut w.residents {
        r.born = SimTime::from_ymd(if *id == 4 { 1952 } else { 1990 }, 1, *id);
        r.name = ["Alex", "Eva", "Eva Gray", "Ana"][*id as usize - 1].to_string();
        r.sex = if *id == 1 { Sex::Male } else { Sex::Female };
        r.city = "kyiv".into();
        r.district = "center".into();
    }
    for id in [2, 3] {
        for d in [0, 1] {
            exchange(w, id, d, 0.45);
        }
    }
    w.now = w.start.plus_days(30);
    Ok(s)
}

fn exchange(w: &mut World, other: u32, day: i64, d: f32) {
    let mut a = ResolvedAction::new(Primitive::Meet {
        who: other,
        place: "park".into(),
    });
    a.ok = true;
    a.effects = vec![
        (1, Delta::Relation { with: other, d }),
        (other, Delta::Relation { with: 1, d }),
    ];
    w.apply(
        w.start.plus_days(day),
        &Event::ActionResolved {
            id: 1,
            intent: "fixture".into(),
            actions: vec![a],
        },
    );
}

fn ask(i: u32) -> Primitive {
    parse_action(&json!({"kind":"date","who":i}))
}
fn permitted(w: &World, i: u32, j: u32) -> bool {
    lab48::gate(w, &w.residents[&i], &ask(j), w.now, &mut false).is_ok()
}

fn rules() -> Result<()> {
    let mut s = setup("B")?;
    let w = &mut s.world;
    let initial = w.clone();
    assert!(permitted(w, 1, 2) && permitted(w, 2, 1));
    let before = w.lab48.choice(1);
    let r = w.residents.get_mut(&1).unwrap();
    r.body.appearance = 0.;
    r.profession = Some("Пекарь".into());
    r.traits.extraversion = 0.;
    w.apply(w.now, &Event::Reseeded { seed: 17 });
    assert_eq!(before, w.lab48.choice(1));
    for id in [1, 2] {
        for case in 0..=8 {
            *w = initial.clone();
            let r = w.residents.get_mut(&id).unwrap();
            match case {
                0 => r.real = true,
                1 => r.born = w.now.plus_days(-365 * 17),
                2 => r.alive = false,
                3 => r.city = "london".into(),
                4 => r.away = Some(("warsaw".into(), w.now.plus_days(2))),
                5 => r.deployed = true,
                6 => r.jail_until = Some(w.now.plus_days(2)),
                7 => r.father = Some(9999),
                _ => r.mother = Some(id),
            }
            assert!(!permitted(w, 1, 2) && !permitted(w, 2, 1));
        }
    }
    *w = initial.clone();
    assert!(!permitted(w, 1, 1) && !permitted(w, 1, 99));
    w.residents.get_mut(&1).unwrap().mother = Some(4);
    w.residents.get_mut(&2).unwrap().mother = Some(4);
    assert!(!permitted(w, 1, 2));
    *w = initial.clone();
    w.residents.get_mut(&2).unwrap().father = Some(1);
    assert!(!permitted(w, 1, 2));
    *w = initial.clone();
    w.residents.get_mut(&3).unwrap().partner = Some(2);
    assert!(!permitted(w, 1, 2));
    *w = initial.clone();
    w.residents.get_mut(&2).unwrap().city = "warsaw".into();
    assert!(!permitted(w, 1, 2));
    w.residents.get_mut(&2).unwrap().city = "kyiv".into();
    assert!(permitted(w, 1, 2));
    let mut one = create(Path::new(":memory:"), 480001, 1, "C")?;
    one.run_until(one.world.start.plus_days(90))?;
    assert_eq!(one.world.residents[&1].partner, None);
    Ok(())
}

fn gradual() -> Result<()> {
    let mut s = setup("B")?;
    let w = &mut s.world;
    let original = w.lab48.clone();
    w.lab48 = State::default();
    w.lab48.options = original.options;
    w.lab48.origin = original.origin;
    for _ in 0..2 {
        exchange(w, 2, 0, 0.2);
    }
    assert!(!permitted(w, 1, 2));
    exchange(w, 2, 2, 0.01); // unhappy encounter gives both sides a tiny delta in R6
    assert!(!permitted(w, 1, 2));
    exchange(w, 2, 3, 0.2);
    w.now = w.start.plus_days(4);
    assert!(!permitted(w, 1, 2));
    let first = (5..=21)
        .find(|i| {
            w.now = w.start.plus_days(*i);
            permitted(w, 1, 2)
        })
        .unwrap();
    w.lab48.options.as_mut().unwrap().frequency = Frequency::Rare;
    assert!(!permitted(w, 1, 2));
    w.now = w.start.plus_days(3 * first);
    assert!(permitted(w, 1, 2));
    w.now = w.start.plus_days(120);
    assert!(!permitted(w, 1, 2));
    let mut off = setup("B-off")?;
    let a = off.act_now(1, "model", vec![ask(2)], off.world.now)?;
    assert!(!a[0].ok && a[0].effects.is_empty());
    assert!(off.world.view(1, off.world.now).lab48.unwrap().is_empty());
    let mut same = setup("C")?;
    same.world.residents.get_mut(&1).unwrap().sex = Sex::Female;
    assert!(!permitted(&same.world, 1, 2));
    assert!(
        same.act_now(
            1,
            "visit",
            vec![Primitive::Meet {
                who: 2,
                place: "park".into()
            }],
            same.world.now
        )?[0]
            .ok
    );
    Ok(())
}

fn asymmetric() -> Result<()> {
    let mut s = setup("B")?;
    let mut st = s.world.lab48.clone();
    st.origin = (1..10000)
        .find(|seed| {
            st.origin = *seed;
            st.choice(1).likes(Sex::Female) && st.choice(2).interest == Interest::Alone
        })
        .unwrap();
    s.world.lab48 = st;
    assert!(s.world.view(1, s.world.now).lab48.unwrap().contains(&2));
    assert!(!s.world.view(2, s.world.now).lab48.unwrap().contains(&1));
    let at = s.world.now;
    let result = s.act_now(1, "model", vec![ask(2)], at)?;
    assert!(lab48::refused(&result[0]) && result[0].effects.is_empty());
    assert!(!lab48::refused(
        &s.act_now(1, "retry", vec![ask(2)], at)?[0]
    ));
    assert!(!s.world.residents[&1].marital.paired());
    assert!(s.world.lab48.track(1, 2).pause_until > at.0 / 1440);
    let mut cool = setup("B")?;
    cool.world
        .residents
        .get_mut(&2)
        .unwrap()
        .relations
        .insert(1, -0.1);
    assert!(lab48::refused(
        &cool.act_now(1, "one-sided", vec![ask(2)], at)?[0]
    ));
    cool.world
        .residents
        .get_mut(&2)
        .unwrap()
        .relations
        .insert(1, 0.9);
    assert!(!permitted(&cool.world, 2, 1));
    cool.world.now = at.plus_days(30);
    assert!(permitted(&cool.world, 2, 1));
    Ok(())
}

fn names_and_races() -> Result<()> {
    let mut legacy = setup("A")?;
    let mut new = setup("B")?;
    for (s, intent, want) in [
        (&legacy, "ask Eva Gray out", vec![ask(2)]),
        (&new, "ask #3 out", vec![ask(3)]),
        (&new, "ask Eva Gray out", vec![]),
        (&new, "ask #99 out", vec![]),
    ] {
        let view = s.world.view(1, s.world.now);
        let parsed = brain().decompose(
            &s.store,
            &DecomposeRequest {
                view,
                intent: intent.into(),
            },
        )?;
        assert_eq!(parsed, want);
    }
    let at = legacy.world.now;
    assert_eq!(
        serde_json::to_string(&legacy.world.view(1, at))?,
        serde_json::to_string(&new.world.view(1, at))?
    );
    assert_eq!(
        lab48::decision_key(&new.world, "ask #3 out"),
        Some(fnv1a("ask Eva Gray out".as_bytes()))
    );
    let mut moving = setup("B")?;
    let mixed = moving.act_now(
        1,
        "travel and date",
        vec![
            Primitive::Travel {
                city: "warsaw".into(),
                days: 4,
            },
            ask(2),
        ],
        at,
    )?;
    assert_eq!(mixed.len(), 2);
    assert!(!mixed[1].ok && mixed[1].effects.is_empty());
    let before = legacy.world.clone();
    let mut witness = None;
    for i in 0..100 {
        legacy.world = before.clone();
        let intent = format!("two-{i}");
        let a = legacy.act_now(1, &intent, vec![ask(2), ask(3)], at)?;
        if a.len() == 2 && a[0].ok && a[1].ok {
            witness = Some(intent);
            break;
        }
    }
    let intent = witness.expect("unpatched R6 race");
    assert_eq!(legacy.world.residents[&2].partner, Some(1));
    assert_eq!(legacy.world.residents[&1].partner, Some(3));
    let a = new.act_now(1, &intent, vec![ask(2), ask(3)], at)?;
    assert!(a[0].ok && !a[1].ok && a[1].effects.is_empty());
    assert!(!new.act_now(3, "other", vec![ask(1)], at)?[0].ok);
    dossiers(&new)?;
    let proposal = parse_action(&json!({"kind":"propose","who":2}));
    assert!(!new.act_now(1, "early", vec![proposal.clone()], at)?[0].ok);
    let later = at.plus_days(91);
    // An existing pair is preserved even when a new relationship would be disallowed.
    new.world.lab48.options.as_mut().unwrap().frequency = Frequency::Off;
    assert!(
        lab48::gate(
            &new.world,
            &new.world.residents[&1],
            &proposal,
            later,
            &mut false
        )
        .is_ok()
    );
    new.world.lab48.options.as_mut().unwrap().frequency = Frequency::Regular;
    let a = new.act_now(1, "leave", vec![Primitive::Breakup, proposal], later)?;
    assert!(a[0].ok && !a[1].ok);
    new.world.now = later.plus_days(46);
    assert!(!permitted(&new.world, 1, 2));
    exchange(&mut new.world, 2, 125, 0.2);
    exchange(&mut new.world, 2, 128, 0.2);
    new.world.now = later.plus_days(44);
    assert!(!permitted(&new.world, 1, 2));
    new.world.now = later.plus_days(45);
    assert!(permitted(&new.world, 1, 2));
    dossiers(&new)?;
    println!(
        "R6 dual acceptance reproduced on {:?}, seed {}; B serialized, second candidate blocked",
        intent, new.world.seed
    );
    Ok(())
}

fn link(a: u32, b: u32, kind: &str) -> Value {
    json!({"from":a,"to":b,"kind":kind,"scores":[98,98,96,0,96,0],"story":"fictional"})
}

fn studio() -> Result<()> {
    let mut s = setup("B")?;
    let seed = s.world.seed;
    // Use a real unedited pending studio, not the date fixture's transient residents.
    s = create(Path::new(":memory:"), seed, 3, "B")?;
    s.store.meta_set("studio", "pending")?;
    let mut founders: Vec<_> = (1..=3).map(|i| s.studio_random_founder(i)).collect();
    for f in &mut founders {
        f.age = if f.id == 3 { 65 } else { 29 };
        f.sex = if f.id == 1 { Sex::Male } else { Sex::Female };
        f.profession = None;
        f.occupation = None;
        f.wage = 0.;
    }
    founders[1].city = founders[0].city.clone();
    founders[1].district = founders[0].district.clone();
    let rev = format!("{:016x}", s.world.digest());
    let pair = vec![link(1, 2, "пара"), link(2, 1, "пара")];
    let scenario =
        |links: Vec<Value>| serde_json::from_value::<Scenario>(json!({"links":links})).unwrap();
    let valid = |roster: &[Founder], links: Vec<Value>| {
        s.studio_validate(roster.to_vec(), &rev, scenario(links))
            .is_ok()
    };
    assert!(valid(&founders, pair.clone()));
    assert!(!valid(&founders, vec![link(1, 2, "пара")]));
    assert!(!valid(
        &founders,
        vec![link(1, 2, "пара"), link(2, 1, "брак")]
    ));
    let mut cold = pair.clone();
    cold[1]["scores"] = json!([0, 15, 5, 0, 0, 80]);
    assert!(!valid(&founders, cold));
    let mut relatives = pair.clone();
    relatives.extend([link(1, 3, "родитель"), link(2, 3, "родитель")]);
    assert!(!valid(&founders, relatives));
    let mut invalid = founders.clone();
    invalid[1].real = true;
    assert!(!valid(&invalid, pair.clone()));
    invalid[1].real = false;
    invalid[1].age = 17;
    assert!(!valid(&invalid, pair.clone()));
    s.start_scenario(founders, &rev, scenario(pair))?;
    assert_eq!(s.world.residents[&1].partner, Some(2));
    dossiers(&s)?;
    Ok(())
}

fn archived() -> Result<()> {
    for arm in ["A", "B", "C"] {
        let mut s = setup(arm)?;
        let t = s.world.now;
        s.world.apply(
            t,
            &Event::Effects {
                id: 1,
                cause: "fixture".into(),
                effects: vec![(
                    1,
                    Delta::Couple {
                        with: 2,
                        status: Marital::Dating,
                    },
                )],
            },
        );
        s.world.apply(
            t,
            &Event::Died {
                id: 2,
                cause: "fixture".into(),
            },
        );
        assert_eq!(s.world.residents[&1].marital, Marital::Widowed);
        assert_eq!(s.world.residents[&2].partner, Some(1)); // immutable history
        let card = dossier(&s.world, &s.pack, 2, &[]).unwrap();
        if arm == "A" {
            assert_eq!(card["love"]["partner"]["id"], 1);
        } else {
            assert!(card["love"]["partner"].is_null());
            assert_eq!(card["love"]["historical_partner"]["id"], 1);
            assert!(permitted(&s.world, 1, 3)); // no veto from the deceased partner
            assert!(!permitted(&s.world, 1, 2));
        }
        dossiers(&s)?;
    }
    Ok(())
}

fn persistence() -> Result<()> {
    let db = Path::new("lab48-check.db");
    ensure!(!db.exists(), "use a fresh lab directory");
    let mut s = create(db, 480002, 48, "C")?;
    s.run_until(s.world.start.plus_days(45))?;
    let state = s.world.lab48.clone();
    let digest = s.world.digest();
    drop(s);
    let mut reloaded = Sim::open_saved(db, pack()?, brain())?;
    assert_eq!(digest, reloaded.world.digest());
    assert_eq!(state, reloaded.world.lab48);
    reloaded.run_until(reloaded.world.start.plus_days(90))?;
    let replay = run(480002, 48, 90, "C")?;
    assert_eq!(
        replay["digest"],
        format!("{:016x}", reloaded.world.digest())
    );
    assert_eq!(
        replay["journal"],
        format!(
            "{:016x}",
            fnv1a(&serde_json::to_vec(&reloaded.store.load_events()?)?)
        )
    );
    for bad in [
        "null",
        "{\"frequency\":\"Regular\"}",
        "{\"frequency\":\"Invalid\",\"different_only\":false}",
        "{}",
    ] {
        reloaded.store.meta_set(lab48::KEY, bad)?;
        assert!(Sim::open_saved(db, pack()?, brain()).is_err());
    }
    Ok(())
}

pub fn all() -> Result<()> {
    for (name, test) in [
        ("eligibility", rules as fn() -> Result<()>),
        ("contact, frequency and mode", gradual),
        ("asymmetry and refusal", asymmetric),
        (
            "name collision, concurrent claims, breakup and reunion",
            names_and_races,
        ),
        ("founding scenario", studio),
        ("historical partner and live survivor", archived),
        ("restart and corrupt key", persistence),
    ] {
        test()?;
        println!("ok: {name}");
    }
    Ok(())
}

pub fn legacy() -> Result<()> {
    let path = Path::new("r6-lab48.db");
    let before = std::fs::read(path)?;
    let old = Sim::open_saved(path, pack()?, brain())?;
    assert!(old.world.lab48.options.is_none());
    let digest = format!("{:016x}", old.world.digest());
    let journal = format!(
        "{:016x}",
        fnv1a(&serde_json::to_vec(&old.store.load_events()?)?)
    );
    dossiers(&old)?;
    drop(old);
    assert_eq!(fnv1a(&before), fnv1a(&std::fs::read(path)?));
    assert!(before == std::fs::read(path)?);
    println!("480001 {digest} {journal}");

    let pair = Path::new("r6-pair.db");
    let copy = std::fs::read(pair)?;
    let old = Sim::open_saved(pair, pack()?, brain())?;
    assert!(old.world.lab48.options.is_none());
    assert_eq!(old.world.residents[&1].partner, Some(2));
    assert_eq!(old.world.residents[&1].sex, old.world.residents[&2].sex);
    dossiers(&old)?;
    drop(old);
    assert!(copy == std::fs::read(pair)?);
    Ok(())
}
