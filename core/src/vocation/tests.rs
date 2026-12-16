// Focused independent fixtures; the paired example also runs the unmodified scheduler.
use super::*;
use crate::{
    casting::CastBrief,
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::{PersonSpec, Sim},
    studio::Founder,
};
use std::path::Path;

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn sim() -> Sim {
    // Keep the contact fixtures local; ordinary desktop generation must not do this.
    let mut single_city = pack();
    single_city.start_cities.clear();
    Sim::create_studio(":memory:".as_ref(), single_city, 44001, 6, brain()).unwrap()
}

#[test]
fn desktop_specialization_preserves_the_original_starting_cities() {
    let a = Sim::create(":memory:".as_ref(), pack(), 44001, 120, brain()).unwrap();
    let b = Sim::create_studio(":memory:".as_ref(), pack(), 44001, 120, brain()).unwrap();
    let mut cities = std::collections::BTreeSet::new();
    for (id, r) in &a.world.residents {
        let changed = &b.world.residents[id];
        assert_eq!(r.city, changed.city);
        assert_eq!(r.name, changed.name);
        assert_eq!(r.district, changed.district);
        cities.insert(&r.city);
    }
    assert!(cities.len() >= 6);
    assert!(b.world.residents.values().any(|r| r.occupation.is_some()));
}
fn add(s: &mut Sim, key: &str) -> u32 {
    let mut f = s.studio_random_founder(31);
    f.id = 31;
    f.age = 31;
    f.cash = 80_000.;
    f.body.energy = 90.;
    f.profession = Some("Составитель карт тумана".into());
    f.wage = 14_000.;
    f.portrait.daily_life.habits = vec![CRAFT.into()];
    f.portrait.daily_life.hobbies = vec!["шахматы".into()];
    f.occupation = Some(Occupation {
        field: key.into(),
        schedule: WorkSchedule::PartTime,
    });
    s.admit_founders(vec![f], &format!("{:016x}", s.world.digest()))
        .unwrap();
    31
}
fn role(s: &mut Sim, id: u32) -> &mut Resident {
    s.world.residents.get_mut(&id).unwrap()
}
fn chance(s: &Sim, id: u32, t: SimTime) -> Option<(String, ResolvedAction)> {
    let mock = brain();
    let judge = Judge {
        pack: &s.pack,
        brain: &mock,
        store: &s.store,
    };
    routine(
        &s.world,
        &s.world.residents[&id],
        t,
        t,
        &judge,
        &DecisionContext::default(),
        || 0,
    )
    .unwrap()
}
fn emit(s: &mut Sim, id: u32, del: Delta) {
    let e = Event::Effects {
        id,
        cause: "fixture".into(),
        effects: vec![(id, del)],
    };
    s.store.append(s.world.now, &e).unwrap();
    s.world.apply(s.world.now, &e);
}
fn firm(s: &mut Sim, city: &str, kind: &str) {
    emit(
        s,
        1,
        Delta::FoundBusiness {
            id: 501,
            name: "Образец".into(),
            archetype: kind.into(),
            pitch: "".into(),
            fit: 0.7,
            capital_minor: 900_000_000,
            city: city.into(),
            district: "podilskyi".into(),
            target_staff: 3,
            wage_minor: 2_000_000,
        },
    );
}

#[test]
fn calendar_statuses_are_not_employment_or_paid_overtime() {
    let mut s = sim();
    let at = s.world.start;
    for title in ["pensioner", "student", "unemployed"] {
        let r = role(&mut s, 1);
        r.occupation = None;
        r.profession = Some(title.into());
        r.wage_minor = 120_000;
        assert_eq!(work_minutes(r, at), 0);
        for action in [
            Primitive::AskRaise,
            Primitive::Quit,
            Primitive::SpendTime {
                activity: Activity::WorkExtra,
                minutes: 180,
            },
        ] {
            let a = s.act_now(1, "проверка статуса", vec![action], at).unwrap();
            assert!(!a[0].ok && a[0].cash_delta_for(1) == 0);
        }
    }
}

