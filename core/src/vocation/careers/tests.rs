//! Synthetic counterexamples only. The paired lab uses normal, untouched founders.
use super::*;
use crate::{
    casting::CastBrief,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use std::path::Path;

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn fixture() -> Sim {
    let mut pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    pack.start_cities.clear();
    let mut s = Sim::create_studio(":memory:".as_ref(), pack, 67005, 6, brain()).unwrap();
    s.store.meta_set("studio", "pending").unwrap();
    s.cast_batch(CastBrief::Realistic, None, true, |_, _, _| {})
        .unwrap();
    s.store.meta_set("vocation.careers", "one").unwrap();
    let start = s.world.start;
    for r in s.world.residents.values_mut() {
        r.born = start.plus_days(-11000);
        r.cash_minor = 800_000;
        r.body.energy = 90.;
        r.skill = 85.;
        r.traits.conscientiousness = 0.75;
        r.traits.openness = 0.8;
        r.relations.clear();
        r.occupation = None;
        r.profession = Some("cashier".into());
        r.wage_minor = 1_300_000;
        let d = &mut r.portrait.as_mut().unwrap().daily_life;
        d.habits = vec![CRAFT.into()];
        d.hobbies = vec![CHANNEL.into()];
    }
    s.world
        .residents
        .get_mut(&1)
        .unwrap()
        .relations
        .insert(2, 0.6);
    s
}

fn sample(w: &mut World, key: &str, t: SimTime, activity: &str) {
    w.paths.entry(2).or_default().apply(
        t,
        &Change::Session {
            entry: Entry {
                at: t,
                activity: activity.into(),
                subject: key.into(),
                minutes: 90,
                note: "fixture".into(),
                change: 0.,
            },
            skill: None,
            strain: 0.,
            social: 0.,
        },
    );
}

fn opportunities(w: &World, m: Mode) -> Vec<(SimTime, Terms)> {
    (1..=60)
        .filter_map(|day| {
            let t = w.start.plus_days(day);
            offer(w, &w.residents[&1], t, m).map(|terms| (t, terms))
        })
        .collect()
}

fn action(w: &World, id: u32, t: SimTime) -> Event {
    let (intent, a) = tick(w, &w.residents[&id], t, Mode::One).unwrap();
    Event::ActionResolved {
        id,
        intent,
        actions: vec![a],
    }
}

fn reserve(w: &mut World) -> (SimTime, Terms) {
    sample(w, "writing", w.start, HOBBY_RESULT);
    let (t, terms) = opportunities(w, Mode::One).remove(0);
    let e = action(w, 1, t);
    w.apply(t, &e);
    assert_eq!(w.careers.active[&1].terms, terms);
    (t, terms)
}

fn advance(w: &mut World, t: SimTime, id: u32) {
    let e = action(w, id, t);
    w.apply(t, &e);
}

#[test]
fn title_failures_old_or_future_samples_are_not_work() {
    let mut s = fixture();
    let w = &mut s.world;
    let t = w.start;
    w.residents.get_mut(&2).unwrap().profession = Some("Популярная фотомодель".into());
    assert!(opportunities(w, Mode::One).is_empty());
    for (time, label) in [
        (t, PREPARE),
        (t, HOBBY_REFUSAL),
        (t.plus_days(-100), RESULT),
        (t.plus_days(61), RESULT),
    ] {
        sample(w, "photo", time, label);
    }
    assert!(opportunities(w, Mode::One).is_empty());
    sample(w, "photo", t, RESULT);
    assert!(!opportunities(w, Mode::One).is_empty());
    assert!(opportunities(w, Mode::Two).is_empty());
    assert!(opportunities(w, Mode::Off).is_empty());
    sample(w, "photo", t.plus_days(1), RESULT);
    assert!(!opportunities(w, Mode::Two).is_empty());
    w.residents.get_mut(&1).unwrap().relations.clear();
    assert!(opportunities(w, Mode::One).is_empty());
}

#[test]
fn eligibility_is_not_a_salary_or_a_fan_grant() {
    let mut s = fixture();
    let t = s.world.start;
    for field in [
        "music",
        "acting",
        "writing",
        "photo",
        "dance",
        "video",
        "journalism",
        "singing",
    ] {
        let mut w = s.world.clone();
        sample(&mut w, field, t, RESULT);
        let (now, _) = opportunities(&w, Mode::One).remove(0);
        let before = w.residents[&2].clone();
        for id in [1, 2] {
            for flag in 0..3 {
                let mut blocked = w.clone();
                let r = blocked.residents.get_mut(&id).unwrap();
                match flag {
                    0 => r.real = true,
                    1 => r.born = t.plus_days(-5000),
                    _ => r.alive = false,
                }
                assert!(tick(&blocked, &blocked.residents[&1], now, Mode::One).is_none());
            }
        }
        advance(&mut w, now, 1);
        let after = &w.residents[&2];
        assert_eq!(after.cash_minor, before.cash_minor);
        assert_eq!(after.followers, before.followers);
        assert_eq!(after.profession, before.profession);
        assert_eq!(after.wage_minor, before.wage_minor);
    }
    sample(&mut s.world, "music", t, RESULT);
    s.world.residents.get_mut(&1).unwrap().cash_minor = BUFFER + 10;
    assert!(opportunities(&s.world, Mode::One).is_empty());
}

#[test]
fn approval_after_work_once_never_earlier_or_by_the_worker() {
    let mut s = fixture();
    let w = &mut s.world;
    let (t, f) = reserve(w);
    let before = w.residents[&2].cash_minor;
    assert_eq!(w.residents[&1].cash_minor, 800_000 - f.fee);
    let accept = |id| Event::Effects {
        id,
        cause: "invalid".into(),
        effects: vec![(id, delta(1, Step::Accept, &f))],
    };
    w.apply(t.plus_days(2), &accept(1));
    advance(w, t.plus_days(7), 2);
    w.apply(t.plus_days(8), &accept(1));
    advance(w, t.plus_days(14), 2);
    w.apply(t.plus_days(15), &accept(2));
    assert_eq!(w.residents[&2].cash_minor, before);
    let at = t.plus_days(17);
    let pay = action(w, 1, at);
    let Event::ActionResolved { actions, .. } = &pay else {
        unreachable!()
    };
    assert_eq!(actions[0].cash_delta_for(2), f.fee);
    assert_eq!(actions[0].cash_delta_for(1), 0);
    w.apply(at, &pay);
    w.apply(at, &pay);
    w.apply(
        at,
        &Event::Effects {
            id: 1,
            cause: "stale".into(),
            effects: vec![(
                1,
                delta(
                    1,
                    Step::Cancel {
                        reason: "stale".into(),
                    },
                    &f,
                ),
            )],
        },
    );
    assert_eq!(w.residents[&1].cash_minor, 800_000 - f.fee);
    assert_eq!(w.residents[&2].cash_minor, before + f.fee);
    assert_eq!(w.careers.earned[&2], f.fee);
    assert!(w.careers.active.is_empty());
    assert_eq!(w.residents[&2].profession.as_deref(), Some("cashier"));
    assert_eq!(w.residents[&2].life.earned_creator, 0);
}

#[test]
fn cancellation_timeout_and_deactivation_release_exact_reserve() {
    let mut s = fixture();
    let w = &mut s.world;
    let (t, _) = reserve(w);
    for m in [Mode::Off, Mode::One] {
        let mut copy = w.clone();
        let due = t.plus_days(DEADLINE);
        assert!(
            copy.careers
                .refunds(Mode::One, t, due.plus_minutes(-1))
                .is_empty()
        );
        let (at, e) = copy.careers.refunds(m, t, due).remove(0);
        assert_eq!(at, if m == Mode::One { due } else { t });
        copy.apply(at, &e);
        copy.apply(at, &e);
        assert_eq!(copy.residents[&1].cash_minor, 800_000);
        assert_eq!(copy.residents[&2].cash_minor, 800_000);
        assert!(copy.careers.active.is_empty() && copy.careers.earned.is_empty());
    }
    w.residents
        .get_mut(&2)
        .unwrap()
        .portrait
        .as_mut()
        .unwrap()
        .daily_life
        .habits
        .push(QUIET.into());
    advance(w, t.plus_days(3), 2);
    assert_eq!(w.residents[&1].cash_minor, 800_000);
    assert!(w.careers.active.is_empty());
}

#[test]
fn failing_quality_cannot_turn_into_a_paid_order() {
    let mut s = fixture();
    let w = &mut s.world;
    let (t, _) = reserve(w);
    advance(w, t.plus_days(4), 2);
    let r = w.residents.get_mut(&2).unwrap();
    r.skill = 0.;
    r.traits.conscientiousness = 0.;
    r.body.energy = 33.;
    advance(w, t.plus_days(11), 2);
    advance(w, t.plus_days(15), 1);
    assert_eq!(w.residents[&1].cash_minor, 800_000);
    assert_eq!(w.residents[&2].cash_minor, 800_000);
    assert!(w.careers.active.is_empty() && w.careers.earned.is_empty());
}

fn run_routine(s: &Sim, t: SimTime, used: i64) -> Option<(String, ResolvedAction)> {
    let mind = brain();
    let judge = Judge {
        brain: &mind,
        pack: &s.pack,
        store: &s.store,
    };
    routine(
        &s.world,
        &s.world.residents[&2],
        t,
        t.plus_minutes(used),
        &judge,
        &DecisionContext::default(),
        || 0,
    )
    .unwrap()
}

#[test]
fn pending_choice_meeting_shift_and_low_energy_win_over_orders() {
    let mut s = fixture();
    let (t, _) = reserve(&mut s.world);
    let at = t.plus_days(3);
    assert!(run_routine(&s, at, 0).is_some());
    assert!(run_routine(&s, at, minutes_left(&s.world.residents[&2], at) - 89).is_none());
    s.world.paths.get_mut(&2).unwrap().pending = Some(Choice::default());
    assert!(run_routine(&s, at, 0).is_none());
    let path = s.world.paths.get_mut(&2).unwrap();
    path.pending = None;
    path.booking = Some(life::Booking {
        host: 2,
        guest: 1,
        when: at.plus_minutes(43),
        place: "двор".into(),
    });
    assert!(run_routine(&s, at, 0).is_none());
    s.world.paths.get_mut(&2).unwrap().booking = None;
    s.world.residents.get_mut(&2).unwrap().body.energy = 27.;
    assert!(run_routine(&s, at, 0).is_none());
}

#[test]
fn independent_author_keeps_posting_for_two_years_without_fees() {
    let mut s = fixture();
    s.world
        .residents
        .get_mut(&2)
        .unwrap()
        .portrait
        .as_mut()
        .unwrap()
        .daily_life
        .habits
        .push(UNPAID.into());
    let mut posts = 0;
    for week in 1..=104 {
        let at = s.world.start.plus_days(7 * week);
        s.world.residents.get_mut(&2).unwrap().body.energy = 90.; // reset between isolated slots
        if let Some((intent, a)) = run_routine(&s, at, 0) {
            if a.effects
                .iter()
                .any(|(_, d)| matches!(d, Delta::Post { .. }))
            {
                posts += 1;
            }
            s.world.apply(
                at,
                &Event::ActionResolved {
                    id: 2,
                    intent,
                    actions: vec![a],
                },
            );
        }
        assert!(offer(&s.world, &s.world.residents[&1], at.plus_days(1), Mode::One).is_none());
    }
    assert!(posts >= 2);
    assert!(s.world.careers.earned.is_empty());
}

#[test]
fn a_main_trade_takes_time_two_clients_and_willingness() {
    let mut s = fixture();
    let w = &mut s.world;
    let at = w.start.plus_days(90);
    let add = |w: &mut World, client, day| {
        w.careers.recent.entry(2).or_default().push(Payment {
            client,
            at: w.start.plus_days(day),
            field: "writing".into(),
            fee: 40_000,
        });
    };
    add(w, 1, 1);
    add(w, 3, 28);
    add(w, 1, 65);
    assert!(consider_switch(w, &w.residents[&2], at).is_none());
    let r = w.residents.get_mut(&2).unwrap();
    r.profession = Some("unemployed".into());
    r.wage_minor = 0;
    let a = consider_switch(w, &w.residents[&2], at).unwrap();
    w.apply(
        at,
        &Event::ActionResolved {
            id: 2,
            intent: SWITCH.into(),
            actions: vec![a],
        },
    );
    let r = &w.residents[&2];
    assert_eq!(r.profession.as_deref(), Some("Автор канала"));
    assert_eq!(
        r.occupation.as_ref().unwrap().schedule,
        WorkSchedule::Freelance
    );
    assert_eq!(r.wage_minor, 0);
    assert!(consider_switch(w, r, at.plus_days(7)).is_none());
}

#[test]
fn existing_bills_win_and_even_a_correct_offer_must_be_affordable() {
    let mut s = fixture();
    let start = s.world.start;
    sample(&mut s.world, "writing", start, HOBBY_RESULT);
    let (t, f) = opportunities(&s.world, Mode::One).remove(0);
    let mind = brain();
    let judge = Judge {
        brain: &mind,
        pack: &s.pack,
        store: &s.store,
    };
    let buyer = &s.world.residents[&1];
    let charge = |bills: i64| {
        routine(
            &s.world,
            buyer,
            t,
            t,
            &judge,
            &DecisionContext::default(),
            || bills,
        )
        .unwrap()
        .map_or(0, |(_, a)| a.cash_delta_for(1))
    };
    assert_eq!(charge(buyer.cash_minor - f.fee), -f.fee);
    assert_eq!(charge(buyer.cash_minor - f.fee + 1), 0);
}

#[test]
fn relocation_breaks_an_on_site_booking_but_not_a_remote_recording() {
    let s = fixture();
    for field in ["photo", "music"] {
        let mut w = s.world.clone();
        let start = w.start;
        sample(&mut w, field, start, HOBBY_RESULT);
        let (t, _) = opportunities(&w, Mode::One).remove(0);
        advance(&mut w, t, 1);
        advance(&mut w, t.plus_days(7), 2);
        w.residents.get_mut(&2).unwrap().city = "new-city".into();
        advance(&mut w, t.plus_days(14), 2);
        if field == "photo" {
            assert!(w.careers.active.is_empty());
            assert_eq!(w.residents[&1].cash_minor, 800_000);
        } else {
            assert!(matches!(w.careers.active[&1].stage, Stage::Delivered(_)));
        }
    }
}

#[test]
fn disabling_before_a_scheduled_action_does_not_refund_before_the_offer() {
    let mut s = fixture();
    let (t, _) = reserve(&mut s.world);
    let earlier = t.plus_minutes(-10);
    assert!(
        s.world
            .careers
            .refunds(Mode::Off, earlier, t.plus_minutes(-1))
            .is_empty()
    );
    let (at, _) = s.world.careers.refunds(Mode::Off, earlier, t).remove(0);
    assert_eq!(at, t);
}

#[test]
fn corrupt_amount_cannot_charge_the_wallet() {
    let mut s = fixture();
    let start = s.world.start;
    sample(&mut s.world, "writing", start, HOBBY_RESULT);
    let (t, terms) = opportunities(&s.world, Mode::One).remove(0);
    let e = Event::Effects {
        id: 1,
        cause: "fixture".into(),
        effects: vec![(
            1,
            Delta::Career {
                record: Box::new(Record {
                    order: 1,
                    step: Step::Offer { terms },
                    movement: Some((1, 5)),
                }),
            },
        )],
    };
    s.world.apply(t, &e);
    assert_eq!(s.world.residents[&1].cash_minor, 800_000);
    assert!(s.world.careers.active.is_empty());
}

#[test]
fn declining_sponsorship_survives_an_audience_above_the_threshold() {
    let mut s = fixture();
    let start = s.world.start;
    let r = s.world.residents.get_mut(&2).unwrap();
    r.portrait
        .as_mut()
        .unwrap()
        .daily_life
        .habits
        .push(UNPAID.into());
    for id in [1, 2] {
        s.world.residents.get_mut(&id).unwrap().followers = 30_000;
    }
    s.run_until(start.plus_days(25)).unwrap();
    for id in [1, 2] {
        let post = Delta::Post {
            id: s.world.post_count + 1,
            text: format!("Дневник №{id}"),
            topic: "the city".into(),
            likes: 0,
            comments: 0,
            new_followers: 0,
        };
        s.world.apply(
            s.world.now,
            &Event::Effects {
                id,
                cause: "fixture".into(),
                effects: vec![(id, post)],
            },
        );
    }
    s.run_until(start.plus_days(32)).unwrap();
    assert!(s.world.residents[&1].life.earned_creator > 0);
    assert_eq!(s.world.residents[&2].life.earned_creator, 0);
}

#[test]
fn actual_receipts_can_change_a_trade_but_cannot_override_a_stable_preference() {
    let mut s = fixture();
    let w = &mut s.world;
    let start = w.start;
    let r = w.residents.get_mut(&2).unwrap();
    r.wage_minor = 0;
    r.profession = Some("unemployed".into());
    w.residents.get_mut(&3).unwrap().relations.insert(2, 0.6);
    let mut t = start;
    for (client, day) in [(1, 1), (3, 32), (1, 63)] {
        sample(w, "writing", start.plus_days(day), HOBBY_RESULT);
        t = (1..=15)
            .map(|d| start.plus_days(day + d))
            .find(|at| offer(w, &w.residents[&client], *at, Mode::One).is_some())
            .unwrap();
        advance(w, t, client);
        advance(w, t.plus_days(3), 2);
        advance(w, t.plus_days(10), 2);
        advance(w, t.plus_days(12), client);
        assert!(w.careers.active.is_empty());
        if day < 63 {
            assert!(consider_switch(w, &w.residents[&2], t.plus_days(13)).is_none());
        }
    }
    let after = t.plus_days(17);
    assert_eq!(w.careers.recent[&2].len(), 3);
    let mut settled = w.clone();
    settled
        .residents
        .get_mut(&2)
        .unwrap()
        .portrait
        .as_mut()
        .unwrap()
        .daily_life
        .habits
        .push(KEEP_JOB.into());
    assert!(consider_switch(&settled, &settled.residents[&2], after).is_none());
    advance(w, after, 2);
    assert_eq!(w.residents[&2].profession.as_deref(), Some("Автор канала"));
    assert_eq!(w.residents[&2].wage_minor, 0);
}

#[test]
fn a_journalist_uses_the_catalogue_field_without_a_hobby_or_a_custom_title() {
    let mut s = fixture();
    let r = s.world.residents.get_mut(&2).unwrap();
    r.profession = Some("journalist".into());
    r.portrait.as_mut().unwrap().daily_life.hobbies.clear();
    assert!(in_cohort(&s.world, &s.world.residents[&2], s.world.start));
    assert!((1..=20).any(
        |d| run_routine(&s, s.world.start.plus_days(d), 0).is_some_and(|(_, a)| {
            a.effects.iter().any(|(_, delta)| {
                matches!(delta,Delta::Life{record}
           if matches!(record.as_ref(),Change::Session{entry,..} if entry.subject=="journalism"))
            })
        })
    ));
    s.store.meta_set("vocation.careers", "off").unwrap();
    assert!(run_routine(&s, s.world.start.plus_days(1), 0).is_none());
}
