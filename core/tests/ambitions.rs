use aiworld_core::{
    ambitions::{
        Ambitions,
        Motive::{self, *},
        Slot,
    },
    events::Event,
    initiatives::{Action, Card, Record, Stage, Step, Track},
    life::{Change, Choice, Entry},
    mind::{Brain, CacheMode, PersonView, ResidentView, sample_view},
    mock::MockMind,
    model::{Activity, Delta, Primitive, ResidentId, ResolvedAction, Sex, Stat, Traits},
    pack::Pack,
    rng::Rng,
    sim::Sim,
    time::SimTime,
};
use std::{collections::BTreeSet, path::Path};

fn day(n: i64) -> SimTime {
    SimTime(0).plus_days(n)
}

fn learner() -> ResidentView {
    ResidentView {
        date: day(0).date_string(),
        traits: Traits {
            openness: 0.95,
            conscientiousness: 0.85,
            extraversion: 0.1,
            agreeableness: 0.2,
            neuroticism: 0.6,
        },
        ..sample_view()
    }
}

fn view(t: SimTime) -> ResidentView {
    ResidentView {
        date: t.date_string(),
        ..learner()
    }
}

fn aim(a: &Ambitions, t: SimTime) -> Option<Motive> {
    a.outlook(&view(t), t).unwrap().focus.map(|f| f.motive)
}

fn spend(activity: Activity) -> Primitive {
    Primitive::SpendTime {
        activity,
        minutes: 60,
    }
}

fn resolved(id: ResidentId, actions: Vec<ResolvedAction>) -> Event {
    Event::ActionResolved {
        id,
        intent: "Не является результатом".into(),
        actions,
    }
}

fn refusal() -> Event {
    resolved(1, vec![ResolvedAction::new(spend(Activity::Study))])
}

fn sim(seed: u64, residents: u32) -> Sim {
    let pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    Sim::create(
        Path::new(":memory:"),
        pack,
        seed,
        residents,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap()
}

fn restore(a: &Ambitions) -> Ambitions {
    let raw = serde_json::to_vec(a).unwrap();
    assert!(raw.len() < 512, "{} bytes", raw.len());
    let copy = serde_json::from_slice(&raw).unwrap();
    assert_eq!(a, &copy);
    copy
}

#[test]
fn traits_and_known_bonds_not_demographics_or_todays_mood() {
    let mut v = learner();
    let state = Ambitions::new(&v, day(0)).unwrap();
    assert_eq!(aim(&state, day(0)), Some(Mastery));
    v.age = 82;
    v.sex = Sex::Male;
    v.citizenship = "new".into();
    v.job = None;
    v.mood = 0.;
    v.essence = "Не переносить в память".into();
    v.inbox[0].text = v.essence.clone();
    assert_eq!(state, Ambitions::new(&v, day(0)).unwrap());

    v.traits.extraversion = 0.99;
    v.traits.agreeableness = 0.99;
    v.traits.openness = 0.1;
    let without = Ambitions::new(&v, day(0)).unwrap();
    v.people.push(PersonView {
        id: 7,
        name: "Собеседник".into(),
        age: 42,
        job: None,
        district: "Неважно".into(),
        closeness: 0.9,
        note: v.essence.clone(),
    });
    let with = Ambitions::new(&v, day(0)).unwrap();
    assert!(
        with.outlook(&v, day(0)).unwrap().strength(Connection)
            > without.outlook(&v, day(0)).unwrap().strength(Connection)
    );
    let event = Event::StudyMonthly {
        id: 1,
        tuition_minor: 500,
    };
    let mut pair = [state, with];
    for a in &mut pair {
        assert!(a.observe(1, day(7), &event, day(7)));
        assert!(!serde_json::to_string(a).unwrap().contains(&v.essence));
    }
    assert_eq!(aim(&pair[0], day(7)), Some(Mastery));
    assert_eq!(aim(&pair[1], day(7)), Some(Connection));
}

#[test]
fn split_interests_do_not_require_a_single_goal() {
    let mut v = learner();
    v.traits.openness = 0.8;
    v.traits.conscientiousness = 0.8;
    v.traits.neuroticism = 0.8;
    let a = Ambitions::new(&v, day(0)).unwrap();
    let o = a.outlook(&v, day(0)).unwrap();
    assert!(o.focus.is_none());
    assert!(o.weight(Slot::Optional, &spend(Activity::Study), 1.) > 1.);
    assert!(o.weight(Slot::Optional, &spend(Activity::JobSearch), 1.) > 1.);
    assert!(o.weight(Slot::Optional, &spend(Activity::Socialize), 1.) > 0.);
}

#[test]
fn failure_pivots_only_after_several_weeks_and_survives_checkpoint() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let v = learner();
    let first = a.outlook(&v, day(0)).unwrap().focus.unwrap();
    assert!(a.observe(1, day(0), &refusal(), day(0)));
    let second = a.outlook(&v, day(0)).unwrap().focus.unwrap();
    assert_eq!(first.goal, second.goal);
    assert_ne!(first.step, second.step);
    assert_eq!(aim(&a, day(0)), Some(Mastery));
    let copy = restore(&a);
    assert!(!a.observe(1, day(0), &refusal(), day(30)));
    assert_eq!(a, copy);
    // Even multiple committed refusals on the first day count as one day.
    assert!(a.observe(2, day(0), &refusal(), day(0)));
    assert!(a.observe(3, day(7), &refusal(), day(7)));
    assert_eq!(aim(&a, day(7)), Some(Mastery));
    let mut restored = restore(&a);
    for x in [&mut a, &mut restored] {
        assert!(x.observe(4, day(14), &refusal(), day(14)));
        assert_eq!(aim(x, day(14)), Some(Security));
        assert!(
            !x.outlook(&view(day(14)), day(14))
                .unwrap()
                .reason
                .is_empty()
        );
        assert!(!x.observe(2, day(21), &Event::Defaulted { id: 1 }, day(21)));
    }
    assert_eq!(a, restored);
}

