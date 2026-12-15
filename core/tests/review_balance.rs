use aiworld_core::{
    discovery::{Action, Domain, Method, Status},
    events::Event,
    initiatives::{Card, Record, Stage, Track},
    life::{Choice, Skill},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Primitive, ResolvedAction},
    pack::Pack,
    sim::Sim,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use std::{collections::BTreeSet, path::Path};

fn start(seed: u64, people: u32) -> Sim {
    Sim::create(
        Path::new(":memory:"),
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap(),
        seed,
        people,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap()
}

fn act(sim: &mut Sim, who: u32, action: Action) -> ResolvedAction {
    sim.act_now(
        who,
        "Проверка",
        vec![Primitive::Discovery { action }],
        sim.world.now,
    )
    .unwrap()
    .remove(0)
}

// Same published card, before any of the weekly decisions. All tests below
// still go through the real judge, and offline decisions through Sim::reflect.
fn fixture() -> Sim {
    registered_after(0)
}

fn registered_after(minutes: i64) -> Sim {
    let mut sim = start(33, 40);
    sim.run_until(sim.world.now.plus_minutes(minutes)).unwrap();
    let w = &mut sim.world;
    for r in w.residents.values_mut() {
        r.born = SimTime::from_ymd(1990, 1, 1);
        r.skill = 100.;
        r.cash_minor = 1_000_000;
        r.body.energy = 100.;
    }
    let card = Card {
        id: 20,
        owner: 1,
        partner: Some(2),
        invite: None,
        title: "Маршрут".into(),
        need: "Тише по дороге".into(),
        method: "Сравнение".into(),
        field: "transport".into(),
        track: Track::Research,
        parent: None,
        stage: Stage::Published,
        created: w.now,
        updated: w.now,
        attempts: 3,
        fee_uah: 0,
        users: 0,
        owner_work: true,
        partner_work: true,
    };
    w.initiatives
        .apply(1, w.now, &Record::Save { card, step: None });
    assert!(
        act(
            &mut sim,
            1,
            Action::Register {
                id: 20,
                domain: Domain::Transit,
                sources: vec![],
                opposes: None
            }
        )
        .ok
    );
    sim
}

fn reviews(sim: &Sim) -> Vec<(SimTime, u32, Method)> {
    let mut out = vec![];
    for (at, event) in sim.store.load_events().unwrap() {
        if let Event::ActionResolved { id, actions, .. } = event {
            for a in actions {
                if let Primitive::Discovery {
                    action: Action::Review { id: 20, method },
                } = a.primitive
                {
                    assert!(a.ok, "{}", a.note);
                    assert_ne!(id, 1);
                    assert_ne!(id, 2);
                    out.push((at, id, method));
                }
            }
        }
    }
    out
}

#[test]
fn accepted_checks_still_cost_time_money_energy_and_can_reverse_a_verdict() {
    let mut sim = fixture();
    let at = sim.world.now;
    let replicate = Action::Review {
        id: 20,
        method: Method::Replicate,
    };
    let critique = Action::Review {
        id: 20,
        method: Method::Critique,
    };
    for who in [20, 21] {
        let a = act(&mut sim, who, replicate.clone());
        assert!(a.ok);
        assert_eq!((a.minutes, a.cash_delta_for(who)), (120, -12_000));
        assert_eq!(sim.world.residents[&who].body.energy, 88.);
    }
    let past = sim.world.discovery.view(9, at);
    assert_eq!(past.findings[&20].status, Status::Confirmed);
    sim.world.now = at.plus_days(1);
    for who in [1, 2, 20, 21] {
        let a = act(&mut sim, who, critique.clone());
        assert!(!a.ok);
        assert!(a.effects.is_empty());
    }
    for who in 9..=12 {
        let a = act(&mut sim, who, critique.clone());
        assert!(a.ok);
        assert_eq!((a.minutes, a.cash_delta_for(who)), (60, -4000));
        assert_eq!(sim.world.residents[&who].body.energy, 94.);
    }
    let now = sim.world.discovery.view(1, sim.world.now);
    assert_eq!(now.findings[&20].status, Status::Refuted);
    assert!(now.findings[&20].my_review.is_none());
    assert_eq!(sim.world.discovery.view(9, at), past);
}

#[test]
fn offline_residents_can_revisit_a_confirmed_paper_without_everyone_piling_on() {
    let mut sim = fixture();
    for who in [20, 21] {
        assert!(
            act(
                &mut sim,
                who,
                Action::Review {
                    id: 20,
                    method: Method::Replicate
                }
            )
            .ok
        );
    }
    let start = sim.world.now;
    assert_eq!(
        sim.world.discovery.view(0, start).findings[&20].status,
        Status::Confirmed
    );
    sim.run_until(start.plus_days(70)).unwrap();
    let all = reviews(&sim);
    // Same paid 2:0 opening in each arm. Report only autonomous checks;
    // read the actual debits, not the nominal prices of proposed methods.
    let mut minutes = 0;
    let mut minor = 0;
    let mut checks = 0;
    let mut dissent = None;
    let mut reversal = None;
    for (at, event) in sim.store.load_events().unwrap() {
        if let Event::ActionResolved {
            id: who, actions, ..
        } = event
        {
            for a in actions {
                if !a.ok
                    || !matches!(
                        a.primitive,
                        Primitive::Discovery {
                            action: Action::Review { id: 20, .. },
                        }
                    )
                {
                    continue;
                }
                checks += 1;
                if checks <= 2 {
                    continue;
                }
                minutes += a.minutes;
                minor -= a.cash_delta_for(who);
                let f = &sim.world.discovery.view(0, at).findings[&20];
                if f.contrary > 0 {
                    dissent.get_or_insert(at.0 - start.0);
                }
                if f.status == Status::Refuted {
                    reversal.get_or_insert(at.0 - start.0);
                }
            }
        }
    }
    let f = &sim.world.discovery.view(0, sim.world.now).findings[&20];
    println!(
        "autonomous={} minutes={minutes} minor={minor} dissent={dissent:?} reversal={reversal:?} \
         observations={}:{}:{}",
        checks - 2,
        f.supporting,
        f.contrary,
        f.inconclusive
    );
    assert_eq!(checks, all.len());
    assert!(dissent.is_some() && reversal.is_some());
    assert!(all.len() > 2 && all.len() < 30, "{}", all.len());
    let unique: BTreeSet<_> = all.iter().map(|r| r.1).collect();
    assert_eq!(unique.len(), all.len());
    // No forced reviews after the first two: actual MockMind volunteers
    // overturn the consensus through the same judge as manual actions.
    assert_eq!(
        sim.world.discovery.view(0, sim.world.now).findings[&20].status,
        Status::Refuted
    );
    assert_eq!(
        sim.world.discovery.view(0, start).findings[&20].status,
        Status::Confirmed
    );
}

// Only resident 3 has the skills for a voluntary check. Their weekly turn
// is at minute 2182 and the ordinary participation draw misses.
fn one_volunteer(sim: &mut Sim) {
    for r in sim.world.residents.values_mut() {
        if r.id != 3 {
            r.skill = 0.;
        }
    }
    sim.run_until(sim.world.start.plus_days(2)).unwrap();
}

#[test]
fn first_review_after_one_day_but_not_one_minute_earlier() {
    let mut old_enough = registered_after(2182 - MIN_PER_DAY);
    let mut too_new = registered_after(2182 - MIN_PER_DAY + 1);
    one_volunteer(&mut old_enough);
    one_volunteer(&mut too_new);
    let seen = reviews(&old_enough);
    assert_eq!(seen.len(), 1);
    let (at, reviewer, _) = seen[0];
    assert_eq!(reviewer, 3);
    let f = &old_enough
        .world
        .discovery
        .view(0, old_enough.world.now)
        .findings[&20];
    assert_eq!(at, f.registered.plus_days(1));
    assert!(reviews(&too_new).is_empty());
}

#[test]
fn inconclusive_result_already_counts_as_a_first_observation() {
    let mut sim = fixture();
    assert!(
        act(
            &mut sim,
            5,
            Action::Review {
                id: 20,
                method: Method::Critique
            }
        )
        .ok
    );
    let f = &sim.world.discovery.view(0, sim.world.now).findings[&20];
    assert_eq!((f.supporting, f.contrary, f.inconclusive), (0, 0, 1));
    assert!(f.my_review.is_none());
    one_volunteer(&mut sim);
    let seen = reviews(&sim);
    assert_eq!(seen.len(), 1);
    assert_eq!(seen[0].1, 5);
}

#[test]
fn waiting_cannot_override_player_choice_budget_reserve_or_withdrawal() {
    let mut control = fixture();
    one_volunteer(&mut control);
    assert_eq!(reviews(&control).len(), 1);

    let mut player = fixture();
    player
        .set_turn(
            3,
            Some(Choice {
                activity: "practice".into(),
                subject: "sales".into(),
                ..Default::default()
            }),
        )
        .unwrap();
    one_volunteer(&mut player);
    assert!(reviews(&player).is_empty());
    assert_eq!(
        player.world.paths[&3]
            .last_player
            .as_ref()
            .unwrap()
            .activity,
        "practice"
    );

    let mut saved = fixture();
    saved.world.residents.get_mut(&3).unwrap().cash_minor = 29_999;
    assert!(
        saved
            .world
            .discovery
            .validate(
                &saved.world,
                3,
                120,
                &Action::Review {
                    id: 20,
                    method: Method::Replicate,
                }
            )
            .is_ok()
    );
    one_volunteer(&mut saved);
    assert!(reviews(&saved).is_empty());

    let mut withdrawn = fixture();
    assert!(act(&mut withdrawn, 2, Action::Withdraw { id: 20 }).ok);
    one_volunteer(&mut withdrawn);
    assert!(reviews(&withdrawn).is_empty());
}

#[test]
fn checking_a_source_does_not_leave_a_second_vote_on_its_unchecked_derivative() {
    let mut sim = fixture();
    let mut child = sim.world.initiatives.items[&20].card.clone();
    child.id = 21;
    child.owner = 4;
    child.partner = None;
    child.partner_work = false;
    child.parent = Some(20);
    sim.world.initiatives.apply(
        4,
        sim.world.now,
        &Record::Save {
            card: child,
            step: None,
        },
    );
    assert!(
        act(
            &mut sim,
            4,
            Action::Register {
                id: 21,
                domain: Domain::Transit,
                sources: vec![],
                opposes: None,
            }
        )
        .ok
    );
    assert!(
        act(
            &mut sim,
            3,
            Action::Review {
                id: 20,
                method: Method::Critique,
            }
        )
        .ok
    );
    one_volunteer(&mut sim);
    // The resident's daily cooldown has expired; common roots still matter.
    let view = sim.world.discovery.view(3, sim.world.now);
    let child = &view.findings[&21];
    assert_eq!(child.paper.sources, vec![20]);
    assert!(child.my_review.is_none());
    assert_eq!(child.supporting + child.contrary + child.inconclusive, 0);
    let check = Action::Review {
        id: 21,
        method: Method::Replicate,
    };
    assert!(
        sim.world
            .discovery
            .validate(&sim.world, 3, 120, &check)
            .is_err()
    );
}

#[test]
fn a_valid_alternative_remains_when_the_other_method_is_unavailable() {
    let mut sim = fixture();
    let until = sim.world.now.plus_days(21);
    for id in 1..=40 {
        // No current testing level is reconstructible. Only critique is legal.
        sim.world.paths.entry(id).or_default().skills.insert(
            "testing".into(),
            Skill {
                at: until.plus_days(1),
                ..Default::default()
            },
        );
    }
    // A resident may also learn testing during the run. Replay each exact
    // decision instead of assuming the initial skill snapshot never changes.
    let before = sim.store.load_events().unwrap().len();
    let mut w = sim.world.clone();
    sim.run_until(until).unwrap();
    let mut fallback = false;
    for (at, event) in sim.store.load_events().unwrap().into_iter().skip(before) {
        w.now = at;
        if let Event::ActionResolved { id, actions, .. } = &event {
            for a in actions {
                if let Primitive::Discovery {
                    action: action @ Action::Review { id: 20, method },
                } = &a.primitive
                {
                    assert!(a.ok);
                    assert!(w.discovery.validate(&w, *id, 120, action).is_ok());
                    if w.paths[id].skills["testing"].at > at {
                        assert_eq!(*method, Method::Critique);
                        // Even IDs were previously assigned only replication by parity.
                        fallback |= *id % 2 == 0;
                    }
                }
            }
        }
        w.apply(at, &event);
    }
    assert!(fallback);
}

#[test]
fn no_available_skill_leaves_the_question_open() {
    let mut sim = fixture();
    for r in sim.world.residents.values_mut() {
        r.skill = 0.;
    }
    sim.run_until(sim.world.now.plus_days(7)).unwrap();
    assert!(reviews(&sim).is_empty());
    assert_eq!(
        sim.world.discovery.view(0, sim.world.now).findings[&20].status,
        Status::Unverified
    );
}

#[test]
fn first_choice_does_not_depend_on_the_hidden_verdict() {
    let mut a = fixture();
    let mut b = fixture();
    let at = a.world.now;
    let register = Action::Register {
        id: 20,
        domain: Domain::Transit,
        sources: vec![],
        opposes: None,
    };
    // Vary only the registration draw, restore the simulation seed before
    // either resident acts. Public views must stay indistinguishable.
    for seed in 1..=64 {
        b.world.discovery = Default::default();
        b.world.seed = seed;
        let event = b
            .world
            .discovery
            .validate(&b.world, 1, 120, &register)
            .unwrap();
        b.world.discovery.record(event).unwrap();
        if b.world.discovery != a.world.discovery {
            break;
        }
    }
    b.world.seed = a.world.seed;
    assert_ne!(a.world.discovery, b.world.discovery);
    assert_eq!(a.world.discovery.view(0, at), b.world.discovery.view(0, at));
    a.run_until(at.plus_days(7)).unwrap();
    b.run_until(at.plus_days(7)).unwrap();
    let (a, b) = (reviews(&a), reviews(&b));
    assert!(!a.is_empty());
    assert_eq!(a.first(), b.first());
}

#[test]
fn paired_seed_31_spends_less_than_half_the_original_repeat_budget() {
    let mut sim = start(31, 120);
    sim.run_until(SimTime::from_ymd(2020, 1, 1)).unwrap();
    let mut seen = BTreeSet::new();
    let (mut minutes, mut minor) = (0, 0);
    let mut replay = World::default();
    for (at, event) in sim.store.load_events().unwrap() {
        if let Event::ActionResolved {
            id: who, actions, ..
        } = &event
        {
            for a in actions {
                if let Primitive::Discovery {
                    action: Action::Review { id, .. },
                } = a.primitive
                    && a.ok
                    && !seen.insert(id)
                {
                    minutes += a.minutes;
                    minor -= a.cash_delta_for(*who);
                }
            }
        }
        replay.apply(at, &event);
    }
    assert_eq!(replay.discovery, sim.world.discovery);
    assert!(!seen.is_empty());
    assert!(minutes > 0 && minutes <= 16_320 / 2, "{minutes} minutes");
    assert!(minor > 0 && minor <= 1_452_000 / 2, "{minor} minor");
}
