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
        effects: vec![(id, delta(1, Step::Accept))],
    };
    w.apply(t.plus_days(2), &accept(1));
    advance(w, t.plus_days(7), 2);
    w.apply(t.plus_days(8), &accept(1));
    advance(w, t.plus_days(14), 2);
    w.apply(t.plus_days(15), &accept(2));
    assert_eq!(w.residents[&2].cash_minor, before);
    let at = t.plus_days(17);
    let pay = action(w, 1, at);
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