#[test]
fn shift_and_care_reduce_actual_budget_and_explicit_choices_win() {
    let mut s = sim();
    let id = add(&mut s, "music");
    let t = s.world.start;
    let r = role(&mut s, id);
    assert_eq!(work_minutes(r, t), 240);
    r.occupation.as_mut().unwrap().schedule = WorkSchedule::Shifts;
    assert_eq!(work_minutes(r, t), 660);
    assert_eq!(work_minutes(r, t.plus_days(2)), 0);
    r.children = vec![7];
    assert_eq!(minutes_left(r, t), 90);
    r.studying = Some(Study {
        program: "Вечерняя школа".into(),
        level: 1,
        months_left: 2,
        tuition_month_minor: 0,
        skill_bonus: 0.,
    });
    assert_eq!(minutes_left(r, t), 0);
    r.studying = None;
    assert!(!slot_open(
        &s.world,
        &s.world.residents[&id],
        t,
        t.plus_minutes(1)
    ));
    s.set_turn(
        id,
        Some(Choice {
            activity: "sleep".into(),
            ..Default::default()
        }),
    )
    .unwrap();
    assert!(chance(&s, id, t).is_none());
    s.set_turn(id, None).unwrap();
    s.world.paths.get_mut(&id).unwrap().booking = Some(life::Booking {
        host: id,
        guest: 2,
        when: t.plus_minutes(25),
        place: "park".into(),
    });
    assert!(chance(&s, id, t).is_none());
    s.world.paths.get_mut(&id).unwrap().booking = None;
    role(&mut s, id).real = true;
    assert!(chance(&s, id, t).is_none());
}

#[test]
fn no_false_orders_or_pay_on_title_only_and_no_disclosure_for_real_person() {
    let mut s = sim();
    let title = "Музыкальный архитектор облаков";
    let id = s
        .add_person(PersonSpec {
            name: "Персонаж теста".into(),
            sex: Sex::Female,
            age: 29,
            district: None,
            profession: Some(title.into()),
            cash_uah: None,
            traits: None,
            about: "".into(),
            real: true,
            brief: CastBrief::Realistic,
        })
        .unwrap();
    let r = &s.world.residents[&id];
    assert_eq!(r.profession.as_deref(), Some(title));
    assert_eq!(r.wage_minor, 0);
    assert_eq!(job_field(&s.world, r), "teamwork");
    let d = details(&s.world, r);
    assert_eq!(d["main_orders"], 0);
    assert_eq!(d["side_orders"], 0);
    assert!(context(&s.world, r, s.world.now).is_none());
    assert!(chance(&s, id, s.world.now).is_none());
}

