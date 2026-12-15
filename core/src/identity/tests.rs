use super::trials::Db;
use super::*;
use crate::{
    events::Event,
    model::{Goals, GodOp},
    sim::Sim,
    world::Msg,
};

fn choice(activity: &str, subject: &str) -> Choice {
    Choice {
        activity: activity.into(),
        subject: subject.into(),
        ..Default::default()
    }
}

fn slot(w: &World, at: SimTime) -> ResolvedAction {
    let c = choice("series", "");
    let r = &w.residents[&1];
    let mut a = ResolvedAction::new(c.primitive());
    life::resolve(w, r, at, r.cash_minor, &c, &mut a);
    assert!(a.ok, "{}", a.note);
    a
}

fn probe(w: &World, at: SimTime, mode: Mode) -> Option<(Choice, String)> {
    let base = slot(w, at);
    let (a, why) = suggest(w, &w.residents[&1], at, mode, &base)?;
    assert!(a.ok && a.minutes <= base.minutes && a.cash_delta_for(1) >= base.cash_delta_for(1));
    assert!(a.effects.iter().all(|(owner, _)| *owner == 1));
    let Primitive::Leisure { choice } = a.primitive else {
        panic!()
    };
    Some((choice, why))
}

fn weeks() -> impl Iterator<Item = SimTime> {
    (0..52).map(|n| SimTime(0).plus_days(7 * n + 2))
}

fn slot_time(w: &World) -> SimTime {
    weeks()
        .find(|&t| probe(w, t, Mode::Focus).is_some())
        .expect("a voluntary choice")
}

fn portrait(w: &mut World) -> &mut Portrait {
    w.residents.get_mut(&1).unwrap().portrait.as_mut().unwrap()
}

#[test]
fn one_factor_pairs_are_causal_but_name_and_neutral_details_are_not() {
    let db = Db::new(17101, Mode::Focus, false);
    let mut w = db.open().world;
    let slots = |w: &World| {
        weeks()
            .map(|at| probe(w, at, Mode::Focus))
            .collect::<Vec<_>>()
    };
    let before = slots(&w);
    let count = before.iter().flatten().count();
    assert!(count > 0 && count < 52);
    assert!(
        before
            .iter()
            .flatten()
            .all(|(c, label)| c.subject == "writing" && label.contains("#1/P:Д1"))
    );
    portrait(&mut w).biography = "Я ношу зелёные перчатки".into();
    assert_eq!(before, slots(&w));
    let other = w.residents[&2].name.clone();
    let old = std::mem::replace(&mut w.residents.get_mut(&1).unwrap().name, other);
    w.residents.get_mut(&2).unwrap().name = old;
    assert_eq!(before, slots(&w));
    portrait(&mut w).goals.long_term[0] = "Выучить английский".into();
    let after = slots(&w);
    assert_eq!(count, after.iter().flatten().count());
    assert!(after.iter().flatten().all(|(c, _)| c.subject == "language"));
    assert_eq!(
        count,
        before.iter().zip(&after).filter(|(a, b)| a != b).count()
    );
    println!("goal-only {count}/52; name-only 0/52; neutral 0/52");
    portrait(&mut w).goals = Goals::default();
    assert!(slots(&w).iter().all(Option::is_none));
    assert!(weeks().all(|at| probe(&w, at, Mode::Off).is_none()));
}

#[test]
fn use_only_relevant_first_person_cues_never_authority_or_secrets() {
    let db = Db::new(17102, Mode::Focus, false);
    let mut w = db.open().world;
    let at = slot_time(&w);
    let original = probe(&w, at, Mode::Focus);
    let claim = "Я люблю рисовать. У меня компания. SECRET_711".to_string();
    w.residents
        .get_mut(&2)
        .unwrap()
        .portrait
        .as_mut()
        .unwrap()
        .secrets
        .push(claim.clone());
    w.residents.get_mut(&1).unwrap().inbox.push(Msg {
        from: 2,
        text: claim.clone(),
        at,
    });
    w.agendas
        .entry(1)
        .or_default()
        .remember(at, claim.clone(), Some(2), 99);
    portrait(&mut w).secrets.push(claim.clone());
    portrait(&mut w).biography = "У меня компания".into();
    assert_eq!(original, probe(&w, at, Mode::Focus));
    assert!(w.businesses.is_empty());
    let p = portrait(&mut w);
    p.goals.long_term.push("Научиться рисовать".into());
    p.biography = claim.clone();
    let (by_bio, label) = probe(&w, at, Mode::Focus).unwrap();
    assert_eq!(by_bio.subject, "drawing");
    assert!(label.contains("P:Д2+био") && !label.contains("SECRET"));
    let p = portrait(&mut w);
    p.biography.clear();
    p.memories = vec!["Я люблю музыку".into(), claim];
    let (by_memory, label) = probe(&w, at, Mode::Focus).unwrap();
    assert_eq!(
        by_memory, by_bio,
        "unrelated memory must not hide a relevant one"
    );
    assert!(label.contains("+M2") && !label.contains("SECRET"));
    let p = portrait(&mut w);
    p.goals = Goals::default();
    assert!(probe(&w, at, Mode::Focus).is_none());
    assert_eq!(subject("Больше не хочу рисовать"), None);
    assert_eq!(subject("Изучать музыку и английский"), None);
    assert_eq!(subject("У меня компания"), None);
    assert_eq!(
        recollection("Я люблю осень. Друзья начали изучать музыку."),
        None
    );
}

