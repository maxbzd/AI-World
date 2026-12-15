use crate::{
    cases::{Case, arrange},
    choice::{self, Decision::*, Mode, Query},
    execute::{apply, suggest},
    memory::{self, Key, Kind, Outcome, Reply},
    stage::{self, Scratch, act, clock, plan, say},
};
use aiworld_core::{
    events::Event,
    model::{Delta, GodOp, Primitive},
    sim::Sim,
};
use anyhow::Result;

fn setup(case: Case) -> Result<(Scratch, Sim)> {
    let tmp = Scratch::new()?;
    let mut s = stage::create(&tmp.db(), 50401)?;
    arrange(&mut s, case, 7)?;
    Ok((tmp, s))
}

#[test]
fn closure_after_rescheduling_reports_the_latest_receipt() -> Result<()> {
    let (_tmp, mut s) = setup(Case::NewSlot)?;
    let (p, _) = suggest(&s, 1, 1)?;
    assert_eq!(p.decision, Go);
    assert!(apply(&mut s, p)?.is_some());
    let (p, _) = suggest(&s, 1, 1)?;
    assert!(matches!(p.decision, Settle(_)));
    assert!(apply(&mut s, p)?.unwrap().ok);
    let (p, ctx) = suggest(&s, 1, 1)?;
    assert_eq!(p.decision, Stop);
    let top = ctx.0[0].unwrap();
    assert_eq!((top.kind, top.key), (Kind::Closed, Some(Key(1, 1))));
    Ok(())
}

#[test]
fn last_unstructured_reply_cannot_keep_permission_or_replay_an_old_proposal() -> Result<()> {
    let (_tmp, mut s) = setup(Case::Confirmed)?;
    let (old, _) = suggest(&s, 1, 1)?;
    assert_eq!(old.decision, Go);
    // Same minute: ordering must break the tie. No special lab syntax.
    say(&mut s, 2, 1, "Ой, не приду. Не жди.")?;
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Verify);
    assert!(apply(&mut s, old)?.is_none());
    Ok(())
}

#[test]
fn duplicate_attempt_blocked_even_before_review_and_after_restart() -> Result<()> {
    let (tmp, mut s) = setup(Case::Recover)?;
    let (p, _) = suggest(&s, 1, 1)?;
    assert_eq!(p.decision, Practice);
    assert!(apply(&mut s, p)?.unwrap().ok);
    let mut s = stage::reload(s, &tmp.db())?;
    let before = s.world.digest();
    assert!(apply(&mut s, p)?.is_none());
    assert_eq!(s.world.digest(), before);
    let (settle, _) = suggest(&s, 1, 1)?;
    assert_eq!(settle.decision, Settle(Outcome::Practised));
    assert!(apply(&mut s, settle)?.unwrap().ok);
    assert!(apply(&mut s, settle)?.is_none());
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Stop);
    Ok(())
}

#[test]
fn another_persons_message_and_intent_are_not_evidence() -> Result<()> {
    let (_tmp, s) = setup(Case::Private)?;
    let mut log = s.store.load_events()?;
    let at = s.world.now;
    let before = memory::read(&log, 1, at);
    let mut mutated = false;
    for (_, ev) in &mut log {
        if let Event::ActionResolved {
            id: 2,
            intent,
            actions,
        } = ev
        {
            *intent = "Встреча 1.0: буду".to_string();
            for a in actions {
                for (_, d) in &mut a.effects {
                    if let Delta::Message { to: 3, text } = d {
                        *text = "Встреча 1.0: отказываюсь".into();
                        mutated = true;
                    }
                }
            }
        }
    }
    assert!(mutated);
    assert_eq!(before.cards, memory::read(&log, 1, at).cards);
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Verify);
    Ok(())
}

#[test]
fn refusing_at_the_same_time_invalidates_already_issued_advice() -> Result<()> {
    let (_tmp, mut s) = setup(Case::Confirmed)?;
    let p = suggest(&s, 1, 1)?.0;
    say(&mut s, 2, 1, "Встреча 1.0: отказываюсь")?;
    let before = s.world.digest();
    assert!(apply(&mut s, p)?.is_none());
    assert_eq!(before, s.world.digest());
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Respect);
    Ok(())
}