#[test]
fn personal_trade_survives_admission_job_change_save_and_return_without_free_salary() {
    let mut s = sim();
    let id = add(&mut s, "evidence");
    let at = s.world.now;
    let title = s.world.residents[&id].profession.clone().unwrap();
    emit(
        &mut s,
        id,
        Delta::SetJob {
            profession: Some("cashier".into()),
            wage_minor: 450_000,
        },
    );
    assert_eq!(job_field(&s.world, &s.world.residents[&id]), "retail");
    let path = std::env::temp_dir().join(format!("aiworld-44-trade-{}.db", std::process::id()));
    s.fork(&path, None).unwrap();
    let mut s = Sim::open_saved(&path, pack(), brain()).unwrap();
    for (n, role_name) in ["cashier trainee", title.as_str()].into_iter().enumerate() {
        let a = s
            .act_now(
                id,
                "сменить дело",
                vec![Primitive::ChangeProfession {
                    profession: role_name.into(),
                }],
                at,
            )
            .unwrap();
        assert_eq!(a[0].ok, n == 1);
    }
    let expected = s.world.digest();
    drop(s);
    let s = Sim::open_saved(&path, pack(), brain()).unwrap();
    let r = &s.world.residents[&id];
    assert_eq!(s.world.digest(), expected);
    assert_eq!(r.profession.as_ref(), Some(&title));
    assert_eq!(job_field(&s.world, r), "evidence");
    assert!(orders_main(r));
    assert_eq!(r.wage_minor, 0);
    assert_eq!(
        crate::dossier::dossier(&s.world, &s.pack, id, &[]).unwrap()["work"]["duties"]["field"],
        "evidence"
    );
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn branches_do_not_depend_on_title_or_appearance_and_invalid_metadata_fails_closed() {
    let mut s = sim();
    let id = add(&mut s, "evidence");
    let at = s.world.start;
    let valid = Founder::from_resident(&s.world.residents[&id], at);
    for (field, schedule) in [
        ("unknown", WorkSchedule::FullTime),
        ("evidence", WorkSchedule::Freelance),
    ] {
        let mut invalid = valid.clone();
        invalid.occupation = Some(Occupation {
            field: field.into(),
            schedule,
        });
        assert!(invalid.validate(&s).is_err());
    }
    let t = (0..12)
        .map(|n| at.plus_days(n * 7))
        .find(|t| chance(&s, id, *t).is_some())
        .unwrap();
    let a = chance(&s, id, t).unwrap();
    let r = role(&mut s, id);
    r.profession = Some("Знаменитая фотомодель".into());
    r.body.appearance = 99.;
    assert_eq!(chance(&s, id, t).unwrap(), a);
    assert_eq!(a.1.cash_delta_for(id), 0);
    role(&mut s, id).occupation.as_mut().unwrap().field = "bad".into();
    assert!(chance(&s, id, t).is_none());
}

#[test]
fn publication_casting_and_stage_require_preparation_and_can_fail() {
    for key in ["writing", "photo", "music"] {
        let mut s = sim();
        let id = add(&mut s, key);
        let mut counts = [0; 3];
        let mut posts = 0;
        for n in 0..56 {
            let t = s.world.start.plus_days(n * 7);
            // Independent opportunity trials; avoid making a claim about annual fatigue.
            role(&mut s, id).body.energy = 90.;
            s.world.paths.entry(id).or_default().fatigue = 0.;
            let prior = prepared(&s.world, &s.world.residents[&id], key, false, t);
            if let Some((intent, a)) = chance(&s, id, t) {
                assert!(a.ok && a.cash_delta_for(id) <= 0 && a.minutes > 0 && a.minutes <= 90);
                let did_post = a
                    .effects
                    .iter()
                    .any(|(_, d)| matches!(d, Delta::Post { .. }));
                s.world.apply(
                    t,
                    &Event::ActionResolved {
                        id,
                        intent,
                        actions: vec![a],
                    },
                );
                let e = s.world.paths[&id].history.last().unwrap();
                match e.activity.as_str() {
                    PREPARE => {
                        assert!(!prior);
                        counts[0] += 1;
                    }
                    RESULT => {
                        assert!(prior);
                        counts[1] += 1;
                    }
                    REFUSAL => {
                        assert!(prior);
                        assert!(!e.note.contains("получилось применить на деле"));
                        assert!(
                            e.note.contains("навыка:") || e.note.contains("Навык без изменений")
                        );
                        counts[2] += 1;
                    }
                    other => panic!("{other}"),
                }
                if did_post {
                    posts += 1;
                    assert_eq!(e.activity, RESULT);
                }
                assert!(chance(&s, id, t.plus_minutes(5)).is_none());
            }
        }
        assert!(counts.iter().all(|n| *n > 0), "{key}: {counts:?}");
        assert_eq!(posts, if key == "writing" { counts[1] } else { 0 });
        assert_eq!(s.world.residents[&id].life.posts as i32, posts);
    }
}

#[test]
fn missing_fare_prevents_a_shoot_and_trusted_neighbours_must_be_local() {
    let mut s = sim();
    let id = add(&mut s, "photo");
    let city = s.world.residents[&id].city.clone();
    let t = s.world.start;
    role(&mut s, id).cash_minor = 0;
    role(&mut s, id).relations.insert(2, 0.35);
    let b = role(&mut s, 2);
    b.city = city;
    b.born = t.plus_days(-30 * 365);
    assert_eq!(network(&s.world, &s.world.residents[&id], t), 1);
    role(&mut s, 2).city = "other".into();
    assert_eq!(network(&s.world, &s.world.residents[&id], t), 0);
    for n in 0..12 {
        let now = t.plus_days(n * 7);
        if let Some((intent, a)) = chance(&s, id, now) {
            assert_eq!(a.cash_delta_for(id), 0);
            let short = a.note.contains("Не хватило на дорогу");
            s.world.apply(
                now,
                &Event::ActionResolved {
                    id,
                    intent,
                    actions: vec![a],
                },
            );
            if short {
                return;
            }
        }
    }
    panic!("no attempt made")
}

#[test]
fn same_location_filter_for_openings_direct_hire_and_application() {
    let mut s = sim();
    let id = add(&mut s, "photo");
    let t = s.world.start;
    let city = if s.world.residents[&id].city == "kyiv" {
        "berlin"
    } else {
        "kyiv"
    };
    firm(&mut s, city, "food_venue");
    assert!(!s.world.view(id, t).openings.iter().any(|b| b.id == 501));
    for (rid, p) in [
        (id, Primitive::Apply { business: 501 }),
        (
            1,
            Primitive::Hire {
                business: 501,
                person: id,
                wage_uah: 26000.,
            },
        ),
    ] {
        let result = s.act_now(rid, "вакансия", vec![p], t).unwrap();
        assert!(
            !result[0].ok && result[0].note.contains("вакансии"),
            "{result:?}"
        );
    }
    s.world.businesses.get_mut(&501).unwrap().archetype = "software_startup".into();
    assert!(!s.world.view(id, t).openings.iter().any(|b| b.id == 501));
    role(&mut s, id).occupation.as_mut().unwrap().field = "coding".into();
    assert!(s.world.view(id, t).openings.iter().any(|b| b.id == 501));
    emit(
        &mut s,
        id,
        Delta::Employ {
            business: 501,
            wage_minor: 2_000_000,
        },
    );
    let d = details(&s.world, &s.world.residents[&id]);
    assert_eq!(d["remote"], true);
    assert_eq!(d["city"], city);
    assert_eq!(d["field"], "coding");
}

#[test]
fn firm_to_outside_between_first_and_fifth_pays_only_one_month_even_after_replay() {
    let mut s = sim();
    let id = add(&mut s, "coding");
    let city = s.world.residents[&id].city.clone();
    let feb = SimTime::from_ymd(2019, 2, 1);
    s.run_until(feb.plus_minutes(-1)).unwrap();
    firm(&mut s, &city, "software_startup");
    emit(
        &mut s,
        id,
        Delta::Employ {
            business: 501,
            wage_minor: 2_000_000,
        },
    );
    let before = s.world.residents[&id].life.earned_wages;
    s.run_until(feb).unwrap();
    let record = s.world.last_pay[&id];
    assert_eq!((record.company, record.at), (Some(501), feb));
    assert!(s.finance_lines(id, feb).join("").contains("2019-03-01"));
    emit(
        &mut s,
        id,
        Delta::SetJob {
            profession: Some("cashier".into()),
            wage_minor: 1_000_000,
        },
    );
    assert!(!s.world.businesses[&501].employees.contains_key(&id));
    let path = std::env::temp_dir().join(format!("aiworld-44-pay-{}.db", std::process::id()));
    s.fork(&path, None).unwrap();
    let mut s = Sim::open_saved(&path, pack(), brain()).unwrap();
    assert_eq!(record, s.world.last_pay[&id]);
    assert!(s.finance_lines(id, feb).join("").contains("2019-03-05"));
    s.run_until(feb.plus_days(5)).unwrap();
    assert_eq!(
        s.world.residents[&id].life.earned_wages - before,
        record.net_minor
    );
    assert!(!paid(&s.world, id, SimTime::from_ymd(2019, 3, 1)));
    drop(s);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn title_is_not_a_random_seed_for_the_mock_planner() {
    use crate::mind::{Mind, ReflectRequest};
    let mut s = sim();
    let id = add(&mut s, "photo");
    let t = s.world.now;
    let mut req = ReflectRequest {
        view: s.world.view(id, t),
        reason: WakeReason::Weekly,
    };
    let baseline = MockMind.reflect(&req).unwrap();
    req.view.job = Some("Подиумная звезда".into());
    assert_eq!(baseline, MockMind.reflect(&req).unwrap());
    req.view.occupation = Some(Occupation {
        field: "music".into(),
        schedule: WorkSchedule::PartTime,
    });
    req.view
        .finance
        .push("модельный контекст без обязательств".into());
    assert_eq!(baseline, MockMind.reflect(&req).unwrap());
}

#[test]
fn paid_side_job_needs_live_offer_work_and_acceptance_once() {
    use crate::society::Action::*;
    let mut s = sim();
    let id = add(&mut s, "writing");
    let t = s.world.now;
    role(&mut s, 1).cash_minor = 6_000_000;
    role(&mut s, 1).relations.insert(id, 0.6);
    role(&mut s, id).relations.insert(1, 0.6);
    role(&mut s, 1).born = t.plus_days(-365 * 32);
    let run = |s: &mut Sim, who, action| {
        s.act_now(
            who,
            "проверка заказа",
            vec![Primitive::Society { action }],
            t,
        )
        .unwrap()
        .remove(0)
    };
    let initial = s.world.residents[&id].cash_minor;
    assert!(
        run(
            &mut s,
            1,
            Offer {
                to: id,
                brief: "Три вопроса о районе".into(),
                fee: 300,
                days: 7
            }
        )
        .ok
    );
    let deal = s.world.society.view(&s.world, id, t, false).orders[0]
        .deal
        .id;
    assert!(run(&mut s, id, Accept { deal }).ok);
    let d = details(&s.world, &s.world.residents[&id]);
    assert_eq!(d["main_orders"], 0);
    assert_eq!(d["side_orders"], 1);
    assert!(!run(&mut s, 1, Pay { deal }).ok);
    assert!(
        run(
            &mut s,
            id,
            Deliver {
                deal,
                text: "Где библиотека? Удобно ли доехать? Есть ли читальный зал?".into()
            }
        )
        .ok
    );
    assert_eq!(s.world.residents[&id].cash_minor, initial);
    assert!(run(&mut s, 1, Pay { deal }).ok);
    assert!(!run(&mut s, 1, Pay { deal }).ok);
    assert_eq!(s.world.residents[&id].cash_minor, initial + 30_000);
    assert_eq!(details(&s.world, &s.world.residents[&id])["side_orders"], 0);
}

#[test]
fn a_care_or_publication_hobby_is_not_a_salary_or_a_forced_main_trade() {
    let mut s = sim();
    let id = add(&mut s, "retail");
    let r = role(&mut s, id);
    r.occupation = None;
    r.profession = Some("cashier".into());
    r.portrait.as_mut().unwrap().daily_life.hobbies = vec![CHANNEL.into()];
    let t = s.world.start;
    let r = &s.world.residents[&id];
    assert_eq!(job_field(&s.world, r), "retail");
    assert!(context(&s.world, r, t).unwrap().contains("хобби"));
    let mut outputs = 0;
    for week in 0..20 {
        let at = t.plus_days(week * 7);
        if let Some((intent, a)) = chance(&s, id, at) {
            assert!(a.cash_delta_for(id) <= 0);
            s.world.apply(
                at,
                &Event::ActionResolved {
                    id,
                    intent,
                    actions: vec![a],
                },
            );
            if s.world.paths[&id].history.last().unwrap().activity == HOBBY_RESULT {
                outputs += 1;
            }
        }
    }
    assert!(outputs > 0);
    let r = &s.world.residents[&id];
    assert_eq!(r.wage_minor, 1_400_000);
    assert_eq!(r.life.posts as i32, outputs);
    assert_eq!(details(&s.world, r)["side_orders"], 0);
}

#[test]
fn new_field_never_earns_an_entire_week_before_start() {
    let mut s = sim();
    let id = add(&mut s, "photo");
    let start = s.world.start.plus_days(7);
    let r = role(&mut s, id);
    r.job_since = Some(start);
    assert_eq!(work_minutes(r, start.plus_days(-1)), 0);
    assert_eq!(work_minutes(r, start), 240);
    let effects = life::week(&s.world, &s.world.residents[&id], start);
    assert!(!effects.iter().any(|(_,d)| matches!(d, Delta::Life{record} if matches!(record.as_ref(),Change::Session{entry,..} if entry.activity=="work" && entry.subject=="photo"))));
}

#[test]
fn implicit_cast_follows_typed_field_not_words_in_a_manual_job() {
    let mut s = sim();
    let id = add(&mut s, "photo");
    let r = role(&mut s, id);
    r.profession = Some("Тестовое название: певец".into());
    r.portrait.as_mut().unwrap().daily_life.habits = vec![FAMILY.into()];
    assert!(protect_evenings(r));
    let glimpse = context(&s.world, &s.world.residents[&id], s.world.now).unwrap();
    assert!(
        glimpse.contains("Фотография") && glimpse.contains("240 мин") && glimpse.contains(FAMILY)
    );
    assert!(!glimpse.contains("Вокал"));
}

#[test]
fn chamber_show_checks_guest_time_charges_once_and_marks_only_actual_attendance() {
    let mut s = sim();
    let id = add(&mut s, "music");
    let t = s.world.start;
    role(&mut s, id).relations.insert(2, 0.65);
    let city = s.world.residents[&id].city.clone();
    let g = role(&mut s, 2);
    g.city = city;
    g.born = t.plus_days(-365 * 30);
    g.body.energy = 90.;
    g.occupation = None;
    g.profession = None;
    assert_eq!(
        stage_guest(&s.world, &s.world.residents[&id], t, t),
        Some(2)
    );
    s.world.paths.entry(2).or_default().booking = Some(life::Booking {
        host: 2,
        guest: 3,
        when: t.plus_minutes(240),
        place: "test".into(),
    });
    assert_eq!(stage_guest(&s.world, &s.world.residents[&id], t, t), None);
    s.world.paths.get_mut(&2).unwrap().booking = None;
    let mut performances = 0;
    for i in 0..12 {
        let now = t.plus_days(7 * i);
        let Some((intent, a)) = chance(&s, id, now) else {
            continue;
        };
        if matches!(&a.primitive, Primitive::HostEvent { .. }) {
            assert!(a.ok);
            assert_eq!(a.minutes, 300);
            assert_eq!(a.cash_delta_for(id), -10_000);
            let attended = a
                .effects
                .iter()
                .any(|(who, d)| *who == 2 && matches!(d,Delta::Relation{with,..} if *with==id));
            let busy = a.effects.iter().any(|(who, d)| {
                *who == 2
                    && matches!(d,Delta::Life{record} if matches!(record.as_ref(),Change::Busy))
            });
            assert_eq!(busy, attended);
            performances += 1;
        }
        s.world.apply(
            now,
            &Event::ActionResolved {
                id,
                intent,
                actions: vec![a],
            },
        );
    }
    assert!(performances > 0);
}
