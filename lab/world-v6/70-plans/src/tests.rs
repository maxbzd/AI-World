use super::*;
use account::{FIRST, MAIL, MEETING};
use aiworld_core::{
    model::{Delta, GodOp},
    time::SimTime,
};
use engine::{MARK, slot};
use goal::FEE;
use run::{Progress, Report};
use rusqlite::Connection;
use std::path::Path;

const RIVER: &str = "Речной путеводитель: общий черновик; анонс; гонорар";
const AUDIO: &str = "Аудио воспоминаний района: встреча у парка; общий черновик; практика музыка; практика редактура; купить наушники; гонорар; анонс";
const BUY: &str = "Три кадра: купить камеру";

fn cfg(text: &str, seed: u64) -> Config {
    Config {
        kopecks: FEE,
        spend: true,
        ..Config::new(text, seed)
    }
}
fn open(c: &Config, path: &Path) -> Result<(Sim, Progress)> {
    let s = engine::source(path, c.seed, c.cash, c.compete)?;
    let p = Progress::start(&s, path, c, Mode::D)?;
    Ok((s, p))
}
fn result(c: &Config) -> Result<Report> {
    let tmp = Scratch::new()?;
    let path = tmp.0.join("plan.db");
    let (s, p) = open(c, &path)?;
    run::finish(s, &path, p, &Goal::read(&c.text))
}
fn split() -> Config {
    Config {
        split: true,
        ..cfg(RIVER, 55101)
    }
}
fn book(c: &Config, s: &Sim) -> Result<account::Account> {
    account::read(c, &Goal::read(&c.text), &s.store.load_events()?, &s.world)
}