#[test]
fn short_burst_long_gap_and_a_real_gain_break_a_streak() {
    for schedule in [[0, 1, 2], [0, 7, 91]] {
        let mut a = Ambitions::new(&learner(), day(0)).unwrap();
        for (i, n) in schedule.into_iter().enumerate() {
            a.observe(i as u64 + 1, day(n), &refusal(), day(n));
        }
        assert_eq!(aim(&a, day(91)), Some(Mastery));
    }
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    for n in [1, 8] {
        a.observe(n, day(n as i64), &refusal(), day(n as i64));
    }
    assert!(a.observe(
        9,
        day(9),
        &Event::StudyMonthly {
            id: 1,
            tuition_minor: 5000
        },
        day(9)
    ));
    a.observe(16, day(16), &refusal(), day(16));
    assert_eq!(aim(&a, day(16)), Some(Mastery));
}

#[test]
fn actual_financial_evidence_not_a_snapshot_or_one_bad_month() {
    let mut v = learner();
    v.cash_uah = -500.;
    let mut a = Ambitions::new(&v, day(0)).unwrap();
    let shortage = Event::Distress { id: 1 };
    assert!(a.observe(1, day(0), &shortage, day(0)));
    let mut alternative = restore(&a);
    assert!(a.observe(2, day(27), &shortage, day(27)));
    assert_eq!(aim(&a, day(27)), Some(Mastery));
    assert!(a.observe(3, day(60), &shortage, day(60)));
    assert!(alternative.observe(
        3,
        day(60),
        &Event::StudyMonthly {
            id: 1,
            tuition_minor: 0
        },
        day(60)
    ));
    assert_eq!(aim(&a, day(60)), Some(Security));
    assert_eq!(aim(&alternative, day(60)), Some(Mastery));
    assert!(alternative.observe(4, day(200), &shortage, day(200)));
    assert_eq!(aim(&alternative, day(200)), Some(Mastery));
    assert!(alternative.observe(5, day(201), &Event::Defaulted { id: 1 }, day(201)));
    assert_eq!(aim(&alternative, day(201)), Some(Security));
}

#[test]
fn foreign_events_private_effects_unknown_results_and_wrong_views_leave_no_trace() {
    let v = learner();
    let mut a = Ambitions::new(&v, day(0)).unwrap();
    let mut action = ResolvedAction::new(spend(Activity::WorkExtra));
    action.ok = true;
    action.minutes = 60;
    action.note = "Мне заплатили".into();
    action.effects = vec![(2, Delta::Cash { amount: 300 })];
    for event in [
        Event::Defaulted { id: 2 },
        resolved(1, vec![action.clone()]),
        resolved(2, vec![action]),
        Event::Effects {
            id: 1,
            cause: "Плохой день".into(),
            effects: vec![(
                1,
                Delta::Stat {
                    stat: Stat::Mood,
                    d: -20.,
                },
            )],
        },
        Event::BankMonthly {
            id: 1,
            deposit_interest_minor: 0,
            payments: vec![],
            missed: vec![],
        },
    ] {
        assert!(!a.observe(10, day(1), &event, day(1)));
    }
    assert_eq!(a, Ambitions::new(&v, day(0)).unwrap());
    let mut foreign = v.clone();
    foreign.id += 1;
    assert!(a.outlook(&foreign, day(0)).is_err());
    assert!(a.follow(&foreign, day(0), None).is_err());
    assert!(a.outlook(&v, day(1)).is_err());
    assert!(Ambitions::new(&view(day(1)), day(0)).is_err());
}

#[test]
fn wait_for_the_whole_bundle_not_the_first_minutes_or_future_skill() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let before = a.clone();
    let mut lesson = ResolvedAction::new(spend(Activity::Study));
    lesson.ok = true;
    lesson.minutes = 75;
    let result = |at| {
        (
            1,
            Delta::Life {
                record: Box::new(Change::Session {
                    entry: Entry {
                        at,
                        activity: "book".into(),
                        subject: "writing".into(),
                        note: String::new(),
                        change: 1.,
                        minutes: 75,
                    },
                    skill: None,
                    strain: 0.,
                    social: 0.,
                }),
            },
        )
    };
    lesson.effects.push(result(day(1)));
    assert!(!a.observe(2, day(0), &resolved(1, vec![lesson.clone()]), day(2)));
    lesson.effects[0] = result(day(0));
    let mut rest = ResolvedAction::new(spend(Activity::Relax));
    rest.minutes = 30;
    rest.ok = true;
    let event = resolved(1, vec![lesson, rest]);
    assert!(!a.observe(2, day(0), &event, SimTime(104)));
    assert!(!a.observe(3, day(5), &Event::Defaulted { id: 1 }, day(1)));
    assert_eq!(a, before);
    assert!(a.observe(2, day(0), &event, SimTime(105)));
    assert!(a.outlook(&learner(), SimTime(104)).is_err());
    assert_eq!(
        a.outlook(&learner(), SimTime(105))
            .unwrap()
            .strength(Mastery),
        before
            .outlook(&learner(), day(0))
            .unwrap()
            .strength(Mastery)
            + 2
    );
}