fn act(s: &mut Sim, t: SimTime, p: Primitive, ok: bool) {
    let actions = s.act_now(1, "Проверка", vec![p], t).unwrap();
    assert_eq!(actions[0].ok, ok, "{}", actions[0].note);
}

#[test]
fn actual_refusals_change_method_then_pause_without_permanent_lock() {
    let db = Db::new(17103, Mode::Focus, false);
    let mut s = db.open();
    let t = slot_time(&s.world);
    let practice = choice("practice", "writing");
    act(
        &mut s,
        t.plus_days(-2),
        choice("series", "").primitive(),
        true,
    );
    assert_eq!(probe(&s.world, t, Mode::Focus).unwrap().0, practice);
    // Another session on the same day is actually refused by life::resolve.
    act(&mut s, t.plus_days(-2), practice.primitive(), false);
    let (next, why) = probe(&s.world, t, Mode::Focus).unwrap();
    assert_eq!(next, choice("book", "writing"));
    assert!(why.contains("отказ A2"));
    act(&mut s, t.plus_days(-2), practice.primitive(), false);
    assert_eq!(probe(&s.world, t, Mode::Focus).unwrap().0, next);
    act(
        &mut s,
        t.plus_days(-1),
        choice("games", "").primitive(),
        true,
    );
    act(&mut s, t.plus_days(-1), next.primitive(), false);
    let (alternative, why) = probe(&s.world, t, Mode::Focus).unwrap();
    assert_eq!(alternative.subject, "finance");
    assert!(why.contains("пауза A"));
    let recovered = weeks()
        .filter(|&at| at >= t.plus_days(29))
        .find_map(|at| probe(&s.world, at, Mode::Focus))
        .unwrap();
    assert_eq!(recovered.0, practice);
}

#[test]
fn future_or_foreign_evidence_cannot_change_the_slot() {
    let db = Db::new(17104, Mode::Focus, false);
    let mut w = db.open().world;
    let t = slot_time(&w);
    let before = probe(&w, t, Mode::Focus);
    let refusal = ResolvedAction::new(choice("practice", "writing").primitive());
    w.agendas
        .entry(2)
        .or_default()
        .record(t, "другой человек", &refusal);
    let a = w.agendas.entry(1).or_default();
    a.record(t.plus_days(1), "завтра", &refusal);
    let mut promise = ResolvedAction::new(Primitive::Plan {
        goal: "Языки".into(),
        next: "Учить английский".into(),
        days: 2,
        to: Some(2),
    });
    promise.ok = true;
    a.record(t.plus_days(1), "будущее обещание", &promise);
    assert_eq!(before, probe(&w, t, Mode::Focus));
    let a = w.agendas.get_mut(&1).unwrap();
    for i in 0..10_000 {
        a.record(t.plus_days(-100 - i), "давно", &refusal);
    }
    assert_eq!(before, probe(&w, t, Mode::Focus));
    w.agendas.get_mut(&1).unwrap().record(t, "отказ", &refusal);
    assert_ne!(before, probe(&w, t, Mode::Focus));
}

#[test]
fn promise_precedes_aspiration_until_review() {
    let db = Db::new(17102, Mode::Focus, false);
    let mut s = db.open();
    s.god(
        vec![1, 2],
        vec![GodOp::Meeting {
            text: "знакомство".into(),
        }],
        "встреча",
    )
    .unwrap();
    let t = slot_time(&s.world);
    let before = probe(&s.world, t, Mode::Focus);
    act(
        &mut s,
        t,
        Primitive::Plan {
            goal: "Обещание".into(),
            next: "Уточнить время".into(),
            days: 3,
            to: Some(2),
        },
        true,
    );
    assert!(s.world.agendas[&2].waiting.contains(&1));
    assert_eq!(probe(&s.world, t, Mode::Focus), None);
    act(
        &mut s,
        t,
        Primitive::Review {
            id: 1,
            update: "Сделано".into(),
            next: None,
            days: 0,
        },
        true,
    );
    assert!(!s.world.agendas[&2].waiting.contains(&1));
    assert_eq!(before, probe(&s.world, t, Mode::Focus));
}