#[test]
fn cancellation_retains_only_settled_work_and_fees() -> Result<()> {
    for (week, paid) in [(1, 0), (2, 0), (3, 0), (4, FIRST), (5, FEE)] {
        let c = Config {
            cancel: Some(week),
            ..split()
        };
        let r = result(&c)?;
        assert_eq!(r.cost.ledger.paid, paid, "{week}");
        assert_eq!(r.cost.fee_paid, paid);
        assert_eq!(r.cost.ledger.has("fee"), paid == FEE);
        assert!(!r.cost.ledger.has("post"));
        assert!(
            r.trace
                .iter()
                .filter(|t| t.week >= week)
                .all(|t| t.choice.is_none() || matches!(t.choice, Some(P::StopProject { .. })))
        );
        if week == 2 {
            assert_eq!(r.cost.ledger.stopped_by, Some(1));
            assert!(r.cost.ledger.draft.is_none());
        }
        if week >= 3 {
            assert!(r.cost.ledger.has("joint"))
        }
    }
    Ok(())
}
#[test]
fn the_last_command_is_not_a_free_cancellation() -> Result<()> {
    let c = Config {
        commands: 1,
        cancel: Some(2),
        ..cfg(RIVER, 55101)
    };
    for r in compare(&c)? {
        assert!(r.cost.ledger.attempts <= 1);
        assert!(r.cost.ledger.draft.is_none());
        assert_eq!(r.cost.fee_paid, 0);
    }
    let c = Config {
        commands: 2,
        cancel: Some(2),
        ..cfg("Прогулка: общий черновик", 55101)
    };
    let r = result(&c)?;
    assert_eq!(r.cost.ledger.attempts, 2);
    assert_eq!(r.cost.ledger.stopped_by, Some(1));
    Ok(())
}
#[test]
fn no_show_costs_two_calendar_slots_and_replanning_requires_a_new_contact() -> Result<()> {
    let c = Config {
        minutes: 1000,
        commands: 10,
        kopecks: 6_000_000,
        ..cfg(AUDIO, 55103)
    };
    let r = result(&c)?;
    let e = &r.cost.ledger;
    assert_eq!(e.missed, [2].into());
    assert_eq!(e.met, [3].into());
    assert_eq!(e.draft.as_ref().unwrap().peer, 3);
    assert_eq!(r.cost.calendar, 2 * MEETING);
    assert_eq!(
        r.cost.minutes,
        e.minutes + e.failed_minutes + e.peer_minutes + 2 * MEETING
    );
    assert!(e.peer_minutes >= 120 && r.cost.peer_commands >= 2);
    assert_eq!(r.completion, "full");
    Ok(())
}
#[test]
fn no_show_cannot_borrow_minutes_from_next_booking() -> Result<()> {
    let c = Config {
        minutes: 2 * (MEETING + 10) - 1,
        ..cfg("Репетиция: общий черновик; встреча у парка", 55103)
    };
    let r = result(&c)?;
    assert_eq!(r.cost.calendar, MEETING);
    assert!(r.cost.ledger.missed.contains(&2));
    assert_eq!(r.cost.ledger.attempts, 1);
    assert!(r.cost.minutes <= c.minutes);
    assert!(!r.cost.ledger.has("meet"));
    Ok(())
}
#[test]
fn reserve_before_consent_and_no_second_request_after_refusal() -> Result<()> {
    let c = Config {
        compete: true,
        ..cfg(RIVER, 55117)
    };
    let r = result(&c)?;
    assert_eq!(r.cost.ledger.refused, [2].into());
    assert_eq!(r.cost.ledger.draft.as_ref().unwrap().peer, 3);
    assert_eq!(
        r.trace
            .iter()
            .filter(|t| matches!(t.choice, Some(P::Collaborate { with: 2, .. })))
            .count(),
        1
    );
    assert_eq!(r.trace[0].reserve, MAIL + 120 + MAIL);
    let low = Config {
        minutes: 3 * MAIL + 120 - 1,
        ..c
    };
    for q in compare(&low)? {
        assert!(q.cost.ledger.draft.is_none());
        assert_eq!(q.cost.peer_commands, 0);
    }
    Ok(())
}
#[test]
fn unused_limit_does_not_let_the_judge_overspend_by_one_kopeck() -> Result<()> {
    let c = Config {
        kopecks: 6_000_000,
        commands: 1,
        ..cfg(BUY, 55105)
    };
    let price = result(&c)?.cost.ledger.paid;
    assert!(price > 1);
    let exact = Config {
        kopecks: price,
        ..c.clone()
    };
    assert_eq!(result(&exact)?.cost.ledger.paid, price);
    let below = Config {
        kopecks: price - 1,
        ..c
    };
    for r in compare(&below)? {
        assert!(r.cost.ledger.paid <= price - 1);
        assert!(!matches!(r.trace[0].choice, Some(P::Buy { .. })));
    }
    Ok(())
}
#[test]
fn reduced_budget_keeps_the_independent_session_not_an_announcement() -> Result<()> {
    let c = Config {
        commands: 1,
        minutes: 90,
        kopecks: 1,
        ..cfg("Кадр: купить камеру; практика рисунок; анонс", 55101)
    };
    let rows = compare(&c)?;
    let d = &rows[3];
    assert!(d.cost.ledger.has("drawing"));
    assert_eq!(d.cost.ledger.proof.len(), 1);
    assert_eq!(d.cost.ledger.paid, 0);
    assert_eq!(d.cost.minutes, 90);
    assert_eq!(d.completion, "partial");
    let lower = Config { minutes: 89, ..c };
    let r = result(&lower)?;
    assert!(r.cost.ledger.proof.is_empty());
    assert_eq!(r.cost.ledger.paid, 0);
    Ok(())
}
#[test]
fn actual_empty_wallet_is_not_the_same_as_a_large_allowance() -> Result<()> {
    let tmp = Scratch::new()?;
    let c = Config {
        kopecks: 6_000_000,
        ..cfg("Съёмка: купить камеру; практика фотография", 55101)
    };
    let (mut s, mut p) = open(&c, &tmp.0.join("shock.db"))?;
    s.run_until(slot(s.world.start, 1).plus_minutes(-2))?;
    s.god(vec![1], vec![GodOp::Shock { percent: 100 }], "Контроль")?;
    assert!(s.world.residents[&1].cash_minor <= 0);
    p.tick(&mut s, &Goal::read(&c.text))?;
    let a = book(&c, &s)?;
    assert!(a.ledger.has("photo"));
    assert_eq!(a.ledger.paid, 0);
    Ok(())
}
#[test]
fn no_unsupported_output_and_no_free_trials() -> Result<()> {
    let c = Config::new("Проба: исследование дождя", 55106);
    for r in compare(&c)? {
        assert_eq!(r.cost.ledger.paid, 0);
        assert_ne!(r.completion, "full");
    }
    for goal in [
        "Анонс: вырастить звезду; анонс",
        "Сад: гонорар",
        "Сад: практика шитьё; практика sewing",
    ] {
        let r = result(&cfg(goal, 701200))?;
        assert_eq!(r.completion, "none");
        assert_eq!(r.cost.ledger.attempts, 0);
    }
    assert!(
        Config {
            commands: 11,
            ..c.clone()
        }
        .check()
        .is_err()
    );
    assert!(
        Config {
            minutes: -1,
            ..c.clone()
        }
        .check()
        .is_err()
    );
    assert!(Config { split: true, ..c }.check().is_err());
    Ok(())
}
#[test]
fn disabled_matches_an_unmodified_background_world() -> Result<()> {
    let c = Config {
        commands: 0,
        ..split()
    };
    let dir = Scratch::new()?;
    let path = dir.0.join("source.db");
    let control = engine::source(&path, c.seed, c.cash, c.compete)?;
    let mut s = engine::reopen(control, &path)?;
    for week in 1..=WEEKS {
        let t = slot(s.world.start, week);
        s.run_until(t.plus_minutes(-1))?;
        s.run_until(t)?;
    }
    s.run_until(s.world.start.plus_days(7 * WEEKS))?;
    let s = engine::reopen(s, &path)?;
    for r in compare(&c)? {
        assert_eq!(r.cost.ledger.attempts, 0);
        assert_eq!(r.cost.ledger.slots, 10);
        assert!(r.receipts.is_empty());
        assert_eq!(r.digest, format!("{:016x}", s.world.digest()));
    }
    Ok(())
}

