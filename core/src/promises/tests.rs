//! Controlled checks only. The independent cohort never calls these helpers.
use super::*;
use crate::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};

fn mind() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn pack() -> Pack {
    let mut p =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    p.start_cities.clear();
    p
}

struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

struct Trial {
    s: Sim,
    brain: Brain,
    tmp: Temp,
}

impl Trial {
    fn new() -> Self {
        static SERIAL: AtomicU32 = AtomicU32::new(0);
        let dir = std::env::temp_dir().join(format!(
            "promises-{}-{}",
            std::process::id(),
            SERIAL.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        let tmp = Temp(dir);
        let mut s = Sim::create(&tmp.0.join("world.db"), pack(), 65001, 8, mind()).unwrap();
        s.god(
            vec![1, 2, 3],
            vec![
                GodOp::SetAge { years: 30 },
                GodOp::Meeting {
                    text: "Знакомы".into(),
                },
            ],
            "Стенд",
        )
        .unwrap();
        let mut t = Self {
            s,
            brain: mind(),
            tmp,
        };
        t.advance(600);
        t
    }

    fn advance(&mut self, minutes: i64) {
        self.s.world.now = self.s.world.now.plus_minutes(minutes);
        self.s
            .store
            .meta_set("now", &self.s.world.now.0.to_string())
            .unwrap();
    }

    fn reopen(&mut self) {
        let fresh = Sim::open_saved(&self.tmp.0.join("world.db"), pack(), mind()).unwrap();
        assert_eq!(fresh.world.digest(), self.s.world.digest());
        assert_eq!(fresh.world.promises, self.s.world.promises);
        assert_eq!(fresh.promise_mode, Mode::Off);
        self.s = fresh;
    }

    fn decide(&self, actor: u32, r: Receipt, mode: Mode) -> Option<ResolvedAction> {
        let judge = Judge {
            store: &self.s.store,
            pack: &self.s.pack,
            brain: &self.brain,
        };
        r.resolve(&judge, &self.s.world, actor, self.s.world.now, mode)
    }

    fn apply(&mut self, actor: u32, a: ResolvedAction) {
        let ev = Event::ActionResolved {
            id: actor,
            intent: "Стенд".into(),
            actions: vec![a],
        };
        let at = self.s.world.now;
        self.s.store.append(at, &ev).unwrap();
        self.s.world.apply(at, &ev);
    }

    fn send(&mut self, actor: u32, r: Receipt) {
        let action = self.decide(actor, r, Mode::Scoped).unwrap();
        assert!(action.ok, "{}", action.note);
        self.apply(actor, action);
    }

    fn invite(&mut self) -> Receipt {
        let r = Receipt::invite(&self.s.world, 1, 2, self.s.world.now).unwrap();
        self.send(1, r);
        r
    }

    fn raw(&mut self, actor: u32, text: &str) -> ResolvedAction {
        self.s
            .act_now(
                actor,
                "Обычная реплика",
                vec![Primitive::Message {
                    to: 1,
                    text: text.into(),
                }],
                self.s.world.now,
            )
            .unwrap()
            .remove(0)
    }

    fn choice(&self, actor: u32) -> Option<Receipt> {
        self.s
            .world
            .promises
            .choose(&self.s.world, actor, self.s.world.now)
    }
}

#[test]
fn old_messages_are_not_permission_even_when_they_match_verbatim() {
    let mut t = Trial::new();
    let req = t.invite();
    t.advance(45);
    let fake = t.raw(3, "Встреча 1.0: буду");
    assert!(fake.ok);
    let value = serde_json::to_value(&fake).unwrap();
    assert!(value.get("promise").is_none());
    assert_eq!(
        serde_json::from_value::<ResolvedAction>(value).unwrap(),
        fake
    );
    assert!(t.raw(2, "Встреча 1.0: буду").ok);
    assert_eq!(t.choice(1), None);
    assert_eq!(t.choice(3), None);
    assert!(t.decide(3, req.with(Kind::Yes), Mode::Scoped).is_none());
    t.reopen();
    assert_eq!(t.choice(1), None);
    assert!(t.s.world.paths[&1].booking.is_none());
}

#[test]
fn change_of_date_requires_new_consent_but_not_different_wording() {
    let mut t = Trial::new();
    let first = t.invite();
    t.advance(40);
    t.send(2, first.with(Kind::Later));
    assert!(t.s.world.paths[&1].booking.is_none());
    let renewed = t.choice(1).unwrap();
    assert_eq!(renewed.kind, Kind::Renew);
    assert_eq!(renewed.version, 1);
    assert_eq!(renewed.when, first.when.plus_days(2));
    t.send(1, renewed);
    t.advance(70);
    assert!(t.raw(2, "Встреча 1.0: буду").ok);
    assert!(t.decide(2, first.with(Kind::Yes), Mode::Scoped).is_none());
    let yes = renewed.with(Kind::Yes);
    let blocked = t.decide(2, yes, Mode::Strict).unwrap();
    assert!(!blocked.ok && blocked.note.contains("same") && blocked.effects.is_empty());
    assert!(!t.raw(2, "Встреча 1.1: буду").ok);
    t.send(2, yes);
    assert!(t.decide(2, yes, Mode::Scoped).is_none());
    let w = &t.s.world;
    let b = w.paths[&1].booking.as_ref().unwrap();
    assert_eq!(b.when, renewed.when);
    assert_eq!(Some(b), w.paths[&2].booking.as_ref());
    t.reopen();
    assert_eq!(t.choice(1), Some(renewed.with(Kind::Confirm)));
    t.send(1, renewed.with(Kind::Confirm));
    assert!(t.decide(2, yes, Mode::Scoped).is_none());
}

#[test]
fn two_similar_meetings_are_not_interchangeable() {
    let mut t = Trial::new();
    let a = t.invite();
    t.advance(MIN_PER_DAY);
    let b = t.invite();
    assert_ne!(a.plan, b.plan);
    t.send(2, b.with(Kind::No));
    t.send(2, a.with(Kind::Yes));
    t.reopen();
    assert_eq!(t.s.world.paths[&1].booking.as_ref().unwrap().when, a.when);
    assert!(t.decide(1, b.with(Kind::Confirm), Mode::Scoped).is_none());
    t.send(1, b.with(Kind::Respect));
    assert_eq!(t.choice(1), Some(a.with(Kind::Confirm)));
}

#[test]
fn denial_before_restart_cannot_be_overridden_or_retried() {
    let mut t = Trial::new();
    let r = t.invite();
    t.advance(90);
    t.send(2, r.with(Kind::No));
    t.reopen();
    assert!(t.decide(2, r.with(Kind::Yes), Mode::Scoped).is_none());
    assert_eq!(t.choice(1), Some(r.with(Kind::Respect)));
    assert!(t.decide(1, r.with(Kind::Respect), Mode::Off).is_none());
    t.send(1, r.with(Kind::Respect));
    t.reopen();
    assert!(t.s.world.agendas[&1].active.is_empty());
    assert!(t.s.world.paths[&1].booking.is_none());
    assert!(t.decide(1, r.with(Kind::Respect), Mode::Scoped).is_none());
}

#[test]
fn no_action_before_delivery_and_no_booking_from_silence() {
    let mut t = Trial::new();
    let r = t.invite();
    let w = &t.s.world;
    let before = w.now.plus_minutes(-1);
    assert!(w.promises.choose(w, 2, before).is_none());
    t.advance(2 * MIN_PER_DAY);
    assert!(t.decide(2, r.with(Kind::Yes), Mode::Scoped).is_none());
    assert_eq!(t.choice(1), Some(r.with(Kind::Expire)));
    t.send(1, r.with(Kind::Expire));
    t.reopen();
    assert!(t.s.world.paths[&1].booking.is_none());
    assert!(t.choice(2).is_none());
}

#[test]
fn no_double_booking_or_automatic_counteroffer() {
    let mut t = Trial::new();
    let a = t.invite();
    let b = Receipt::invite(&t.s.world, 3, 2, t.s.world.now).unwrap();
    t.send(3, b);
    t.advance(30);
    t.send(2, a.with(Kind::Yes));
    assert_eq!(t.choice(2), Some(b.with(Kind::No)));
    let conflict = t.decide(2, b.with(Kind::Yes), Mode::Scoped).unwrap();
    assert!(!conflict.ok && conflict.effects.is_empty());
    t.send(2, b.with(Kind::No));
    assert_eq!(t.s.world.paths[&2].booking.as_ref().unwrap().host, 1);
    assert!(t.s.world.paths[&3].booking.is_none());
}

#[test]
fn a_new_key_does_not_bypass_daily_quota() {
    let mut t = Trial::new();
    let r = t.invite();
    t.advance(60);
    t.s.pack.social.max_messages_per_day = 0;
    let a = t.decide(2, r.with(Kind::Yes), Mode::Scoped).unwrap();
    assert!(!a.ok && a.effects.is_empty() && a.note.contains("too many"));
    t.apply(2, a);
    assert!(t.s.world.paths[&1].booking.is_none());
    assert!(t.choice(1).is_none());
}