#[test]
fn executed_trial_is_not_a_pass_and_must_belong_to_this_person_and_time() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let trial = |who, time| {
        let mut x = ResolvedAction::new(Primitive::Initiative {
            action: Action::Work {
                id: 3,
                note: String::new(),
            },
        });
        x.ok = true;
        x.minutes = 90;
        x.effects.push((
            1,
            Delta::Initiative {
                record: Box::new(Record::Save {
                    card: Card {
                        id: 3,
                        owner: 1,
                        partner: None,
                        invite: None,
                        title: String::new(),
                        need: String::new(),
                        method: String::new(),
                        field: "writing".into(),
                        track: Track::Research,
                        parent: None,
                        stage: Stage::Draft,
                        created: day(0),
                        updated: day(1),
                        attempts: 1,
                        fee_uah: 0,
                        users: 0,
                        owner_work: true,
                        partner_work: false,
                    },
                    step: Some(Step {
                        at: time,
                        who,
                        note: "успех".into(),
                        passed: false,
                        cost_minor: 1,
                    }),
                }),
            },
        ));
        resolved(1, vec![x])
    };
    assert!(!a.observe(2, day(1), &trial(2, day(1)), day(2)));
    assert!(!a.observe(2, day(1), &trial(1, day(2)), day(2)));
    let before = a.outlook(&learner(), day(0)).unwrap().strength(Creation);
    assert!(a.observe(2, day(1), &trial(1, day(1)), day(2)));
    assert_eq!(
        a.outlook(&view(day(2)), day(2)).unwrap().strength(Creation),
        before - 4
    );
}

#[test]
fn zero_stays_zero_exploration_survives_and_protected_choices_are_untouched() {
    let v = learner();
    let a = Ambitions::new(&v, day(0)).unwrap();
    let o = a.outlook(&v, day(0)).unwrap();
    let learn = spend(Activity::Study);
    assert!(o.weight(Slot::Optional, &learn, 1.) > 1.);
    for slot in [Slot::Player, Slot::Required] {
        assert_eq!(o.weight(slot, &learn, 2.5), 2.5);
    }
    for p in [
        spend(Activity::Sleep),
        Primitive::Leisure {
            choice: Choice {
                activity: "sleep".into(),
                ..Default::default()
            },
        },
        Primitive::ProjectReply {
            project: 1,
            accept: true,
        },
        Primitive::Initiative {
            action: Action::Reply {
                id: 2,
                accept: false,
            },
        },
        Primitive::Transfer {
            to: 2,
            amount_minor: 100,
        },
        Primitive::Date { who: 2 },
        Primitive::PlanFamily { want: true },
        Primitive::Noop,
    ] {
        assert_eq!(o.weight(Slot::Optional, &p, 2.5), 2.5);
    }
    for p in [
        learn,
        spend(Activity::Socialize),
        spend(Activity::JobSearch),
        spend(Activity::Relax),
    ] {
        for base in [0., -1., f64::NAN, f64::INFINITY] {
            assert_eq!(o.weight(Slot::Optional, &p, base), 0.);
        }
        for base in [f64::from_bits(1), 1., f64::MAX] {
            let adjusted = o.weight(Slot::Optional, &p, base);
            assert!(adjusted > 0. && adjusted.is_finite());
            assert!((0.8..=1.35).contains(&(adjusted / base)));
        }
    }
}