#[derive(Clone, Copy, Debug)]
enum Cut {
    BeforeInsert,
    InsideCommit,
    LostReply,
}
fn pay_cut(c: &Config, week: i64, cut: Cut, expected: &Report) -> Result<()> {
    let dir = Scratch::new()?;
    let path = dir.0.join("cut.db");
    let (mut s, mut p) = open(c, &path)?;
    let g = Goal::read(&c.text);
    for _ in 1..week {
        p.tick(&mut s, &g)?;
    }
    p.issue(&mut s, &g)?;
    let row = p.pending.as_ref().unwrap().clone();
    assert!(matches!(
        row.choice,
        Some(P::Transfer { .. } | P::Buy { .. } | P::Initiative { .. })
    ));
    let before = book(c, &s)?;
    let digest = s.world.digest();
    if matches!(cut, Cut::LostReply) {
        s.replace_brain(engine::brain(row.choice));
        s.run_until(SimTime(row.at))?;
    } else {
        let guard = if matches!(cut, Cut::BeforeInsert) {
            format!(
                "BEFORE INSERT ON events WHEN NEW.t={} AND json_extract(NEW.payload,'$.intent')='55/решение'",
                row.at
            )
        } else {
            format!(
                "BEFORE UPDATE ON meta WHEN NEW.key='now' AND NEW.value='{}'",
                row.at
            )
        };
        Connection::open(&path)?.execute_batch(&format!(
            "CREATE TRIGGER cut {guard} BEGIN SELECT RAISE(ABORT,'lab70_cut'); END;"
        ))?;
        let e = p.settle(&mut s, &g).unwrap_err();
        assert!(format!("{e:#}").contains("lab70_cut"), "{e:#}");
    }
    drop(s);
    Connection::open(&path)?.execute_batch("DROP TRIGGER IF EXISTS cut;")?;
    let mut s = Sim::open_saved(&path, engine::pack()?, engine::brain(None))?;
    if !matches!(cut, Cut::LostReply) {
        assert_eq!(s.world.digest(), digest);
        assert_eq!(book(c, &s)?, before);
    }
    let other = Config {
        commands: c.commands - 1,
        ..c.clone()
    };
    assert!(Progress::resume(&mut s, &other, Mode::D).is_err());
    let _ = Progress::resume(&mut s, c, Mode::D)?;
    let after = book(c, &s)?;
    assert!(after.ledger.paid > before.ledger.paid);
    assert!(p.settle(&mut s, &g).is_err(), "obsolete caller");
    let log = s.store.load_events()?;
    let (t, ev) = log
        .iter()
        .find(|(at, ev)| {
            at.0 == row.at && matches!(ev,Event::ActionResolved{intent,..} if intent==MARK)
        })
        .unwrap();
    let err = s.store.append(*t, ev).unwrap_err();
    assert!(format!("{err:#}").contains("plan70:"));
    assert_eq!(s.store.load_events()?, log);
    let mut s = engine::reopen(s, &path)?;
    let p = Progress::resume(&mut s, c, Mode::D)?;
    assert_eq!(book(c, &s)?, after);
    assert_eq!(
        &run::finish(s, &path, p, &g)?,
        expected,
        "{cut:?} week {week}"
    );
    Ok(())
}
#[test]
fn interrupted_payments_resume_exactly_once_and_reject_reinsertion() -> Result<()> {
    for (c, week) in [
        (split(), 3),
        (split(), 4),
        (cfg(RIVER, 55101), 3),
        (
            Config {
                kopecks: 6_000_000,
                ..cfg(BUY, 55105)
            },
            1,
        ),
        (
            Config {
                kopecks: 100_000,
                ..cfg("Проба: исследование дождя", 55106)
            },
            3,
        ),
    ] {
        let expected = result(&c)?;
        for cut in [Cut::BeforeInsert, Cut::InsideCommit, Cut::LostReply] {
            pay_cut(&c, week, cut, &expected)?;
        }
    }
    Ok(())
}
#[test]
fn an_instalment_is_not_full_payment_and_receipts_cannot_swap_recipients() -> Result<()> {
    let c = split();
    let g = Goal::read(&c.text);
    let dir = Scratch::new()?;
    let (mut s, mut p) = open(&c, &dir.0.join("split.db"))?;
    for _ in 1..=3 {
        p.tick(&mut s, &g)?;
    }
    let first = book(&c, &s)?;
    assert_eq!(first.fee_paid, FIRST);
    assert_eq!(first.remaining_fee, FEE - FIRST);
    assert!(!first.ledger.has("fee"));
    p.tick(&mut s, &g)?;
    p.tick(&mut s, &g)?;
    let all = book(&c, &s)?;
    assert!(all.ledger.full(&g));
    assert_eq!(
        (all.fee_paid, all.ledger.fee_count, all.remaining_fee),
        (FEE, 2, 0)
    );
    let log = s.store.load_events()?;
    let ix = all.ledger.proof["fee"] - 1;
    for corrupt in 0..4 {
        let mut bad = log.clone();
        let Event::ActionResolved { actions, .. } = &mut bad[ix].1 else {
            unreachable!()
        };
        match corrupt {
            0 => actions[0].effects[1].0 = 4,
            1 => actions[0].effects[1].1 = Delta::Cash { amount: FEE },
            2 => {
                bad.remove(ix);
            }
            _ => bad.extend_from_slice(&log[ix - 1..=ix]),
        }
        assert!(account::read(&c, &g, &bad, &s.world).is_err());
    }
    Ok(())
}

