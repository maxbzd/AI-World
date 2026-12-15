//! Synthetic diagnostics. The runner never injects these events or calls act_now.
use super::*;
use crate::{
    evidence::{hired, necessary},
    links::{Inbox, Practice, Receipt, Step, agrees, reason},
    search::{CAP, Op, search},
};
use aiworld_core::{
    initiatives as ideas,
    mind::sample_view,
    model::{Activity, Delta, Primitive, ResolvedAction, Stat},
    society::{Action, Goal, Metric, Progress},
    world::World,
};
fn step(seq: usize, op: Op) -> Step {
    Step {
        seq,
        position: 0,
        at: seq as i64,
        op,
        cash_before: 0,
        delta: 0,
        minutes: 120,
    }
}
fn receipt(version: usize) -> Receipt {
    Receipt {
        seq: version + 1,
        at: version as i64 + 1,
        to: 2,
        goal_at_delivery: Some(2),
        record: Practice {
            author: 1,
            goal_event: 1,
            metric: Metric::Cash,
            threshold: 100,
            before: 0,
            after: 100,
            steps: [step(version - 1, Op::Search), step(version, Op::Extra)],
        },
    }
}
fn goal(metric: Metric) -> Goal {
    Goal {
        goal: "цель".into(),
        metric,
        start: 30,
        target: 55,
        since: SimTime(2),
        due: SimTime(52 * WEEK),
    }
}
#[test]
fn no_hire_without_accepted_job_delta() {
    let mut a = ResolvedAction::new(Primitive::SpendTime {
        activity: Activity::JobSearch,
        minutes: 120,
    });
    a.ok = true;
    assert!(!hired(&a, 1, false));
    a.effects.push((
        1,
        Delta::SetJob {
            profession: Some("teacher".into()),
            wage_minor: 100,
        },
    ));
    assert!(hired(&a, 1, false));
    assert!(!hired(&a, 1, true));
    assert!(!hired(&a, 2, false));
    a.ok = false;
    assert!(!hired(&a, 1, false));
}

#[test]
fn one_cent_short_is_a_constraint_but_exact_coverage_is_not() {
    let mut earned = step(4, Op::Extra);
    earned.delta = 200;
    let mut bought = step(5, Op::Pass);
    bought.delta = -50000;
    bought.cash_before = 50199;
    assert!(necessary(earned, bought));
    bought.cash_before += 1;
    assert!(!necessary(earned, bought));
    bought.cash_before = 49999;
    assert!(!necessary(earned, bought));
    bought.cash_before = 50000;
    bought.at = earned.at;
    assert!(!necessary(earned, bought));
}

#[test]
fn consent_and_unique_first_three_no_backfill() {
    assert!(!agrees(38, 9, 1, 2, 0.));
    assert!(agrees(38, 9, 1, 2, 1.));
    let mut i = Inbox::default();
    assert!(i.deliver(receipt(4)));
    let mut alias = receipt(4);
    alias.seq += 1;
    assert!(!i.deliver(alias));
    assert!(i.deliver(receipt(6)));
    assert!(i.deliver(receipt(8)));
    assert!(!i.deliver(receipt(10)));
    assert_eq!(
        i.personal(2)
            .map(|r| r.record.version())
            .collect::<Vec<_>>(),
        [4, 6, 8]
    );
    assert_eq!(i.personal(3).count(), 0);
    let mut future = receipt(15);
    future.to = 3;
    future.at = 5;
    assert!(!i.deliver(future));
}

#[test]
fn prior_unmet_different_goal_including_exact_deadline() {
    let r = receipt(5);
    let mut g = goal(Metric::Fitness);
    assert_eq!(reason(&r, Some((2, &g, false)), true, false), None);
    assert_eq!(reason(&r, Some((2, &g, false)), true, true), Some("known"));
    assert_eq!(
        reason(&r, Some((2, &g, true)), true, false),
        Some("already_hit")
    );
    assert_eq!(
        reason(&r, Some((3, &g, false)), true, false),
        Some("new_goal")
    );
    g.due.0 -= 1;
    assert_eq!(
        reason(&r, Some((2, &g, false)), true, false),
        Some("too_early")
    );
    g.metric = Metric::Cash;
    g.goal = "с тем же ресурсом, но названием получше".into();
    assert_eq!(
        reason(&r, Some((2, &g, false)), true, false),
        Some("same_goal")
    );
}