#[test]
fn names_are_not_identities() -> Result<()> {
    let (_tmp, mut s) = setup(Case::Namesake)?;
    let a = suggest(&s, 1, 1)?;
    assert_eq!(a.0.decision, Verify);
    assert_eq!(s.world.residents[&2].name, s.world.residents[&3].name);
    s.god(
        vec![3],
        vec![GodOp::Rename {
            name: "Нет совпадений".into(),
        }],
        "Другой фон",
    )?;
    assert_eq!(a, suggest(&s, 1, 1)?);
    Ok(())
}

#[test]
fn future_message_not_available_until_delivery() -> Result<()> {
    let (_tmp, mut s) = setup(Case::Future)?;
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Verify);
    let later = s.world.now.plus_minutes(1);
    clock(&mut s, later)?;
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Go);
    Ok(())
}

#[test]
fn retracting_a_report_does_not_create_a_firsthand_fact() -> Result<()> {
    let (_tmp, s) = setup(Case::Correction)?;
    let (p, ctx) = suggest(&s, 1, 1)?;
    let c = ctx.0[0].unwrap();
    assert_eq!((c.from, c.kind), (3, Kind::Received(Reply::RetractReport)));
    assert_eq!(p.decision, Verify);
    Ok(())
}

#[test]
fn only_current_version_and_actual_sender_can_authorize_travel() -> Result<()> {
    let (_tmp, mut s) = setup(Case::Changed)?;
    say(&mut s, 2, 1, "Встреча 1.0: буду")?;
    say(&mut s, 3, 1, "Встреча 1.1: буду")?;
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Verify);
    // The current R6 judge ignores short version numerals for similarity;
    // a rejected message does NOT count as an accepted response.
    let rejected = act(
        &mut s,
        2,
        "Ответить",
        Primitive::Message {
            to: 1,
            text: "Встреча 1.1: буду".into(),
        },
    )?;
    assert!(!rejected.ok && rejected.note.contains("same"));
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Verify);
    let (_tmp, other) = setup(Case::NewSlot)?;
    assert_eq!(suggest(&other, 1, 1)?.0.decision, Go);
    Ok(())
}

#[test]
fn unknown_plan_is_not_a_music_lesson_and_no_plan_is_a_noop() -> Result<()> {
    let tmp = Scratch::new()?;
    let mut s = stage::create(&tmp.db(), 50413)?;
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Stop);
    assert!(
        act(
            &mut s,
            1,
            "Своя цель",
            Primitive::Plan {
                goal: "Огород".into(),
                next: "Посадить томаты".into(),
                days: 1,
                to: None
            }
        )?
        .ok
    );
    let t = s.world.now.plus_days(1);
    clock(&mut s, t)?;
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Verify);
    Ok(())
}

#[test]
fn a_refusal_survives_100_unrelated_messages() -> Result<()> {
    let tmp = Scratch::new()?;
    let mut s = stage::create(&tmp.db(), 50411)?;
    plan(&mut s, 30, true)?;
    say(&mut s, 2, 1, "Встреча 1.0: отказываюсь")?;
    let t = s.world.now;
    for i in 1..=100 {
        clock(&mut s, t.plus_minutes(400 * i))?;
        say(
            &mut s,
            2,
            1,
            &format!("Встреча после работы: зал{i} время{i} билет{i}"),
        )?;
    }
    clock(&mut s, t.plus_days(30))?;
    let projection = memory::with_labels(&s.store.load_events()?, 1, s.world.now);
    let v = s.world.view(1, s.world.now);
    let q = Query::from_view(&v, s.world.now, 1);
    let goal = &v.plans[0].goal;
    for mode in [Mode::Recent, Mode::Lookup, Mode::Agenda] {
        let ctx = choice::retrieve(mode, &s, &v, q, goal, &projection)?;
        assert!(
            !ctx.0
                .iter()
                .flatten()
                .any(|c| c.kind == Kind::Received(Reply::No))
        );
    }
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Respect);
    Ok(())
}

#[test]
fn overdue_and_uncertain_responses_do_not_authorize_travel() -> Result<()> {
    let (_tmp, mut s) = setup(Case::Confirmed)?;
    let t = s.world.agendas[&1].active[0].due.plus_minutes(240);
    clock(&mut s, t)?;
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Verify);
    Ok(())
}