#[test]
fn an_actual_agenda_owns_the_goal_step_and_closure() {
    let mut sim = sim(41001, 4);
    let t = sim.world.start;
    let mut state = Ambitions::new(&sim.world.view(1, t), t).unwrap();
    let text = "Собрать словарь уличных звуков";
    let p = Primitive::Plan {
        goal: text.into(),
        next: "Записать трамвай".into(),
        to: None,
        days: 30,
    };
    assert!(sim.act_now(1, "план", vec![p], t).unwrap()[0].ok);
    let now = t.plus_days(1);
    let mut v = sim.world.view(1, now);
    let id = v.plans[0].id;
    v.plans[0].to = Some(2);
    assert!(state.follow(&v, now, Some((id, Creation))).is_err());
    v.plans[0].to = None;
    state.follow(&v, now, Some((id, Creation))).unwrap();
    let before = sim.world.digest();
    let state = restore(&state);
    let f = state.outlook(&v, now).unwrap().focus.unwrap();
    assert_eq!((f.goal, f.step), (text, "Записать трамвай"));
    assert_eq!(before, sim.world.digest());
    assert!(!serde_json::to_string(&state).unwrap().contains(text));

    let mut state = state;
    let update = |next| Primitive::Review {
        id,
        update: "Готово".into(),
        next,
        days: 30,
    };
    assert!(
        sim.act_now(
            1,
            "следующий шаг",
            vec![update(Some("Сравнить записи".into()))],
            now
        )
        .unwrap()[0]
            .ok
    );
    let v = sim.world.view(1, t.plus_days(2));
    assert_eq!(
        state
            .outlook(&v, t.plus_days(2))
            .unwrap()
            .focus
            .unwrap()
            .step,
        "Сравнить записи"
    );
    assert!(
        sim.act_now(1, "закрыть", vec![update(None)], t.plus_days(2))
            .unwrap()[0]
            .ok
    );
    let v = sim.world.view(1, t.plus_days(3));
    assert!(state.outlook(&v, t.plus_days(3)).unwrap().focus.is_none());
    let events = sim.store.load_events().unwrap();
    let (at, close) = events.last().unwrap();
    assert!(state.observe(events.len() as u64, *at, close, t.plus_days(3)));
    assert!(state.outlook(&v, t.plus_days(3)).unwrap().focus.is_none());
    state.follow(&v, t.plus_days(3), None).unwrap();
    assert!(state.observe(
        100,
        t.plus_days(5),
        &Event::StudyMonthly {
            id: 1,
            tuition_minor: 0
        },
        t.plus_days(5)
    ));
    assert_eq!(aim(&state, t.plus_days(5)), None);
}

#[test]
fn new_worlds_contain_multiple_directions_and_a_pause_without_rerolling() {
    let mut directions = BTreeSet::new();
    let mut choices = BTreeSet::new();
    let mut changed = 0;
    for seed in 51001..=51004 {
        let sim = sim(seed, 16);
        let t = sim.world.start;
        for id in sim.world.alive_ids() {
            let v = sim.world.view(id, t);
            let a = Ambitions::new(&v, t).unwrap();
            let o = a.outlook(&v, t).unwrap();
            assert_eq!(o, restore(&a).outlook(&v, t).unwrap());
            directions.insert(o.focus.as_ref().map(|f| f.motive as usize));
            let menu = [
                Activity::Study,
                Activity::Socialize,
                Activity::JobSearch,
                Activity::Relax,
            ];
            let w = menu.map(|x| o.weight(Slot::Optional, &spend(x), 1.));
            assert!(w.iter().all(|x| *x > 0.));
            let draw = |weights: &[f64]| Rng::keyed(seed, &[u64::from(id), 70]).weighted(weights);
            let baseline = draw(&[1.; 4]);
            let with = draw(&w);
            choices.insert(with);
            changed += (with != baseline) as usize;
        }
    }
    assert!(directions.contains(&None));
    assert!(directions.len() >= 4);
    assert_eq!(choices.len(), 4);
    assert!(changed > 0);
}

#[test]
fn owner_can_learn_from_a_meeting_without_reweighting_any_invitation() {
    let v = learner();
    let t = day(0);
    let mut a = Ambitions::new(&v, t).unwrap();
    let before = a.outlook(&v, t).unwrap();
    let mut meeting = ResolvedAction::new(Primitive::Meet {
        who: 2,
        place: "Сквер".into(),
    });
    meeting.ok = true;
    meeting.minutes = 120;
    meeting.effects = vec![(2, Delta::Relation { with: 1, d: 0.8 })];
    assert_eq!(before.weight(Slot::Optional, &meeting.primitive, 1.), 1.);
    assert!(!a.observe(1, t, &resolved(1, vec![meeting.clone()]), day(1)));
    meeting
        .effects
        .push((1, Delta::Relation { with: 2, d: -0.03 }));
    assert!(a.observe(2, t, &resolved(1, vec![meeting]), day(1)));
    let after = a
        .outlook(&view(day(1)), day(1))
        .unwrap()
        .strength(Connection);
    assert_eq!(after, before.strength(Connection) - 4);
}

#[test]
fn same_day_gain_ends_a_streak_and_cannot_amplify_daily_scores() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    for d in [0, 7] {
        assert!(a.observe(d as u64 + 1, day(d), &refusal(), day(d)));
    }
    let success = Event::StudyMonthly {
        id: 1,
        tuition_minor: 100,
    };
    for seq in 10..20 {
        assert!(a.observe(seq, day(7), &success, day(7)));
    }
    assert!(a.observe(21, day(14), &refusal(), day(14)));
    assert_eq!(aim(&a, day(14)), Some(Mastery));
    assert!(
        a.outlook(&view(day(14)), day(14))
            .unwrap()
            .strength(Mastery)
            < 90
    );
}