// Review 1: a damaged pending row can describe a different valid transfer.
// A failed audit AFTER commit is too late.
#[test]
fn a_changed_pending_recipient_cannot_move_cash() -> Result<()> {
    let c = split();
    let dir = Scratch::new()?;
    let path = dir.0.join("pending.db");
    let (mut s, mut p) = open(&c, &path)?;
    let g = Goal::read(&c.text);
    p.tick(&mut s, &g)?;
    p.tick(&mut s, &g)?;
    p.issue(&mut s, &g)?;
    let intact = s.store.meta_get("lab70")?.unwrap();
    let before = s.store.load_events()?;
    let Some(P::Transfer { to, .. }) = &mut p.pending.as_mut().unwrap().choice else {
        panic!("expected fee")
    };
    assert_ne!(*to, 4);
    *to = 4;
    s.store.meta_set("lab70", &serde_json::to_string(&p)?)?;
    let mut s = engine::reopen(s, &path)?;
    assert!(Progress::resume(&mut s, &c, Mode::D).is_err());
    assert_eq!(
        before.len(),
        s.store.load_events()?.len(),
        "must reject BEFORE R6 commits"
    );
    assert_eq!(before, s.store.load_events()?);
    s.store.meta_set("lab70", &intact)?;
    let p = Progress::resume(&mut s, &c, Mode::D)?;
    assert_eq!(book(&c, &s)?.fee_paid, FIRST);
    assert_eq!(run::finish(s, &path, p, &g)?.completion, "full");
    Ok(())
}

