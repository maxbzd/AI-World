//! Tests use fresh synthetic worlds only. No saves, user profiles or providers.
use aiworld_core::{
    life::{self, Choice},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Loan, Marital, Occupation, WorkSchedule},
    pack::Pack,
    sim::Sim,
    world::Business,
};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn make(name: &str) -> (Sim, PathBuf) {
    let path = std::env::temp_dir().join(format!("god43-{}-{name}.db", std::process::id()));
    (Sim::create(&path, pack(), 4301, 16, brain()).unwrap(), path)
}
fn edit(s: &mut Sim, ids: &[u32], changes: Value) -> bool {
    let changes = serde_json::from_value(changes).unwrap();
    match s.god(ids.to_vec(), vec![GodOp::Edit { changes }], "") {
        Ok(()) => true,
        Err(e) => {
            eprintln!("rejected: {e}");
            false
        }
    }
}
fn remove(s: Sim, path: PathBuf) {
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn sparse_changes_preserve_zeroes_empty_and_replay() {
    let (mut s, p) = make("sparse");
    let r = s.world.residents[&2].clone();
    let schema = s.world.editor_fields(&s.pack, &[2]).unwrap();
    let get = |key: &str| schema.iter().find(|f| f.key == key).unwrap().value.clone();
    assert_eq!(get("wage"), json!(r.wage_minor as f64 / 100.));
    assert_eq!(get("city"), r.city);
    assert_eq!(get("followers"), r.followers);
    assert_eq!(get("health"), json!(r.body.health));
    assert_eq!(get("openness"), json!(r.traits.openness));
    assert!(
        s.world
            .editor_fields(&s.pack, &[1, 2])
            .unwrap()
            .iter()
            .any(|f| f.key == "name" && f.mixed && f.value.is_null())
    );
    assert!(
        edit(
            &mut s,
            &[2],
            json!({"portrait.biography":"Живёт у моря.","portrait.goals.short_term":["Прогулка"],"cash":0,"practice.sales":41,"add_dummy":0})
        ) == false
    );
    assert!(edit(
        &mut s,
        &[2],
        json!({"portrait.biography":"Живёт у моря.","portrait.goals.short_term":["Прогулка"],"cash":0,"practice.sales":41})
    ));
    assert!(edit(
        &mut s,
        &[2],
        json!({"portrait.biography":"","portrait.goals.short_term":[],"memory":"Прогулка с подругой","followers":9})
    ));
    assert!(edit(
        &mut s,
        &[2],
        json!({"followers":0,"health":0,"openness":0})
    ));
    assert_eq!(s.world.residents[&2].name, r.name);
    assert_eq!(s.world.residents[&2].wage_minor, r.wage_minor);
    assert_eq!(s.world.residents[&2].followers, 0);
    assert_eq!(s.world.residents[&2].cash_minor, 0);
    let d = s.world.digest();
    drop(s);
    let s = Sim::open(&p, pack(), brain()).unwrap();
    assert_eq!(d, s.world.digest());
    let portrait = s.world.residents[&2].portrait.as_ref().unwrap();
    assert_eq!(portrait.memories[0], "Прогулка с подругой");
    assert!(portrait.biography.is_empty() && portrait.goals.short_term.is_empty());
    assert_eq!(s.world.paths[&2].skills["sales"].practice, 41.);
    remove(s, p);
}

#[test]
fn no_partial_group_or_protected_changes() {
    let (mut s, p) = make("invalid");
    s.world.residents.get_mut(&1).unwrap().real = true;
    let d = s.world.digest();
    let seq = s.store.last_seq().unwrap();
    for bad in [
        json!({}),
        json!({"name":""}),
        json!({"age":-1}),
        json!({"name":"А","id":12}),
        json!({"cash":200,"add":-2}),
        json!({"wage":2.001}),
        json!({"health":101}),
        json!({"real":false}),
        json!({"history":"X"}),
        json!({"alive":false}),
        json!({"illness":"cold"}),
        json!({"meeting":"тема","name":"А"}),
        json!({"openness":"0.5"}),
        json!({"practice.typo":4}),
        json!({"worth":0}),
        json!({"portrait.goals.long_term":[false]}),
        json!({"district":"неизвестный"}),
    ] {
        assert!(!edit(&mut s, &[2, 1], bad));
    }
    assert!(!edit(&mut s, &[2, 999999], json!({"name":"А"})));
    assert!(!edit(&mut s, &[2, 2], json!({"name":"А"})));
    assert!(s.god(vec![1], vec![GodOp::Kill], "").is_err());
    assert_eq!(d, s.world.digest());
    assert_eq!(seq, s.store.last_seq().unwrap());
    assert!(edit(&mut s, &[2, 1], json!({"meeting":"Обсудить фильм"})));
    assert_eq!(s.store.last_seq().unwrap(), seq + 1);
    for id in [1, 2] {
        assert!(
            s.world.residents[&id].portrait.as_ref().unwrap().memories[0]
                .contains("Обсудить фильм")
        );
    }
    remove(s, p);
}

#[test]
fn salary_is_a_single_contract_and_not_a_new_job() {
    let (mut s, p) = make("wage");
    let now = s.world.now;
    let job = Occupation {
        field: "cooking".into(),
        schedule: WorkSchedule::Shifts,
    };
    let r = s.world.residents.get_mut(&2).unwrap();
    r.occupation = Some(job.clone());
    r.profession = Some("Пекарь ночной смены".into());
    r.employer = Some(61);
    r.job_since = Some(now);
    s.world.businesses.insert(
        61,
        Business {
            id: 61,
            name: "Булочная".into(),
            archetype: "bakery".into(),
            pitch: String::new(),
            owner: 3,
            city: r.city.clone(),
            district: r.district.clone(),
            founded: now,
            cash_minor: 10_000_000,
            fit: 0.6,
            target_staff: 1,
            wage_minor: 2_000_000,
            employees: [(2, r.wage_minor)].into(),
            stakes: Default::default(),
            reputation: 0.5,
            marketing: 0.,
            open: true,
            closed: None,
            revenue_last: 0,
            profit_last: 0,
            months_loss: 0,
            funding_ask: None,
            products: vec![],
            sales_month: 0,
            float_pct: 0.,
        },
    );
    assert!(edit(&mut s, &[2], json!({"wage":12765.43})));
    let r = &s.world.residents[&2];
    assert_eq!(r.occupation, Some(job));
    assert_eq!(r.employer, Some(61));
    assert_eq!(r.job_since, Some(now));
    assert_eq!(r.wage_minor, 1276543);
    assert_eq!(s.world.businesses[&61].employees.get(&2), Some(&1276543));
    assert!(!edit(&mut s, &[2], json!({"schedule":"freelance"})));
    assert!(edit(&mut s, &[2], json!({"schedule":"part_time"})));
    assert_eq!(s.world.residents[&2].employer, Some(61));
    assert!(edit(&mut s, &[2], json!({"profession":""})));
    assert!(!s.world.businesses[&61].employees.contains_key(&2));
    assert_eq!(s.world.residents[&2].employer, None);
    assert_eq!(s.world.residents[&2].wage_minor, 0);
    assert!(s.world.residents[&2].occupation.is_none());
    remove(s, p);
}

#[test]
fn links_and_collateral_are_updated_at_both_ends() {
    let (mut s, p) = make("links");
    let now = s.world.now;
    for id in [1, 2] {
        let r = s.world.residents.get_mut(&id).unwrap();
        r.marital = Marital::Single;
        r.partner = None;
        r.born = now.plus_days(-10000);
        r.mother = None;
        r.father = None;
        r.children.clear();
    }
    assert!(edit(
        &mut s,
        &[2],
        json!({"partner":"1","peer":"1","closeness":0.7})
    ));
    assert_eq!(s.world.residents[&1].partner, Some(2));
    assert_eq!(s.world.residents[&1].relations[&2], 0.7);
    assert!(edit(&mut s, &[2], json!({"married":true})));
    assert_eq!(s.world.residents[&1].marital, Marital::Married);
    assert!(edit(&mut s, &[2], json!({"partner":"0"})));
    assert_eq!(s.world.residents[&1].marital, Marital::Divorced);
    assert_eq!(s.world.residents[&1].partner, None);
    let r = s.world.residents.get_mut(&2).unwrap();
    r.owns_home = true;
    r.home_value_minor = 10_000_000;
    r.loans.push(Loan {
        id: 51,
        kind: "mortgage".into(),
        principal_minor: 500000,
        apr: 0.15,
        payment_minor: 0,
        months_left: 12,
        missed: 0,
    });
    assert!(!edit(&mut s, &[2], json!({"home":false})));
    s.world.residents.get_mut(&2).unwrap().home_to_property(now);
    assert_eq!(s.world.residents[&2].properties[0].loan, Some(51));
    assert!(edit(&mut s, &[2], json!({"loan.51":2500})));
    assert_eq!(
        s.world.residents[&2].loans[0].payment_minor,
        aiworld_core::bank::annuity(250000, 0.15, 12)
    );
    assert!(edit(&mut s, &[2], json!({"loan.51":0})));
    assert!(s.world.residents[&2].loans.is_empty());
    assert_eq!(s.world.residents[&2].properties[0].loan, None);
    remove(s, p);
}

#[test]
fn paired_worlds() {
    let (initial, p) = make("source");
    let digest = initial.world.digest();
    for key in ["control", "name", "wage", "skill"] {
        let dest = p.with_extension(format!("{key}.db"));
        initial.fork(&dest, None).unwrap();
        let mut s = Sim::open(&dest, pack(), brain()).unwrap();
        assert_eq!(digest, s.world.digest());
        let t = s.world.now;
        let id = 2;
        let peer = 1;
        if key != "control" {
            let v = match key {
                "name" => json!("Лада Тихая"),
                "wage" => json!(61000),
                "skill" => json!(90),
                _ => unreachable!(),
            };
            assert!(edit(&mut s, &[id], json!({(key):v})));
        }
        if key == "name" {
            assert_eq!(s.world.view(id, t).name, "Лада Тихая");
        }
        let field = life::field(&s.world.residents[&id]).to_string();
        let practice = Choice {
            activity: "practice".into(),
            subject: field.clone(),
            ..Default::default()
        };
        s.set_turn(id, Some(practice.clone())).unwrap();
        let message = Choice {
            activity: "message".into(),
            who: peer,
            text: "Как твой день?".into(),
            ..Default::default()
        };
        let action = s
            .act_now(
                id,
                "Узнать как дела",
                vec![message.primitive()],
                t.plus_minutes(1),
            )
            .unwrap();
        assert!(action[0].ok);
        let from = s
            .world
            .view(peer, t.plus_minutes(2))
            .inbox
            .iter()
            .find(|m| m.from_id == id)
            .map(|m| m.from.clone())
            .unwrap();
        assert_eq!(from, s.world.residents[&id].name);
        for day in [1, 7, 30] {
            let now = t.plus_days(day);
            s.run_until(now).unwrap();
            let r = &s.world.residents[&id];
            let path = s.world.paths.get(&id);
            let minutes = (0..day)
                .map(|d| {
                    if r.profession.is_none() {
                        0
                    } else {
                        r.occupation
                            .as_ref()
                            .map_or(WorkSchedule::FullTime, |o| o.schedule)
                            .minutes(t.plus_days(d))
                    }
                })
                .sum::<i64>();
            let valid = [
                "practice", "job", "raise", "extra", "party", "invite", "message", "date",
            ]
            .iter()
            .filter(|a| {
                Choice {
                    activity: a.to_string(),
                    subject: field.clone(),
                    who: peer,
                    text: "Привет".into(),
                }
                .validate(&s.world, r, now)
                .is_ok()
            })
            .count();
            println!(
                "pair {key} d={day} from={from} scheduled_min={minutes} valid={valid}/8 wages={} skill={} effective={} practice={} player={:?} log_days={}",
                r.life.earned_wages,
                r.skill,
                life::effective(&s.world, r, &field, now),
                path.and_then(|p| p.skills.get(&field))
                    .map_or(0., |x| x.practice),
                path.and_then(|p| p.last_player.as_ref())
                    .map(|p| (&p.activity, p.change)),
                path.map_or(0, |p| p.days.len())
            );
        }
        let d = s.world.digest();
        drop(s);
        let s = Sim::open(&dest, pack(), brain()).unwrap();
        assert_eq!(s.world.digest(), d);
        remove(s, dest);
    }
    remove(initial, p);
}
