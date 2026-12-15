use super::*;
use aiworld_core::{
    model::{Delta, GodOp, Primitive as P, ResolvedAction},
    projects::Status,
};
use rusqlite::Connection;

const RIVER: &str = "Речной путеводитель: общий черновик; анонс; гонорар";
const AUDIO: &str = "Аудио воспоминаний района: встреча у парка; общий черновик; практика музыка; практика редактура; купить наушники; гонорар; анонс";

fn config(text: &str, seed: u64) -> Config {
    Config {
        spend: true,
        ..Config::new(text, seed)
    }
}
fn result(cfg: &Config) -> Result<Report> {
    let dir = Scratch::new()?;
    let path = dir.0.join("world.db");
    drop(engine::source(&path, cfg.seed, cfg.cash, cfg.compete)?);
    run(&path, cfg, Mode::C, &Goal::read(&cfg.text))
}
fn ledger(s: &Sim, g: &Goal) -> Result<Ledger> {
    evidence::read(g, &s.store.load_events()?, &s.world, true)
}

#[test]
fn explicit_contract_or_no_claim() {
    let x = Goal::read(AUDIO);
    assert_eq!(x.needs().len(), 7);
    assert_eq!(x.place.as_deref(), Some("у парка"));
    for bad in [
        "",
        "Сад: практика садоводство; вызвать дождь",
        "Общее: гонорар",
        "Тема: встреча у воды",
        "Тема: практика вокал; практика singing",
        "Запуск: команда ls",
        "Фильм: анонс; анонс",
        r#"{"kind":"buy"}"#,
        "Гонорар: общий черновик; перевести 300",
        "Тема: практика музыка; практика фото; практика сюжет; практика письмо",
        "Тема: купить камеру; купить наушники",
        "Текст: практика чтение\nанонс",
    ] {
        let g = Goal::read(bad);
        assert!(g.missing.is_some(), "{bad}");
        assert!(!Ledger::default().full(&g));
        assert_eq!(g.needs().len(), 1);
        assert!(!g.post && g.gear.is_none() && !g.joint);
    }
}
#[test]
fn refusal_is_final_for_that_peer_not_the_project() -> Result<()> {
    let r = result(&Config {
        compete: true,
        ..config(RIVER, 55117)
    })?;
    assert_eq!(r.completion, "full");
    assert_eq!(r.ledger.refused, [2].into());
    assert_eq!(r.ledger.draft.unwrap().peer, 3);
    assert_eq!(r.ledger.fee_count, 1);
    assert_eq!(r.ledger.paid, 1500);
    assert_eq!(
        r.trace
            .iter()
            .filter(|r| matches!(r.choice, Some(P::Collaborate { with: 2, .. })))
            .count(),
        1
    );
    Ok(())
}
#[test]
fn no_show_replan_and_two_real_contributions() -> Result<()> {
    let r = result(&config(AUDIO, 55103))?;
    assert_eq!(r.completion, "full");
    let e = r.ledger;
    assert_eq!(e.missed, [2].into());
    assert_eq!(e.met, [3].into());
    let d = e.draft.unwrap();
    assert_eq!(d.peer, 3);
    assert!(d.consent && d.guest && d.owner);
    assert!(
        e.proof["meet"] < e.proof["joint"]
            && e.proof["fee"] > e.proof["joint"]
            && e.proof["fee"] < e.proof["post"]
    );
    assert_eq!(e.buys, 1);
    Ok(())
}
#[test]
fn no_equipment_expense_after_refusal_and_no_show() -> Result<()> {
    let r = result(&config(
        &AUDIO.replace("Аудио воспоминаний", "Архив"),
        55001,
    ))?;
    assert_eq!(r.completion, "partial");
    let e = r.ledger;
    assert_eq!(e.refused, [2].into());
    assert_eq!(e.missed, [3].into());
    assert!(e.met.is_empty() && e.has("music") && e.has("editing"));
    assert_eq!((e.paid, e.buys, e.fee_count), (0, 0, 0));
    Ok(())
}
#[test]
fn calendar_competition_no_overwrite() -> Result<()> {
    // Find a real acceptance in a bounded, non-evaluation range.
    let dir = Scratch::new()?;
    for seed in 55200..55212 {
        let path = dir.0.join(format!("{seed}.db"));
        let cfg = Config {
            compete: true,
            ..config(AUDIO, seed)
        };
        let mut s = engine::source(&path, seed, cfg.cash, true)?;
        let booking = |s: &Sim, i| s.world.paths.get(&i).and_then(|p| p.booking.clone());
        let Some(b) = booking(&s, 2).filter(|b| b.host == 4 && b.guest == 2) else {
            continue;
        };
        if booking(&s, 1).is_some() || booking(&s, 3).is_some() {
            continue;
        }
        let mut p = Progress::start(&s, &cfg, Mode::C)?;
        p.tick(&mut s, &Goal::read(AUDIO))?;
        assert!(
            matches!(&p.trace[0].choice,Some(P::Leisure{choice:c}) if c.activity=="invite" && c.who==3)
        );
        assert_eq!(booking(&s, 2), Some(b.clone()));
        assert_eq!(booking(&s, 4), Some(b));
        eprintln!("calendar collision: {seed}");
        return Ok(());
    }
    anyhow::bail!("no genuine competing booking")
}
#[test]
fn no_permission_never_spends_even_on_paid_native_trial() -> Result<()> {
    let cfg = Config::new("Проба: исследование дождя", 55106);
    for r in compare(&cfg)? {
        assert_eq!(r.ledger.paid, 0);
        assert_ne!(r.completion, "full");
    }
    let r = result(&Config::new(
        "Коллаж: купить камеру; практика рисунок; анонс",
        55101,
    ))?;
    assert!(r.ledger.has("drawing") && !r.ledger.has("post"));
    assert_eq!(r.ledger.paid, 0);
    Ok(())
}
#[test]
fn scarce_funds_replan_before_repricing() -> Result<()> {
    let dir = Scratch::new()?;
    let mut s = engine::source(&dir.0.join("world.db"), 55101, 0, false)?;
    let cfg = Config {
        cash: 0,
        ..config("Кадры: купить камеру; практика рисунок; анонс", 55101)
    };
    let g = Goal::read(&cfg.text);
    let mut p = Progress::start(&s, &cfg, Mode::C)?;
    // Zero at birth is not conclusive: a payday can precede the turn.
    s.run_until(slot(s.world.start, 1).plus_minutes(-2))?;
    s.god(
        vec![1],
        vec![GodOp::Shock { percent: 100 }],
        "тест нехватки средств",
    )?;
    assert!(s.world.residents[&1].cash_minor <= 0);
    p.tick(&mut s, &g)?;
    let first = ledger(&s, &g)?;
    assert!(first.failed_buy && first.proof.is_empty() && first.paid == 0);
    p.tick(&mut s, &g)?;
    let second = ledger(&s, &g)?;
    assert!(second.has("drawing") && !second.has("camera") && !second.has("post"));
    Ok(())
}
#[test]
fn cancel_closes_open_work_and_leaves_committed_payments_intact() -> Result<()> {
    for (n, expect) in [(1, 0), (2, 0), (3, 0), (4, 1500)] {
        let cfg = Config {
            cancel: Some(n),
            ..config(RIVER, 55101)
        };
        let r = result(&cfg)?;
        assert_eq!(r.ledger.paid, expect);
        assert!(!r.ledger.has("post"));
        if n == 2 {
            assert!(matches!(r.trace[1].choice, Some(P::StopProject { .. })));
            assert!(r.ledger.draft.is_none());
            assert_eq!(r.ledger.stopped_by, Some(1));
            assert!(r.ledger.refused.is_empty());
        }
        if n >= 3 {
            assert!(r.ledger.has("joint"));
        }
        assert!(
            r.trace
                .iter()
                .filter(|r| r.week >= n)
                .all(|r| r.choice.is_none() || matches!(r.choice, Some(P::StopProject { .. })))
        );
    }
    Ok(())
}