#[test]
fn independent_composition_counts_every_slot_and_respects_direction() {
    let mut v = sample_view();
    v.owns.clear();
    v.job = None;
    v.cash_uah = 0.;
    v.society.strategy = Some(Progress {
        plan: goal(Metric::Fitness),
        current: 33,
        expected: 35,
        deadline: String::new(),
        overdue: false,
    });
    let own = search(&v, usize::MAX);
    assert!(own.slots <= CAP && own.paths.iter().all(|p| p.steps.len() <= 4));
    assert_eq!(own.first_slot(&[Op::Search, Op::Extra]), Some(4));
    assert_eq!(own.first_slot(&[Op::Extra, Op::Search]), None);
    assert_eq!(own.first_slot(&[Op::Extra, Op::Pass]), Some(5));
    assert_eq!(search(&v, 3).first_slot(&[Op::Search, Op::Extra]), None);
    assert_eq!(own.first_slot(&[Op::Train]), Some(1));
    v.energy = 0.;
    assert_eq!(search(&v, CAP).choice, None);
}

pub(super) fn initial() -> Sim {
    Sim::create(Path::new(":memory:"), pack().unwrap(), 38, 16, stock()).unwrap()
}
fn resolution(id: u32, primitive: Primitive, effects: Vec<(u32, Delta)>) -> Event {
    let mut a = ResolvedAction::new(primitive);
    a.ok = true;
    a.minutes = 60;
    a.effects = effects;
    Event::ActionResolved {
        id,
        intent: "fixture".into(),
        actions: vec![a],
    }
}
fn synthetic(contact: bool, withdraw: bool) -> Log {
    let mut log = initial().store.load_events().unwrap();
    for (_, e) in &mut log {
        if let Event::Born {
            id,
            traits,
            profession,
            wage_minor,
            cash_minor,
            body,
            ..
        } = e
            && *id <= 2
        {
            traits.agreeableness = if contact { 1. } else { 0. };
            *profession = None;
            *wage_minor = 0;
            *cash_minor = 0;
            body.fitness = 30.;
            body.energy = 90.;
        }
    }
    for (id, metric, target) in [(1, Metric::Cash, 500), (2, Metric::Fitness, 45)] {
        let action = Action::Strategy {
            goal: "Проверка".to_owned(),
            metric,
            target,
            days: 365,
        };
        log.push((
            SimTime(id as i64),
            resolution(id, Primitive::Society { action }, vec![]),
        ));
    }
    let work = |activity| Primitive::SpendTime {
        activity,
        minutes: 60,
    };
    log.push((
        SimTime(3),
        resolution(
            1,
            work(Activity::JobSearch),
            vec![
                (
                    1,
                    Delta::SetJob {
                        profession: Some("teacher".into()),
                        wage_minor: 800000,
                    },
                ),
                (1, Delta::Relation { with: 2, d: 1. }),
            ],
        ),
    ));
    let mut pay = resolution(
        1,
        work(Activity::WorkExtra),
        vec![(1, Delta::Cash { amount: 50000 })],
    );
    if let Event::ActionResolved { actions, .. } = &mut pay {
        actions.insert(0, ResolvedAction::new(Primitive::Noop));
    }
    log.push((SimTime(4), pay));
    let msg = || {
        resolution(
            1,
            Primitive::Message {
                to: 2,
                text: "Привет".into(),
            },
            vec![(
                1,
                Delta::Message {
                    to: 2,
                    text: "Привет".into(),
                },
            )],
        )
    };
    log.push((SimTime(5), msg()));
    log.push((SimTime(6), msg()));
    if withdraw {
        log.push((
            SimTime(7),
            Event::Died {
                id: 1,
                cause: "fixture".into(),
            },
        ));
    }
    log
}
fn analyze(log: &Log) -> Value {
    let mut w = World::default();
    for (t, e) in log {
        w.apply(*t, e);
    }
    json!(evidence::fold(log, w.digest(), true).unwrap())
}
#[test]
fn grouped_final_step_delivery_repetition_and_independence_of_author() {
    let x = analyze(&synthetic(true, true));
    assert_eq!(x["receipts"], 1);
    assert_eq!(x["duplicates_or_full"], 1);
    assert_eq!(x["eligible"], 1);
    assert_eq!(x["pair"]["record"]["steps"][1]["position"], 1);
    assert_eq!(x["equivalent_at"], 4);
}
#[test]
fn refusal_keeps_ordinary_contact() {
    let x = analyze(&synthetic(false, false));
    assert_eq!(x["messages"], 2);
    assert_eq!(x["no_consent"], 2);
    assert_eq!(x["eligible"], 0);
}
#[test]
fn learner_success_without_reading_stays_a_success_even_after_loss() {
    let mut log = synthetic(true, false);
    for (at, gain) in [(8, 20.), (9, -20.)] {
        log.push((
            SimTime(at),
            Event::Effects {
                id: 2,
                cause: "fixture".into(),
                effects: vec![(
                    2,
                    Delta::Stat {
                        stat: Stat::Fitness,
                        d: gain,
                    },
                )],
            },
        ));
    }
    let x = analyze(&log);
    assert_eq!(x["rejected"]["already_hit"], 1);
    assert_eq!(x["hit_by36"], json!([1, 1, 0, 0]));
}
#[test]
fn accidental_crossing_from_later_primitive_is_not_credited() {
    let mut log = synthetic(true, false);
    let (_, Event::ActionResolved { actions, .. }) =
        log.iter_mut().find(|(t, _)| t.0 == 4).unwrap()
    else {
        unreachable!()
    };
    actions[1].effects = vec![(1, Delta::Cash { amount: 49999 })];
    let mut other = ResolvedAction::new(Primitive::Noop);
    other.ok = true;
    other.effects = vec![(1, Delta::Cash { amount: 1 })];
    actions.push(other);
    let x = analyze(&log);
    assert_eq!(x["hit_by36"][0], 1);
    assert_eq!(x["author_chains"], json!([]));
}