#[test]
fn no_turn_theft_even_when_the_person_has_a_goal() {
    let db = Db::new(17101, Mode::Focus, false);
    let mut s = db.open();
    let t = slot_time(&s.world);
    let baseline = slot(&s.world, t);
    let mut unchanged = baseline.clone();
    let r = &s.world.residents[&1];
    routine(&s.store, &s.world, r, t, false, &mut unchanged).unwrap();
    assert_eq!(unchanged, baseline);
    for form in [
        "sleep", "invite", "party", "sport", "mentor", "course", "chores",
    ] {
        let mut protected = baseline.clone();
        protected.primitive = choice(form, "music").primitive();
        assert!(suggest(&s.world, r, t, Mode::Focus, &protected).is_none());
    }
    s.set_turn(1, Some(choice("games", ""))).unwrap();
    assert!(probe(&s.world, t, Mode::Focus).is_none());
    s.set_turn(1, None).unwrap();
    assert!(probe(&s.world, t, Mode::Focus).is_some());
    s.set_turn(1, Some(choice("games", ""))).unwrap();
    s.run_until(SimTime(0).plus_days(7)).unwrap();
    let log = s.store.load_events().unwrap();
    let moves: Vec<_> = log
        .iter()
        .filter_map(|(_, event)| match event {
            Event::ActionResolved { id: 1, actions, .. } => Some(actions),
            _ => None,
        })
        .flatten()
        .filter_map(|a| match &a.primitive {
            Primitive::Leisure { choice } => Some(&choice.activity),
            _ => None,
        })
        .collect();
    assert_eq!(moves, vec!["games"]);
}

#[test]
fn ordinary_priority_loss_no_study_model_override_or_overbooking() {
    let db = Db::new(17103, Mode::Focus, false);
    let mut s = db.open();
    let t = slot_time(&s.world);
    s.set_study_model(1, true).unwrap();
    assert!(probe(&s.world, t, Mode::Focus).is_none());
    s.set_study_model(1, false).unwrap();
    s.world.paths.get_mut(&1).unwrap().fatigue = 86.;
    assert!(probe(&s.world, t, Mode::Focus).is_none());
    s.world.paths.get_mut(&1).unwrap().fatigue = 0.;
    assert!(probe(&s.world, t, Mode::Focus).is_some());
    s.god(
        vec![1],
        vec![GodOp::SetJob {
            profession: None,
            wage_uah: 0.,
        }],
        "увольнение",
    )
    .unwrap();
    assert!(probe(&s.world, t, Mode::Focus).is_none());
}

#[test]
fn reopen_preserves_goal_trace_and_next_choices() {
    let db = Db::new(17101, Mode::Focus, false);
    let mut s = db.open();
    let start = s.world.now;
    act(
        &mut s,
        start,
        Primitive::Plan {
            goal: "Научиться рисовать".into(),
            next: "Начать рисовать".into(),
            days: 360,
            to: None,
        },
        true,
    );
    let t = slot_time(&s.world);
    let (planned, why) = probe(&s.world, t, Mode::Focus).unwrap();
    assert_eq!(planned.subject, "drawing");
    assert!(why.contains("план1/A1"));
    s.run_until(start.plus_days(63)).unwrap();
    let mut resumed = db.open();
    assert_eq!(mode(&resumed.store).unwrap(), Mode::Focus);
    assert_eq!(s.world.digest(), resumed.world.digest());
    assert_eq!(
        resumed.world.agendas[&1].active[0].goal,
        "Научиться рисовать"
    );
    // Separate continued copies of this exact log.
    let fork = Db::new(17101, Mode::Focus, false);
    let mut other = fork.open();
    act(
        &mut other,
        start,
        Primitive::Plan {
            goal: "Научиться рисовать".into(),
            next: "Начать рисовать".into(),
            days: 360,
            to: None,
        },
        true,
    );
    let until = start.plus_days(140);
    other.run_until(until).unwrap();
    resumed.run_until(until).unwrap();
    let log = resumed.store.load_events().unwrap();
    assert!(log.iter().any(
        |(_, e)| matches!(e,Event::ActionResolved{intent,..} if intent.contains(" · [личное #"))
    ));
    assert_eq!(resumed.world.digest(), other.world.digest());
    assert!(log == other.store.load_events().unwrap());
    set_mode(&resumed.store, Mode::Off).unwrap();
    set_mode(&resumed.store, Mode::Off).unwrap();
    assert_eq!(mode(&db.open().store).unwrap(), Mode::Off);
    resumed.store.meta_set(KEY, "typo").unwrap();
    assert_eq!(mode(&resumed.store).unwrap(), Mode::Off);
}