#[test]
fn removing_the_message_from_the_projection_changes_the_advice() -> Result<()> {
    let (_tmp, s) = setup(Case::Confirmed)?;
    let mut log = s.store.load_events()?;
    let t = s.world.now;
    let v = s.world.view(1, t);
    let q = Query::from_view(&v, t, 1);
    let before = memory::read(&log, 1, t);
    log.retain(|(_, e)| !matches!(e, Event::ActionResolved { id: 2, .. }));
    let after = memory::read(&log, 1, t);
    let get =
        |p| choice::retrieve(Mode::Target, &s, &v, q, "", p).map(|ctx| choice::decide(q, ctx));
    assert_eq!(get(&before)?, Go);
    assert_eq!(get(&after)?, Verify);
    Ok(())
}

#[test]
fn two_live_plans_are_not_interchangeable() -> Result<()> {
    let tmp = Scratch::new()?;
    let mut s = stage::create(&tmp.db(), 50420)?;
    plan(&mut s, 7, false)?;
    let second = act(
        &mut s,
        1,
        "Клуб",
        Primitive::Plan {
            goal: "Сходить на встречу".into(),
            next: "Встреча 2.0".into(),
            to: Some(2),
            days: 7,
        },
    )?;
    assert!(second.ok, "{}", second.note);
    say(&mut s, 2, 1, "Встреча 1.0: отказываюсь")?;
    say(&mut s, 2, 1, "Встреча 2.0: буду")?;
    let at = s.world.now.plus_days(7);
    clock(&mut s, at)?;
    let guitar = suggest(&s, 1, 1)?.0;
    let travel = suggest(&s, 1, 2)?.0;
    assert_eq!(guitar.decision, Practice);
    assert_eq!(travel.decision, Go);
    assert!(apply(&mut s, travel)?.is_some());
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Practice);
    Ok(())
}

#[test]
fn a_different_condition_ending_is_not_clearance_to_perform() -> Result<()> {
    let (_tmp, mut s) = setup(Case::Ill)?;
    let now = s.world.now;
    let e = Event::HealthMonthly {
        id: 1,
        new: vec![],
        ended: vec!["cold".into()],
        worsened: vec![],
        health_d: 0.,
        mood_d: 0.,
        energy_d: 0.,
    };
    s.store.append(now, &e)?;
    s.world.apply(now, &e);
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Rest);
    Ok(())
}

#[test]
fn personal_evidence_says_nothing_about_a_strangers_health_or_plans() -> Result<()> {
    let (_tmp, s) = setup(Case::SickGuest)?;
    let at = s.world.now;
    let log = s.store.load_events()?;
    let mine = memory::read(&log, 1, at);
    let theirs = memory::read(&log, 2, at);
    assert!(mine.cards.iter().any(|c| c.kind == Kind::Ill));
    assert!(
        theirs
            .cards
            .iter()
            .all(|c| c.key.is_none() && !matches!(c.kind, Kind::Ill | Kind::Recovered))
    );
    Ok(())
}

#[test]
fn failed_review_does_not_loop_across_restarts_or_erase_a_receipt() -> Result<()> {
    let (tmp, mut s) = setup(Case::Confirmed)?;
    let p = suggest(&s, 1, 1)?.0;
    assert_eq!(p.decision, Go);
    assert!(apply(&mut s, p)?.unwrap().ok);
    let result = suggest(&s, 1, 1)?.0;
    assert!(matches!(
        result.decision,
        Settle(Outcome::Met | Outcome::Missed)
    ));
    for msg in [
        "Музыкальный клуб",
        "Книжное собрание",
        "Рабочие задачи",
        "Утренние маршруты",
    ] {
        say(&mut s, 1, 2, msg)?;
    }
    let blocked = apply(&mut s, result)?.unwrap();
    assert!(
        !blocked.ok && blocked.note.contains("several times"),
        "{}",
        blocked.note
    );
    let mut s = stage::reload(s, &tmp.db())?;
    let counts = s.store.event_counts()?;
    assert!(apply(&mut s, result)?.is_none());
    assert_eq!(counts, s.store.event_counts()?);
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Wait);
    let next = s.world.now.plus_days(1);
    clock(&mut s, next)?;
    let fresh = suggest(&s, 1, 1)?.0;
    assert_eq!(fresh.decision, result.decision);
    assert!(apply(&mut s, fresh)?.unwrap().ok);
    assert_eq!(suggest(&s, 1, 1)?.0.decision, Stop);
    Ok(())
}