#[test]
fn a_monthly_event_can_overlap_an_action_but_not_rewind_knowledge() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let mut action = ResolvedAction::new(spend(Activity::Relax));
    action.ok = true;
    action.minutes = 60;
    action.effects.push((
        1,
        Delta::Stat {
            stat: Stat::Energy,
            d: 2.,
        },
    ));
    assert!(a.observe(1, SimTime(10), &resolved(1, vec![action]), SimTime(70)));
    let event = Event::Defaulted { id: 1 };
    assert!(!a.observe(2, SimTime(5), &event, SimTime(70)));
    assert!(!a.observe(2, SimTime(20), &event, SimTime(60)));
    assert!(a.observe(2, SimTime(20), &event, SimTime(70)));
    assert!(a.outlook(&learner(), SimTime(69)).is_err());
    assert_eq!(aim(&a, SimTime(70)), Some(Security));
}

#[test]
fn a_lesson_cannot_report_an_hour_of_progress_in_one_minute() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let mut action = ResolvedAction::new(spend(Activity::Study));
    action.ok = true;
    action.minutes = 1;
    action.effects.push((
        1,
        Delta::Life {
            record: Box::new(Change::Session {
                entry: Entry {
                    at: day(0),
                    activity: "book".into(),
                    subject: "writing".into(),
                    note: String::new(),
                    change: 1.,
                    minutes: 60,
                },
                skill: None,
                strain: 0.,
                social: 0.,
            }),
        },
    ));
    assert!(!a.observe(1, day(0), &resolved(1, vec![action]), SimTime(1)));
}

#[test]
fn search_time_is_not_a_job_and_an_accepted_job_breaks_a_streak() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    assert!(a.observe(1, day(0), &Event::Defaulted { id: 1 }, day(0)));
    let mut search = ResolvedAction::new(spend(Activity::JobSearch));
    search.ok = true;
    search.minutes = 60;
    search.effects.push((
        1,
        Delta::Stat {
            stat: Stat::Energy,
            d: -1.,
        },
    ));
    let start = a.outlook(&learner(), day(0)).unwrap().strength(Security);
    for d in [1, 8] {
        assert!(a.observe(
            d as u64 + 1,
            day(d),
            &resolved(1, vec![search.clone()]),
            day(d + 1)
        ));
    }
    assert_eq!(
        a.outlook(&view(day(9)), day(9)).unwrap().strength(Security),
        start - 8
    );
    search.effects.push((
        1,
        Delta::SetJob {
            profession: Some("teacher".into()),
            wage_minor: 100000,
        },
    ));
    assert!(a.observe(16, day(15), &resolved(1, vec![search]), day(16)));
    assert_eq!(aim(&a, day(16)), Some(Security));
    assert_eq!(
        a.outlook(&view(day(16)), day(16))
            .unwrap()
            .strength(Security),
        start - 6
    );
}

#[test]
fn invalid_durations_are_atomic_and_cannot_hide_a_later_valid_event() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let old = a.clone();
    for minutes in [-1, i64::MAX] {
        let mut invalid = ResolvedAction::new(spend(Activity::Study));
        invalid.minutes = minutes;
        let event = resolved(
            1,
            vec![ResolvedAction::new(spend(Activity::Relax)), invalid],
        );
        assert!(!a.observe(1, day(1), &event, day(2)));
        assert_eq!(a, old);
    }
    assert!(a.observe(
        1,
        day(1),
        &Event::StudyMonthly {
            id: 1,
            tuition_minor: 0
        },
        day(2)
    ));
}

#[test]
fn a_decade_of_confirmed_study_is_bounded_and_cannot_crowd_out_other_interests() {
    let mut state = Ambitions::new(&learner(), day(0)).unwrap();
    for month in 1..=120 {
        let t = day(month * 30);
        assert!(state.observe(
            month as u64,
            t,
            &Event::StudyMonthly {
                id: 1,
                tuition_minor: 500
            },
            t
        ));
    }
    let copy = restore(&state);
    let t = day(3650);
    let v = view(t);
    let o = copy.outlook(&v, t).unwrap();
    assert_eq!(o.strength(Mastery), 100);
    assert_eq!(o.weight(Slot::Optional, &spend(Activity::Study), 1.), 1.35);
    assert!(o.weight(Slot::Optional, &spend(Activity::Relax), 1.) >= 0.8);
}

/// Compare an uninterrupted fold to a restored one with repeated delivery.
/// The synthetic rows below all finish within their given day.
fn commit(a: &mut Ambitions, seq: u64, d: i64, event: &Event) {
    let mut copy = restore(a);
    let now = day(d + 1);
    assert!(a.observe(seq, day(d), event, now));
    assert!(copy.observe(seq, day(d), event, now));
    assert!(!copy.observe(seq, day(d), event, now));
    assert_eq!(*a, copy);
}

fn study() -> Event {
    Event::StudyMonthly {
        id: 1,
        tuition_minor: 100,
    }
}

fn missed_search() -> Event {
    let mut action = ResolvedAction::new(spend(Activity::JobSearch));
    action.ok = true;
    action.minutes = 60;
    action.effects.push((
        1,
        Delta::Stat {
            stat: Stat::Energy,
            d: -2.,
        },
    ));
    resolved(1, vec![action])
}