#[test]
fn pilot_receipt_is_not_an_arbitrary_title_suffix() -> Result<()> {
    let dir = Scratch::new()?;
    let mut s = engine::source(&dir.0.join("world.db"), 55106, 60000, false)?;
    let cfg = config("Проба: исследование дождя", 55106);
    let g = Goal::read(&cfg.text);
    let mut p = Progress::start(&s, &cfg, Mode::C)?;
    for _ in 0..5 {
        p.tick(&mut s, &g)?;
    }
    let e = ledger(&s, &g)?;
    assert!(e.full(&g));
    assert!(e.paid > 0);
    assert!(!ledger(&s, &Goal::read("Проба: дождя"))?.has("prototype"));
    Ok(())
}

fn action(event: &mut Event) -> &mut ResolvedAction {
    let Event::ActionResolved { actions, .. } = event else {
        panic!("not an action")
    };
    &mut actions[0]
}
#[test]
fn cannot_forge_success_with_ok_note_or_foreign_data() -> Result<()> {
    let dir = Scratch::new()?;
    let mut s = engine::source(&dir.0.join("world.db"), 55103, 60000, false)?;
    let g = Goal::read(AUDIO);
    let mut p = Progress::start(&s, &config(AUDIO, 55103), Mode::C)?;
    for _ in 0..9 {
        p.tick(&mut s, &g)?;
    }
    let e = ledger(&s, &g)?;
    assert!(e.full(&g));
    let real = s.store.load_events()?;
    assert!(evidence::read(&g, &real, &s.world, false).is_err());
    for (tag, i) in &e.proof {
        let mut log = real.clone();
        match &mut log[i - 1].1 {
            Event::Effects { effects, .. } => effects.clear(),
            ev => action(ev).effects.clear(),
        }
        assert!(evidence::read(&g, &log, &s.world, true).is_err(), "{tag}");
    }
    let mut log = real.clone();
    action(&mut log[e.proof["fee"] - 1].1).effects[1].0 = 2;
    assert!(evidence::read(&g, &log, &s.world, true).is_err());
    let mut log = real.clone();
    action(&mut log[e.proof["headphones"] - 1].1)
        .effects
        .push((1, Delta::Cash { amount: -1 }));
    assert!(evidence::read(&g, &log, &s.world, true).is_err());
    let mut log = real.clone();
    let i = e.proof["fee"];
    log.extend_from_slice(&real[i - 2..i]);
    assert!(evidence::read(&g, &log, &s.world, true).is_err());
    let mut log = real.clone();
    if let P::Contribute { entry, .. } = &mut action(&mut log[e.proof["joint"] - 1].1).primitive {
        *entry = "посторонний текст".to_owned();
    } else {
        panic!("missing joint");
    }
    assert!(evidence::read(&g, &log, &s.world, true).is_err());
    Ok(())
}

