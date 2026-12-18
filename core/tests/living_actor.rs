//! Public command boundary: only a live resident can originate a new action.
//! Synthetic worlds, local MockMind; never open a player's save.
use aiworld_core::{
    events::Event,
    judge::Judge,
    life::Choice,
    mind::{Brain, CacheMode, DecisionContext},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

struct Db(PathBuf);
impl Db {
    fn new(label: &str) -> Self {
        let d = std::env::temp_dir().join(format!("aiworld-237-{}-{label}", std::process::id()));
        std::fs::create_dir(&d).unwrap();
        Self(d.join("synthetic.sqlite"))
    }
    fn start(&self) -> Sim {
        let mut s = Sim::create(&self.0, pack(), 20, 8, brain()).unwrap();
        s.god(
            vec![1, 2],
            vec![GodOp::SetAge { years: 30 }, GodOp::SetCash { uah: 1000. }],
            "fixture",
        )
        .unwrap();
        s
    }
    fn reopen(&self) -> Sim {
        Sim::open_saved(&self.0, pack(), brain()).unwrap()
    }
}
impl Drop for Db {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(self.0.parent().unwrap());
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn kill(s: &mut Sim) {
    s.god(vec![1], vec![GodOp::Kill], "synthetic death")
        .unwrap();
    assert!(!s.world.residents[&1].alive);
}
fn msg() -> Primitive {
    Primitive::Message {
        to: 2,
        text: "bench216 synthetic boundary".into(),
    }
}
fn transfer() -> Primitive {
    Primitive::Transfer {
        to: 2,
        amount_minor: 12345,
    }
}
fn choice() -> Choice {
    Choice {
        activity: "message".into(),
        who: 2,
        text: "synthetic turn".into(),
        ..Default::default()
    }
}
fn events(s: &Sim) -> Vec<(aiworld_core::time::SimTime, Event)> {
    s.store.load_events().unwrap()
}
fn observables(s: &Sim) -> Value {
    let (a, b) = (&s.world.residents[&1], &s.world.residents[&2]);
    let log = events(s);
    let minutes: i64 = log
        .iter()
        .filter_map(|(_, e)| {
            if let Event::ActionResolved { id: 1, actions, .. } = e {
                Some(actions.iter().map(|a| a.minutes).sum::<i64>())
            } else {
                None
            }
        })
        .sum();
    json!({"now":s.world.now.0, "prices":s.world.price_level, "world":s.world.digest(), "events":log.len(),
        "actor_minutes":minutes, "cash":[a.cash_minor,b.cash_minor], "sent":a.life.messages_sent,
        "received":b.life.messages_received, "inbox":b.inbox, "wake":b.wake_at, "calls":s.store.llm_call_count().unwrap()})
}

#[test]
fn dead_actor_cannot_message_transfer_or_start_a_model_call_even_after_reload() {
    let db = Db::new("reject");
    let mut s = db.start();
    kill(&mut s);
    let saved = observables(&s);
    for reopen in [false, true] {
        if reopen {
            drop(s);
            s = db.reopen();
            assert_eq!(observables(&s), saved);
        }
        for plans in [
            vec![msg()],
            vec![transfer()],
            vec![],
            vec![msg(), transfer()],
        ] {
            let t = s.world.now.plus_days(730); // prevent even transient price/view changes
            let result = s.act_now(1, "new decision", plans, t);
            assert!(
                result.is_err(),
                "unexpectedly accepted {result:?}; after={}",
                observables(&s)
            );
            assert_eq!(result.unwrap_err().to_string(), "Resident 1 is dead");
            assert_eq!(observables(&s), saved);
        }
    }
}

#[test]
fn dead_actor_does_not_move_existing_cash() {
    let db = Db::new("payment");
    let mut s = db.start();
    kill(&mut s);
    let before = observables(&s);
    let t = s.world.now;
    let result = s.act_now(1, "existing money", vec![transfer()], t);
    assert!(
        result.is_err(),
        "post-death payment accepted: before={before}; after={}",
        observables(&s)
    );
    assert_eq!(before, observables(&s));
}

#[test]
fn unknown_actor_is_an_error_not_a_panic_or_a_dead_recipient() {
    let db = Db::new("unknown");
    let mut s = db.start();
    let before = observables(&s);
    assert_eq!(
        s.act_now(99, "unknown actor", vec![msg()], s.world.now)
            .unwrap_err()
            .to_string(),
        "Unknown resident 99"
    );
    assert_eq!(before, observables(&s));
    // A living actor addressing someone who died still gets the original judged refusal.
    s.god(vec![2], vec![GodOp::Kill], "recipient died").unwrap();
    let before = observables(&s);
    let a = s
        .act_now(1, "no recipient", vec![msg()], s.world.now)
        .unwrap();
    assert!(!a[0].ok);
    assert!(a[0].note.contains("no such person"));
    assert_eq!(a[0].minutes, 0);
    assert_eq!(s.world.residents[&2].life.messages_received, 0);
    assert_eq!(
        events(&s).len() as u64,
        before["events"].as_u64().unwrap() + 1
    );
}

#[test]
fn judge_rechecks_a_reply_prepared_while_alive_against_current_actor() {
    let db = Db::new("judge");
    let mut s = db.start();
    let mind = brain();
    let stale = DecisionContext::default(); // already prepared plan/response; no model credentials
    let judge = Judge {
        pack: &s.pack,
        brain: &mind,
        store: &s.store,
    };
    let p = vec![transfer()];
    assert!(
        judge
            .resolve(&s.world, 1, "prepared", &p, s.world.now, &stale)
            .unwrap()[0]
            .ok
    );
    kill(&mut s);
    let snapshot = observables(&s);
    let judge = Judge {
        pack: &s.pack,
        brain: &mind,
        store: &s.store,
    };
    for (who, err) in [(1, "Resident 1 is dead"), (99, "Unknown resident 99")] {
        assert_eq!(
            judge
                .resolve(&s.world, who, "prepared", &p, s.world.now, &stale)
                .unwrap_err()
                .to_string(),
            err
        );
        assert_eq!(observables(&s), snapshot);
    }
}

#[test]
fn queued_deadline_message_wake_and_player_turn_do_not_run_after_death() {
    for (label, reopen) in [("queued", false), ("rebuilt", true)] {
        let db = Db::new(label);
        let mut s = db.start();
        let t = s.world.now;
        let p = Primitive::Plan {
            goal: "synthetic obligation".into(),
            next: "check in".into(),
            days: 1,
            to: None,
        };
        assert!(s.act_now(1, "plan", vec![p], t).unwrap()[0].ok);
        assert!(
            s.act_now(
                2,
                "wake",
                vec![Primitive::Message {
                    to: 1,
                    text: "wake fixture".into()
                }],
                t
            )
            .unwrap()[0]
                .ok
        );
        assert!(s.world.residents[&1].wake_at.is_some());
        s.set_turn(1, Some(choice())).unwrap();
        kill(&mut s);
        let cut = events(&s).len();
        if reopen {
            drop(s);
            s = db.reopen();
        }
        assert!(s.set_turn(1, Some(choice())).is_err());
        s.run_until(t.plus_days(8)).unwrap();
        assert!(!events(&s)[cut..].iter().any(|(_, e)| matches!(
            e,
            Event::ActionResolved { id: 1, .. } | Event::Reflected { id: 1, .. }
        )));
        assert!(
            !s.world.residents[&2]
                .inbox
                .iter()
                .any(|m| m.text == "synthetic turn")
        );
    }
}

#[test]
fn living_actor_still_messages_and_pays_before_death_and_after_revival() {
    let db = Db::new("living");
    let mut s = db.start();
    let t = s.world.now;
    let cash = |s: &Sim| {
        (
            s.world.residents[&1].cash_minor,
            s.world.residents[&2].cash_minor,
        )
    };
    let before = cash(&s);
    let c = events(&s).len();
    let a = s.act_now(1, "message", vec![msg()], t).unwrap();
    assert!(a[0].ok);
    assert_eq!(a[0].minutes, 3);
    assert_eq!(s.world.residents[&2].life.messages_received, 1);
    let a = s.act_now(1, "payment", vec![transfer()], t).unwrap();
    assert!(a[0].ok);
    assert_eq!(a[0].minutes, 10);
    assert_eq!(cash(&s), (before.0 - 12345, before.1 + 12345));
    assert_eq!(events(&s).len(), c + 2);
    kill(&mut s);
    s.god(vec![1], vec![GodOp::Revive], "synthetic revival")
        .unwrap();
    assert!(
        s.act_now(1, "new post-revival decision", vec![transfer()], t)
            .unwrap()[0]
            .ok
    );
    assert_eq!(cash(&s), (before.0 - 24690, before.1 + 24690));
}

#[test]
fn historical_action_after_death_is_read_without_reauthorizing_or_rewriting_it() {
    let db = Db::new("history");
    let mut s = db.start();
    kill(&mut s);
    let t = s.world.now;
    // Actual non-private ActionResolved payload from the original 216/08.4 reproducer.
    let event: Event = serde_json::from_str(include_str!(
        "../../lab/mind-first-run/243/fixtures/legacy_event.json"
    ))
    .unwrap();
    let seq = s.store.append(t, &event).unwrap();
    drop(s);
    for saved in [false, true] {
        let s = if saved {
            db.reopen()
        } else {
            Sim::open(&db.0, pack(), brain()).unwrap()
        };
        let log = events(&s);
        assert_eq!(seq as usize, log.len());
        assert_eq!(
            serde_json::to_value(&log.last().unwrap().1).unwrap(),
            serde_json::to_value(&event).unwrap()
        );
        assert!(!s.world.residents[&1].alive);
        assert_eq!(s.world.residents[&2].life.messages_received, 1);
        assert_eq!(
            s.world.residents[&2].inbox.last().unwrap().text,
            "bench216 synthetic boundary"
        );
    }
}