#[test]
fn a_new_interest_needs_a_month_of_progress_and_a_setback_interrupts_it() {
    let mut v = learner();
    v.traits.openness = 0.8;
    v.traits.conscientiousness = 0.8;
    v.traits.neuroticism = 0.76;
    let mut a = Ambitions::new(&v, day(0)).unwrap();
    assert_eq!(aim(&a, day(0)), None);
    for (i, d) in [1, 1, 15, 28].into_iter().enumerate() {
        commit(&mut a, i as u64 + 1, d, &study());
        assert_eq!(aim(&a, day(d + 1)), None);
    }
    let mut interrupted = restore(&a);
    commit(&mut interrupted, 5, 29, &refusal());
    commit(&mut a, 5, 29, &study());
    assert_eq!(aim(&a, day(30)), Some(Mastery));
    commit(&mut interrupted, 6, 30, &study());
    assert_eq!(aim(&interrupted, day(31)), None);
    interrupted.follow(&view(day(31)), day(31), None).unwrap();
    for d in [40, 70, 100, 130] {
        commit(&mut interrupted, d as u64, d, &study());
    }
    assert_eq!(aim(&interrupted, day(131)), None);
}

#[test]
fn rolling_windows_retain_the_middle_evidence_when_the_oldest_day_expires() {
    for (schedule, expected) in [
        (vec![0, 84, 91, 98], Some(Security)),
        (vec![0, 1, 90], Some(Security)),
        (vec![0, 1, 91], Some(Mastery)),
        (vec![0, 63, 64, 163], Some(Security)),
        (vec![0, 1, 10_000], Some(Mastery)),
    ] {
        let mut a = Ambitions::new(&learner(), day(0)).unwrap();
        for (i, d) in schedule.iter().enumerate() {
            commit(&mut a, i as u64 + 1, *d, &refusal());
        }
        assert_eq!(aim(&a, day(10_001)), expected, "{schedule:?}");
    }
    for (schedule, expected) in [
        ([0, 27, 101], Some(Security)),
        ([0, 0, 100], Some(Security)),
        ([0, 0, 101], Some(Mastery)),
        ([0, 27, 27], Some(Mastery)),
        ([0, 27, 28], Some(Security)),
    ] {
        let mut a = Ambitions::new(&learner(), day(0)).unwrap();
        for (i, d) in schedule.into_iter().enumerate() {
            commit(&mut a, i as u64 + 1, d, &Event::Distress { id: 1 });
        }
        assert_eq!(aim(&a, day(102)), expected, "{schedule:?}");
    }
}

#[test]
fn bounded_windows_agree_with_a_literal_history_of_distinct_days() {
    for (event, span, limit, count) in [
        (refusal(), 14, 90, 3),
        (Event::Distress { id: 1 }, 28, 100, 2),
    ] {
        for seed in 0..128 {
            let mut rng = Rng::keyed(seed, &[8407]);
            let mut a = Ambitions::new(&learner(), day(0)).unwrap();
            let mut history = BTreeSet::new();
            let mut d = 0;
            for seq in 1..=32 {
                d += *rng.pick(&[0, 1, 7, 13, 14, 27, 28, 63, 64, 90, 91, 100, 101, 128]);
                history.insert(d);
                history.retain(|old| d - *old <= limit);
                let switch = history.len() >= count && d - history.first().unwrap() >= span;
                assert!(a.observe(seq, day(d), &event, day(d)));
                assert_eq!(
                    aim(&a, day(d)) == Some(Security),
                    switch,
                    "seed {seed}: {history:?}"
                );
                if switch {
                    break;
                }
            }
        }
    }
}

#[test]
fn checkpoint_from_the_first_prototype_preserves_known_streak_dates() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    commit(&mut a, 1, 0, &refusal());
    commit(&mut a, 2, 7, &refusal());
    commit(&mut a, 3, 9, &Event::Distress { id: 1 });
    let mut json = serde_json::to_value(&a).unwrap();
    json["failures"] = serde_json::json!({"first_day":0,"count":2});
    json["shortage_day"] = serde_json::json!(9);
    let mut legacy: Ambitions = serde_json::from_value(json).unwrap();
    for state in [&mut a, &mut legacy] {
        commit(state, 4, 14, &refusal());
        assert_eq!(aim(state, day(15)), Some(Security));
    }
    assert_eq!(a, legacy);
}

#[test]
fn repeated_search_setbacks_during_distress_change_the_step_not_the_priority() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    commit(&mut a, 1, 0, &Event::Defaulted { id: 1 });
    let v = view(day(1));
    let step = a.outlook(&v, day(1)).unwrap().focus.unwrap().step;
    for d in [2, 9, 16, 61, 100, 130, 150, 170] {
        commit(&mut a, d as u64, d, &missed_search());
        assert_eq!(aim(&a, day(d + 1)), Some(Security));
    }
    let current = view(day(171));
    let o = a.outlook(&current, day(171)).unwrap();
    assert_ne!(o.focus.unwrap().step, step);
    // The same series without distress is allowed to change a financial goal.
    let mut v = learner();
    v.traits.openness = 0.68;
    v.traits.neuroticism = 1.;
    let mut original = Ambitions::new(&v, day(0)).unwrap();
    assert_eq!(aim(&original, day(0)), Some(Security));
    let mut strained = restore(&original);
    commit(&mut strained, 1, 0, &Event::Distress { id: 1 });
    for d in [2, 9, 16] {
        for state in [&mut original, &mut strained] {
            commit(state, d as u64, d, &missed_search());
        }
    }
    assert_ne!(aim(&original, day(17)), Some(Security));
    assert_eq!(aim(&strained, day(17)), Some(Security));
}