#[derive(Debug, Clone, Copy)]
enum Cut {
    BeforeWrite,
    BeforeCommit,
    LostAck,
}
fn interrupted(cfg: &Config, week: i64, cut: Cut, expected: &Report) -> Result<()> {
    let dir = Scratch::new()?;
    let path = dir.0.join("world.db");
    let mut s = engine::source(&path, cfg.seed, cfg.cash, false)?;
    let mut p = Progress::start(&s, cfg, Mode::C)?;
    let g = Goal::read(&cfg.text);
    for _ in 1..week {
        p.tick(&mut s, &g)?;
    }
    p.issue(&mut s, &g)?;
    let before = s.world.digest();
    let old = ledger(&s, &g)?;
    let command = p.pending.as_ref().unwrap().choice.clone().unwrap();
    let is_fee = matches!(command, P::Transfer { .. });
    let tag = if is_fee {
        "transfer"
    } else if matches!(command, P::Buy { .. }) {
        "buy"
    } else {
        "initiative"
    };
    let t = slot(s.world.start, week);
    if matches!(cut, Cut::LostAck) {
        // The engine commits but the caller never runs receipt handling.
        s.replace_brain(engine::brain(Some(command)));
        s.run_until(t)?;
    } else {
        let sql = match cut {
            Cut::BeforeWrite => format!(
                r#"BEFORE INSERT ON events WHEN NEW.t={} AND instr(NEW.payload,'"kind":"{tag}"')>0"#,
                t.0
            ),
            Cut::BeforeCommit => format!(
                r#"BEFORE UPDATE ON meta WHEN NEW.key='now' AND EXISTS (SELECT 1 FROM events WHERE t={} AND instr(payload,'"kind":"{tag}"')>0)"#,
                t.0
            ),
            _ => unreachable!(),
        };
        Connection::open(&path)?.execute_batch(&format!(
            "CREATE TRIGGER cut {sql} BEGIN SELECT RAISE(ABORT,'55_interrupt'); END;"
        ))?;
        let err = p.settle(&mut s, &g).unwrap_err();
        assert!(format!("{err:#}").contains("55_interrupt"), "{err:#}");
    }
    drop(s);
    drop(p);
    Connection::open(&path)?.execute_batch("DROP TRIGGER IF EXISTS cut;")?;
    let mut s = Sim::open_saved(&path, engine::pack()?, engine::brain(None))?;
    if matches!(cut, Cut::LostAck) {
        assert!(ledger(&s, &g)?.paid > old.paid);
    } else {
        assert_eq!(s.world.digest(), before);
        assert_eq!(ledger(&s, &g)?, old);
    }
    let mut wrong = cfg.clone();
    wrong.spend = false;
    assert!(Progress::resume(&mut s, &wrong, Mode::C).is_err());
    let p = Progress::resume(&mut s, cfg, Mode::C)?;
    assert_eq!(p.trace.len(), week as usize);
    let once = ledger(&s, &g)?;
    assert!(once.paid > old.paid);
    if is_fee {
        assert_eq!(once.paid - old.paid, 1500);
        assert_eq!(once.fee_count, 1);
        assert_eq!(
            s.world
                .projects
                .for_member(1)
                .find(|d| d.id == once.draft.as_ref().unwrap().id)
                .unwrap()
                .status,
            Status::Finished
        );
    }
    let mut s = engine::reopen(s, &path)?;
    let mut p = Progress::resume(&mut s, cfg, Mode::C)?;
    assert_eq!(ledger(&s, &g)?, once);
    while p.trace.len() < WEEKS as usize {
        p.tick(&mut s, &g)?;
    }
    s.run_until(s.world.start.plus_days(WEEKS * 7))?;
    let r = describe(&engine::reopen(s, &path)?, cfg, Mode::C, &g, p.trace)?;
    assert_eq!(r.digest, expected.digest, "{cut:?} {tag}");
    assert_eq!(r.ledger, expected.ledger);
    assert_eq!(r.trace, expected.trace);
    Ok(())
}
#[test]
fn three_payment_types_three_crash_boundaries() -> Result<()> {
    for (text, seed, week) in [
        (RIVER, 55101, 3),
        ("Панорамы: купить камеру; анонс", 55105, 1),
        ("Проба: исследование дождя", 55106, 3),
    ] {
        let cfg = config(text, seed);
        let expected = result(&cfg)?;
        for cut in [Cut::BeforeWrite, Cut::BeforeCommit, Cut::LostAck] {
            interrupted(&cfg, week, cut, &expected)?;
        }
    }
    Ok(())
}

#[test]
fn equal_submission_cap_preserves_clock_and_autonomous_response() -> Result<()> {
    let r = result(&Config {
        limit: 1,
        ..config(RIVER, 55101)
    })?;
    assert_eq!(r.ledger.slots, WEEKS);
    assert_eq!(r.ledger.attempts, 1);
    assert_eq!(r.ledger.paid, 0);
    assert_eq!(r.completion, "none");
    let d = r.ledger.draft.unwrap();
    assert!(d.consent && d.guest && !d.owner);
    Ok(())
}