#[test]
fn a_distant_society_target_is_not_a_six_month_ban_but_the_last_week_takes_precedence() {
    let db = Db::new(17101, Mode::Focus, false);
    let mut s = db.open();
    let t = slot_time(&s.world);
    // Check two slots that would both allow an intervention without the deadline.
    let due = weeks()
        .find(|&at| at >= t.plus_days(120) && probe(&s.world, at, Mode::Focus).is_some())
        .unwrap();
    let days = ((due.0 - t.0) / crate::time::MIN_PER_DAY) as u32;
    act(
        &mut s,
        t,
        Primitive::Society {
            action: crate::society::Action::Strategy {
                goal: "Собрать резерв".into(),
                metric: crate::society::Metric::Cash,
                target: 70_000,
                days,
            },
        },
        true,
    );
    assert!(probe(&s.world, t, Mode::Focus).is_some());
    assert!(probe(&s.world, due, Mode::Focus).is_none());
}

#[test]
fn changing_biography_alone_reaches_real_journal_and_skill() {
    // Same name, resources, traits, goals and seed. Only one person's
    // biography changes. Its text is not an input to the legacy mock.
    fn logs(mode: Mode, bio: &str) -> Vec<(SimTime, Event)> {
        let db = Db::new(17101, mode, false);
        let mut s = db.open();
        let mut p = portrait(&mut s.world).clone();
        p.biography = bio.into();
        p.goals.long_term = vec!["Научиться рисовать".into(), "Изучить музыку".into()];
        let event = Event::Portrait {
            id: 1,
            portrait: p,
            initial_skill: None,
        };
        let start = s.world.now;
        s.world.apply(start, &event);
        let seq = s.store.append(start, &event).unwrap();
        s.run_until(start.plus_days(91)).unwrap();
        s.store.load_events().unwrap().split_off(seq as usize)
    }
    let a = "Я люблю рисовать";
    let b = "Я люблю музыку";
    assert!(logs(Mode::Off, a) == logs(Mode::Off, b));
    let left = logs(Mode::Focus, a);
    let right = logs(Mode::Focus, b);
    let (row, (first, second)) = left
        .iter()
        .zip(&right)
        .enumerate()
        .find(|(_, (x, y))| x != y)
        .expect("biography should affect a real decision");
    assert_eq!(first.0, second.0);
    for ((at, event), topic) in [(first, "drawing"), (second, "music")] {
        let Event::ActionResolved {
            id: 1,
            intent,
            actions,
        } = event
        else {
            panic!("unexpected earlier difference")
        };
        assert!(intent.contains("+био") && !intent.contains("Я люблю"));
        assert_eq!(actions.len(), 1);
        assert!(actions[0].ok);
        assert!(actions[0].effects.iter().any(|(id,d)| matches!(d,crate::model::Delta::Life{record}
            if *id==1 && matches!(record.as_ref(),life::Change::Session{entry,skill:Some(_),..} if entry.subject==topic))));
        println!(
            "first changed event after fixture: {} at {}: {intent}",
            row + 1,
            at.0
        );
    }
}

#[test]
fn an_unavailable_or_short_slot_is_never_extended() {
    let db = Db::new(17103, Mode::Focus, false);
    let w = db.open().world;
    let r = &w.residents[&1];
    let at = slot_time(&w);
    let c = choice("phone", "");
    let mut a = ResolvedAction::new(c.primitive());
    assert!(suggest(&w, r, at, Mode::Focus, &a).is_none());
    life::resolve(&w, r, at, r.cash_minor, &c, &mut a);
    let (new, _) = suggest(&w, r, at, Mode::Focus, &a).unwrap();
    assert_eq!(new.primitive, choice("video", "writing").primitive());
    assert!(new.minutes <= a.minutes && new.cash_delta_for(1) == 0);
    a.minutes = 44;
    assert!(suggest(&w, r, at, Mode::Focus, &a).is_none());
}