#[test]
fn a_decade_of_crises_and_recovery_needs_earnings_and_another_sustained_interest() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let pressure = Event::Distress { id: 1 };
    let missed = Event::BankMonthly {
        id: 1,
        deposit_interest_minor: 0,
        payments: vec![],
        missed: vec![2],
    };
    let income = Event::Payday {
        id: 1,
        amount_minor: 925674831,
    };
    for year in 0..10 {
        let t = year * 365;
        let seq = (t + 1) as u64;
        commit(&mut a, seq, t, &pressure);
        assert_eq!(aim(&a, day(t + 1)), Some(Mastery));
        commit(&mut a, seq + 1, t + 60, &missed);
        assert_eq!(aim(&a, day(t + 61)), Some(Security));
        for d in [61, 75, 93] {
            commit(&mut a, seq + d as u64, t + d, &missed_search());
        }
        let mut no_income = restore(&a);
        for d in [110, 140, 170] {
            commit(&mut a, seq + d as u64, t + d, &income);
            commit(&mut no_income, seq + d as u64, t + 110, &income);
        }
        assert!(!serde_json::to_string(&a).unwrap().contains("925674831"));
        let mut relapse = restore(&a);
        let mut quiet = restore(&a);
        commit(&mut relapse, seq + 171, t + 171, &pressure);
        for d in [172, 186, 200] {
            for state in [&mut a, &mut no_income, &mut relapse] {
                commit(state, seq + d as u64, t + d, &study());
            }
        }
        assert_eq!(aim(&a, day(t + 201)), Some(Mastery));
        for state in [&mut no_income, &mut relapse, &mut quiet] {
            assert_eq!(aim(state, day(t + 201)), Some(Security));
        }
    }
}

#[test]
fn existing_financial_plan_keeps_its_owners_own_words_after_an_emergency() {
    let mut v = learner();
    let goal = "Собрать резерв для переезда";
    v.plans.push(aiworld_core::agenda::Plan {
        id: 42,
        goal: goal.into(),
        next: "Проверить семейный бюджет".into(),
        to: None,
        due: day(300),
        date: day(300).date_string(),
        steps: 0,
    });
    let mut state = Ambitions::new(&v, day(0)).unwrap();
    state.follow(&v, day(0), Some((42, Security))).unwrap();
    let before = state.outlook(&v, day(0)).unwrap();
    commit(&mut state, 1, 1, &Event::Defaulted { id: 1 });
    commit(&mut state, 2, 31, &Event::Distress { id: 1 });
    let mut later = v.clone();
    later.date = day(32).date_string();
    assert_eq!(state.outlook(&later, day(32)).unwrap(), before);
    assert!(!serde_json::to_string(&state).unwrap().contains(goal));
    later.id = 2;
    assert!(state.outlook(&later, day(32)).is_err());
    later.id = 1;
    later.plans[0].to = Some(2);
    assert!(state.outlook(&later, day(32)).unwrap().focus.is_none());
    state.follow(&later, day(32), None).unwrap();
    commit(&mut state, 3, 62, &Event::Distress { id: 1 });
    assert_eq!(aim(&state, day(63)), None);
}

#[test]
fn mismatched_effects_and_unconfirmed_income_cannot_drive_a_revision() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    commit(&mut a, 1, 1, &Event::Defaulted { id: 1 });
    let pristine = restore(&a);
    let applied = |action, delta| {
        let mut x = ResolvedAction::new(action);
        x.ok = true;
        x.minutes = 60;
        x.effects = vec![(1, delta)];
        resolved(1, vec![x])
    };
    let language = Primitive::StudyLanguage {
        language: " EN ".into(),
        minutes: 60,
    };
    for event in [
        applied(
            language.clone(),
            Delta::Language {
                lang: "fr".into(),
                d: 1.,
            },
        ),
        applied(
            spend(Activity::JobSearch),
            Delta::SetJob {
                profession: Some("teacher".into()),
                wage_minor: 0,
            },
        ),
        applied(
            spend(Activity::Relax),
            Delta::Stat {
                stat: Stat::Fitness,
                d: 2.,
            },
        ),
        applied(
            spend(Activity::Socialize),
            Delta::Relation { with: 1, d: 0.1 },
        ),
        applied(
            Primitive::CreateWork {
                work: "poem".into(),
                title: "A".into(),
            },
            Delta::StartWork {
                work: aiworld_core::model::Work {
                    id: 1,
                    title: "B".into(),
                    kind: "book".into(),
                    months_left: 6,
                    published: None,
                    income_minor: 0,
                    quality: 0.,
                },
            },
        ),
        Event::Payday {
            id: 2,
            amount_minor: 1_000_000,
        },
        Event::Payday {
            id: 1,
            amount_minor: 0,
        },
        Event::StudyMonthly {
            id: 1,
            tuition_minor: -1,
        },
        Event::WorkMonthly {
            id: 1,
            work: 1,
            income_minor: 0,
            finished_quality: Some(f32::INFINITY),
        },
    ] {
        assert!(!a.observe(2, day(5), &event, day(6)));
        assert_eq!(a, pristine);
    }
    let valid = applied(
        language,
        Delta::Language {
            lang: "en".into(),
            d: 0.01,
        },
    );
    commit(&mut a, 2, 5, &valid);
}