// Deliberately insert a rejected peer retry in a detached journal projection.
// This is not a newly simulated response or a real world mutation.
#[test]
fn denied_peer_step_is_an_attempt_but_not_a_contribution() -> Result<()> {
    let c = cfg(RIVER, 55101);
    let dir = Scratch::new()?;
    let (mut s, mut p) = open(&c, &dir.0.join("peer.db"))?;
    let g = Goal::read(&c.text);
    p.tick(&mut s, &g)?;
    p.tick(&mut s, &g)?;
    let baseline = book(&c, &s)?;
    let mut log = s.store.load_events()?;
    let (i, at, refused) = log
        .iter()
        .enumerate()
        .find_map(|(i, (at, ev))| {
            let Event::ActionResolved {
                id,
                intent,
                actions,
            } = ev
            else {
                return None;
            };
            if *id == 1 || !matches!(actions.first()?.primitive, P::ProjectReply { .. }) {
                return None;
            }
            let failed = aiworld_core::model::ResolvedAction::new(actions[0].primitive.clone());
            Some((
                i,
                *at,
                Event::ActionResolved {
                    id: *id,
                    intent: intent.clone(),
                    actions: vec![failed],
                },
            ))
        })
        .unwrap();
    log.insert(i, (at, refused));
    let observed = account::read(&c, &g, &log, &s.world)?;
    assert_eq!(observed.minutes, baseline.minutes);
    assert_eq!(
        observed.ledger.proof.keys().collect::<Vec<_>>(),
        baseline.ledger.proof.keys().collect::<Vec<_>>()
    );
    assert_eq!(observed.peer_commands, baseline.peer_commands + 1);
    Ok(())
}

#[test]
fn terminal_world_keeps_receipts_but_never_invents_weekly_decisions() -> Result<()> {
    let c = Config {
        compete: true,
        ..cfg(
            "Дневной распорядок: практика планирование; практика восстановление",
            707008,
        )
    };
    for r in compare(&c)? {
        let (_, at, event) = r.terminal.unwrap();
        assert!(matches!(event, Event::Died { id: 1, .. }));
        assert_eq!(at, 31 * 1440);
        assert_eq!(r.trace.len(), 10);
        assert_eq!(r.cost.ledger.slots, 4);
        assert!(
            r.trace
                .iter()
                .skip(4)
                .all(|t| t.choice.is_none() && t.at > at)
        );
        if r.mode != Mode::A {
            assert!(r.cost.ledger.has("planning") && r.cost.ledger.has("recovery"));
            assert_eq!(r.completion, "full");
        }
    }
    Ok(())
}