#[test]
fn real_paid_adoption_is_balanced_not_charged_twice_and_requires_live_payees() {
    let mut w = initial().world;
    let now = SimTime(0);
    let mut ids = w
        .alive_ids()
        .into_iter()
        .filter(|i| w.residents[i].age(now) >= 18);
    let owner = ids.next().unwrap();
    let other = ids.next().unwrap();
    let user = ids.next().unwrap();
    let card = ideas::Card {
        id: 1,
        owner,
        partner: Some(other),
        invite: None,
        title: "Пример".into(),
        need: String::new(),
        method: String::new(),
        field: "networking".into(),
        track: ideas::Track::Venture,
        parent: None,
        stage: ideas::Stage::Published,
        created: now,
        updated: now,
        attempts: 1,
        fee_uah: 59,
        users: 0,
        owner_work: true,
        partner_work: true,
    };
    w.initiatives
        .apply(owner, now, &ideas::Record::Save { card, step: None });
    let learner = w.residents.get_mut(&user).unwrap();
    learner.cash_minor = 20000;
    learner.body.energy = 100.;
    let request = ideas::Action::Adopt { id: 1 };
    let mut absent = w.clone();
    absent.residents.get_mut(&other).unwrap().alive = false;
    assert!(ideas::resolve(&absent, user, now, 10000, &request).is_err());
    assert!(ideas::resolve(&w, user, now, 5899, &request).is_err());
    let first = ideas::resolve(&w, user, now, 20000, &request).unwrap();
    assert_eq!(
        (
            first.minutes,
            first.cash_delta_for(user),
            first.cash_delta_for(owner),
            first.cash_delta_for(other)
        ),
        (60, -5900, 2950, 2950)
    );
    w.apply(
        now,
        &Event::ActionResolved {
            id: user,
            intent: "fixture".into(),
            actions: vec![first],
        },
    );
    assert!(ideas::resolve(&w, user, now.plus_days(2), 14100, &request).is_err());
    assert_eq!(w.residents[&user].cash_minor, 14100);
    assert_eq!(w.initiatives.items[&1].card.users, 1);
}

#[test]
fn same_intent_purchase_does_not_grant_a_premature_training_bonus() {
    use crate::search::GYM;
    use aiworld_core::model::Tier;
    let mut s = initial();
    let id = s
        .world
        .alive_ids()
        .into_iter()
        .find(|i| s.world.residents[i].age(SimTime(0)) >= 18)
        .unwrap();
    let r = s.world.residents.get_mut(&id).unwrap();
    r.cash_minor = 100_000_000;
    r.body.energy = 100.;
    r.body.fitness = 30.;
    r.items.clear();
    let buy = Primitive::Buy {
        category: GYM.into(),
        tier: Tier::Budget,
        seller: None,
    };
    let train = Primitive::SpendTime {
        activity: Activity::Exercise,
        minutes: 60,
    };
    let both = s
        .act_now(id, "fixture", vec![buy, train.clone()], SimTime(0))
        .unwrap();
    assert!(both.iter().all(|a| a.ok));
    let gain = |a: &ResolvedAction| {
        a.effects
            .iter()
            .find_map(|(_, d)| match d {
                Delta::Stat {
                    stat: Stat::Fitness,
                    d,
                } => Some(*d),
                _ => None,
            })
            .unwrap()
    };
    assert!(gain(&both[0]) > 0.);
    assert_eq!(gain(&both[1]), 0.4);
    let later = s.act_now(id, "fixture", vec![train], SimTime(60)).unwrap();
    assert_eq!(gain(&later[0]), 1.2);
}

#[test]
fn future_event_at_a_cut_is_an_error_not_a_filtered_observation() {
    let mut s = initial();
    s.act_now(1, "fixture", vec![Primitive::Noop], SimTime(1))
        .unwrap();
    let err = snapshot(&s, 0).unwrap_err();
    assert!(err.to_string().contains("unfinished cut"));
}

#[test]
fn identical_action_with_different_intent_fails_log_check() {
    let x = synthetic(true, false);
    let mut y = x.clone();
    let Event::ActionResolved { intent, .. } = &mut y.last_mut().unwrap().1 else {
        unreachable!()
    };
    intent.push('!');
    assert!(equal(&x, &y).is_err());
}