#[test]
fn confirmed_income_counts_days_not_transfers_and_ignores_follower_counts() {
    let mut base = Ambitions::new(&learner(), day(0)).unwrap();
    commit(&mut base, 1, 0, &Event::Defaulted { id: 1 });
    let income = |d| Event::CreatorIncome {
        id: 1,
        followers: d,
        amount_minor: 300,
    };
    let other = Event::WorkMonthly {
        id: 1,
        work: 12,
        income_minor: 20,
        finished_quality: None,
    };
    let mut on_time = restore(&base);
    let mut brief = restore(&base);
    for (state, days) in [(&mut on_time, [45, 73, 101]), (&mut brief, [98, 99, 101])] {
        commit(state, 2, days[0], &income(10));
        commit(state, 3, days[1], &other);
        commit(state, 4, days[2], &income(200));
        for d in [102, 116, 130] {
            commit(state, d as u64, d, &study());
        }
    }
    assert_eq!(aim(&on_time, day(131)), Some(Mastery));
    assert_eq!(aim(&brief, day(131)), Some(Security));
    let mut first = restore(&base);
    let mut second = restore(&base);
    commit(&mut first, 2, 50, &income(42));
    commit(&mut second, 2, 50, &income(42_000));
    assert_eq!(first, second);
}

#[test]
fn distress_cannot_outvote_a_player_required_action_sleep_or_consent() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    commit(&mut a, 1, 0, &Event::Defaulted { id: 1 });
    let v = view(day(1));
    let o = a.outlook(&v, day(1)).unwrap();
    let search = spend(Activity::JobSearch);
    assert!(o.weight(Slot::Optional, &search, 1.) > 1.);
    for slot in [Slot::Player, Slot::Required] {
        for p in [&search, &spend(Activity::Study), &spend(Activity::Relax)] {
            assert_eq!(o.weight(slot, p, 0.37), 0.37);
        }
    }
    for p in [
        Primitive::Leisure {
            choice: Choice {
                activity: "invite".into(),
                who: 2,
                ..Default::default()
            },
        },
        Primitive::Society {
            action: aiworld_core::society::Action::Accept { deal: 1 },
        },
        Primitive::Society {
            action: aiworld_core::society::Action::Pay { deal: 1 },
        },
        Primitive::ProjectReply {
            project: 1,
            accept: false,
        },
        Primitive::Initiative {
            action: Action::Reply {
                id: 1,
                accept: true,
            },
        },
        Primitive::Propose { who: 2 },
        Primitive::Repay { amount_uah: 750. },
        spend(Activity::Sleep),
    ] {
        assert_eq!(o.weight(Slot::Optional, &p, 2.5), 2.5);
        assert_eq!(o.weight(Slot::Optional, &p, 0.), 0.);
    }
}

#[test]
fn late_month_start_after_a_timed_bundle_is_observed_once_without_rewinding() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let pressure = Event::Distress { id: 1 };
    commit(&mut a, 1, 0, &pressure);
    let tick = SimTime::from_ymd(2019, 2, 1);
    let t = tick.plus_minutes(10);
    let end = t.plus_minutes(60);
    assert!(a.observe(2, t, &missed_search(), end));
    let original = restore(&a);
    assert!(!a.observe(3, tick, &pressure, end.plus_minutes(-1)));
    assert!(!a.observe(3, tick, &Event::Distress { id: 2 }, end));
    assert!(!a.observe(3, tick.plus_minutes(1), &pressure, end));
    assert!(!a.observe(3, tick, &refusal(), end));
    assert!(!a.observe(3, day(0), &pressure, end));
    assert_eq!(a, original);
    assert!(a.observe(3, tick, &pressure, end));
    assert_eq!(aim(&a, end), Some(Security));
    let saved = restore(&a);
    assert!(!a.observe(3, tick, &pressure, end));
    assert!(!a.observe(4, tick.plus_minutes(5), &refusal(), end));
    assert!(a.outlook(&view(end), end.plus_minutes(-1)).is_err());
    assert_eq!(a, saved);
    a.follow(&view(end), end, None).unwrap();
    assert!(!a.observe(5, tick, &pressure, end));
}

#[test]
fn a_late_bank_tick_has_its_own_slot_and_cannot_replace_a_player_decision() {
    let mut a = Ambitions::new(&learner(), day(0)).unwrap();
    let tick = day(4).plus_minutes(8 * 60);
    let end = tick.plus_minutes(70);
    let default = Event::Defaulted { id: 1 };
    assert!(a.observe(1, tick.plus_minutes(10), &missed_search(), end));
    assert!(!a.observe(2, tick.plus_minutes(-1), &default, end));
    assert!(a.observe(2, tick, &default, end));
    assert_eq!(aim(&a, end), Some(Security));
    let v = view(end);
    let o = a.outlook(&v, end).unwrap();
    assert_eq!(o.weight(Slot::Player, &spend(Activity::Study), 1.), 1.);
}
