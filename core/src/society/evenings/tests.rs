use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
};
use Action::*;
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};

const SCHEDULE: &str = "03 18:00;12 19:30;24 20:00";
const OFFER: Action = Commission {
    plan: 1,
    to: 6,
    fee: 300,
    days: 5,
};
const YES: Action = Vote {
    group: 1,
    yes: true,
};
const NO: Action = Vote {
    group: 1,
    yes: false,
};
const PUBLISH: Action = Publish { group: 1 };
const NEED: Action = EveningNeed { group: 1 };
const SESSION: Action = EveningSession { plan: 1 };
const PAY: Action = Pay { deal: 1 };

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}

struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}
struct Case {
    s: Sim,
    db: Scratch,
}
impl Case {
    fn new(n: u32) -> Self {
        static NEXT: AtomicU32 = AtomicU32::new(0);
        let db = Scratch(std::env::temp_dir().join(format!(
            "evening-{}-{}.db",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        )));
        let mut s = Sim::create(&db.0, pack(), 20, 8, brain()).unwrap();
        s.god(
            (1..=8).collect(),
            vec![
                GodOp::SetAge { years: 30 },
                GodOp::SetCash { uah: 1000. },
                GodOp::SetStat {
                    stat: "energy".into(),
                    value: 90.,
                },
            ],
            "",
        )
        .unwrap();
        for peer in [2, 3, 4, 5, 6] {
            s.god(
                vec![1],
                vec![GodOp::SetRelation {
                    with: peer,
                    value: 0.5,
                }],
                "",
            )
            .unwrap();
        }
        s.god(
            vec![2, 3, 4, 5],
            vec![GodOp::SetRelation {
                with: 6,
                value: 0.5,
            }],
            "",
        )
        .unwrap();
        let mut c = Case { s, db };
        c.ok(
            1,
            Found {
                name: "Соседи".into(),
                mission: "Помогать тем, кто занят днём".into(),
            },
        );
        for id in 2..=n {
            c.ok(1, Invite { group: 1, to: id });
            c.primitive(id, Primitive::JoinGroup { group: 1 }, true);
        }
        c
    }
    fn primitive(&mut self, id: Id, p: Primitive, expect: bool) -> ResolvedAction {
        assert_eq!(
            crate::llm::parse_action(&serde_json::to_value(&p).unwrap()),
            p
        );
        let a = self
            .s
            .act_now(id, "вечер", vec![p], self.s.world.now)
            .unwrap()
            .remove(0);
        assert_eq!(a.ok, expect, "id={id} {a:?}");
        if !expect {
            assert!(a.effects.is_empty());
        }
        a
    }
    fn ok(&mut self, id: Id, action: Action) -> ResolvedAction {
        self.primitive(id, Primitive::Society { action }, true)
    }
    fn no(&mut self, id: Id, action: Action) {
        self.primitive(id, Primitive::Society { action }, false);
    }
    fn leave(&mut self, id: Id) {
        self.primitive(id, Primitive::LeaveGroup { group: 1 }, true);
    }
    fn motion(&mut self, funding: Funding) {
        self.ok(1, NEED);
        self.ok(2, NEED);
        self.ok(2, EveningMotion { group: 1, funding });
    }
    fn approved(funding: Funding) -> Self {
        let mut c = Case::new(3);
        c.motion(funding);
        c.ok(3, NO);
        c.ok(1, YES);
        c.ok(3, PUBLISH);
        c
    }
    fn view(&self, id: Id) -> Perspective {
        let w = &self.s.world;
        w.society.view(w, id, w.now, true)
    }
    fn history(&self) -> Evening {
        self.view(1).evenings.remove(0)
    }
    fn cash(&self, id: Id) -> i64 {
        self.s.world.residents[&id].cash_minor
    }
    fn replay(&self) {
        let reload = Sim::open(&self.db.0, pack(), brain()).unwrap();
        assert_eq!(self.s.world.digest(), reload.world.digest());
        for id in 1..=8 {
            assert_eq!(
                self.view(id),
                reload
                    .world
                    .society
                    .view(&reload.world, id, reload.world.now, true)
            );
        }
    }
}

#[test]
fn legacy_motion_is_not_a_mandate_even_with_identical_text() {
    let mut c = Case::new(3);
    let bare = serde_json::to_value(c.view(1)).unwrap();
    assert!(bare.get("needs").is_none() && bare.get("evenings").is_none());
    assert!(
        serde_json::to_value(&c.s.world.society)
            .unwrap()
            .get("evenings")
            .is_none()
    );
    assert_eq!(
        serde_json::from_value::<Perspective>(bare).unwrap(),
        c.view(1)
    );
    let plain = normalize(&EveningMotion {
        group: 1,
        funding: Funding::Open,
    })
    .unwrap();
    c.ok(2, plain);
    c.ok(1, YES);
    c.ok(1, PUBLISH);
    c.no(1, OFFER);
    assert!(c.view(1).evenings.is_empty());
    assert_eq!(c.s.world.posts.len(), 1);
    assert_eq!(c.cash(1), 100_000);
    c.replay();
}

#[test]
fn independent_requests_quorum_tie_timeout_and_repeat_vote() {
    let mut c = Case::new(4);
    c.no(6, NEED);
    c.ok(1, NEED);
    c.no(1, NEED);
    c.no(
        1,
        EveningMotion {
            group: 1,
            funding: Funding::Open,
        },
    );
    c.ok(2, NEED);
    let w = &c.s.world;
    assert!(
        w.society
            .view(w, 1, w.now.plus_days(30), false)
            .needs
            .is_empty()
    );
    c.ok(
        2,
        EveningMotion {
            group: 1,
            funding: Funding::Open,
        },
    );
    c.no(2, YES);
    c.ok(1, YES);
    c.no(1, NO);
    c.no(1, PUBLISH);
    let w = &c.s.world;
    let t = w.now.plus_days(21);
    assert_eq!(
        w.society.view(w, 1, t, true).evenings[0].outcome,
        Outcome::Expired
    );
    assert!(w.society.validate(w, 3, t, 100_000, &YES).is_err());
    c.ok(3, NO);
    c.ok(4, NO);
    assert_eq!(c.history().outcome, Outcome::Rejected);
    c.no(1, PUBLISH);
    c.no(2, OFFER);
    c.replay();
}

#[test]
fn leave_before_or_after_approval_cannot_supply_a_vote_or_nominate_the_worker() {
    let mut c = Case::new(3);
    c.motion(Funding::Open);
    c.ok(1, YES);
    c.leave(1);
    c.no(2, PUBLISH);
    c.no(2, OFFER);
    assert!(!c.history().mandate);
    c.replay();
    let mut c = Case::approved(Funding::Open);
    c.leave(3);
    c.no(
        1,
        Commission {
            plan: 1,
            to: 3,
            fee: 300,
            days: 5,
        },
    );
    c.no(
        1,
        Commission {
            plan: 1,
            to: 2,
            fee: 300,
            days: 5,
        },
    );
    c.no(
        1,
        Commission {
            plan: 1,
            to: 1,
            fee: 300,
            days: 5,
        },
    );
    c.ok(1, Invite { group: 1, to: 6 });
    c.ok(1, OFFER);
    c.primitive(6, Primitive::JoinGroup { group: 1 }, false);
    c.leave(2);
    assert_eq!(c.history().phase, Some(Phase::Cancelled));
    c.no(6, Accept { deal: 1 });
    c.replay();
}

#[test]
fn consent_and_refusal_are_not_payment() {
    let mut c = Case::approved(Funding::Author);
    c.no(1, OFFER);
    c.no(3, OFFER);
    c.ok(2, OFFER);
    c.no(2, OFFER);
    c.no(2, PAY);
    c.ok(6, Cancel { deal: 1 });
    c.no(2, PAY);
    c.no(2, OFFER);
    c.no(2, SESSION);
    assert_eq!(c.cash(2), 100_000);
    assert_eq!(c.cash(6), 100_000);
    assert_eq!(c.history().phase, Some(Phase::Cancelled));
    c.replay();
}

#[test]
fn delivery_is_work_not_money_and_review_is_private() {
    let mut c = Case::approved(Funding::Open);
    c.no(3, OFFER);
    c.ok(1, OFFER);
    c.no(2, OFFER);
    c.no(
        6,
        Counter {
            deal: 1,
            fee: 450,
            days: 5,
        },
    );
    c.ok(
        6,
        Counter {
            deal: 1,
            fee: 300,
            days: 12,
        },
    );
    c.ok(1, Accept { deal: 1 });
    assert_eq!(c.view(1).orders[0].deal.due, c.s.world.now.plus_days(12));
    c.no(
        6,
        Deliver {
            deal: 1,
            text: "Личная переписка".into(),
        },
    );
    let a = c.ok(
        6,
        Deliver {
            deal: 1,
            text: SCHEDULE.into(),
        },
    );
    assert!(a.minutes >= 60);
    assert_eq!(c.s.world.residents[&6].body.energy, 84.);
    assert_eq!(c.cash(1), 100_000);
    assert_eq!(c.history().phase, Some(Phase::Delivered));
    assert!(c.history().slots.is_empty());
    c.ok(
        1,
        Revise {
            deal: 1,
            feedback: "Личная переписка: на час позже".into(),
        },
    );
    c.no(1, PAY);
    c.no(
        6,
        Deliver {
            deal: 1,
            text: SCHEDULE.into(),
        },
    );
    c.ok(
        6,
        Deliver {
            deal: 1,
            text: "04 19:00;15 20:00;25 21:00".into(),
        },
    );
    c.s.god(vec![1], vec![GodOp::SetCash { uah: 299. }], "")
        .unwrap();
    c.no(1, PAY);
    c.no(2, PAY);
    c.no(6, PAY);
    assert_eq!(c.cash(6), 100_000);
    assert_eq!(c.history().deliveries.len(), 2);
    let w = &c.s.world;
    assert!(w.society.view(w, 3, w.now.plus_days(8), true).evenings[0].late);
    assert!(c.view(7).evenings.is_empty());
    let visible = serde_json::to_string(&(c.view(3), &w.posts)).unwrap();
    assert!(!visible.contains("Личная переписка"));
    assert!(!visible.contains("04 19:00"));
    c.replay();
}

#[test]
fn delivery_paid_once_enables_real_next_month_sessions_even_for_dissenters() {
    let mut c = Case::approved(Funding::Open);
    c.ok(1, OFFER);
    c.ok(6, Accept { deal: 1 });
    c.ok(
        6,
        Deliver {
            deal: 1,
            text: SCHEDULE.into(),
        },
    );
    c.ok(1, PAY);
    c.no(1, PAY);
    assert_eq!(
        (c.cash(1), c.cash(2), c.cash(3), c.cash(6)),
        (70_000, 100_000, 100_000, 130_000)
    );
    // Negative control: dropping the credit in an isolated copy breaks conservation.
    let mut bad = c.s.world.clone();
    bad.residents.get_mut(&6).unwrap().cash_minor -= 30_000;
    assert_ne!(
        bad.residents[&1].cash_minor + bad.residents[&6].cash_minor,
        200_000
    );
    assert_ne!(bad.digest(), c.s.world.digest());
    c.no(3, SESSION);
    c.replay();
    let start =
        c.s.world
            .now
            .next_monthly(1, 0)
            .plus_days(2)
            .plus_minutes(1080);
    c.s.run_until(start).unwrap();
    assert_eq!(c.history().slots[0], start.to_string());
    assert_eq!(c.ok(3, SESSION).minutes, 20);
    c.no(3, SESSION);
    c.no(7, SESSION);
    let w = &c.s.world;
    assert!(
        w.society
            .validate(w, 2, start.plus_minutes(40), 0, &SESSION)
            .is_ok()
    );
    assert!(
        w.society
            .validate(w, 2, start.plus_minutes(41), 0, &SESSION)
            .is_err()
    );
    assert_eq!(c.history().visits, 1);
    assert_eq!(c.view(3).evenings[0].attended, 1);
    c.replay();
}

#[test]
fn worker_disappears_or_club_dissolves_after_acceptance() {
    let mut c = Case::approved(Funding::Open);
    c.ok(1, OFFER);
    c.ok(6, Accept { deal: 1 });
    c.s.god(vec![6], vec![GodOp::Kill], "").unwrap();
    assert_eq!(c.history().phase, Some(Phase::Cancelled));
    c.no(1, PAY);
    c.replay();
    let mut c = Case::approved(Funding::Open);
    c.ok(1, OFFER);
    c.ok(6, Accept { deal: 1 });
    for i in 1..=3 {
        c.leave(i);
    }
    assert!(c.history().dissolved);
    c.ok(
        6,
        Deliver {
            deal: 1,
            text: SCHEDULE.into(),
        },
    );
    c.ok(1, PAY);
    c.no(1, SESSION);
    assert_eq!(c.history().phase, Some(Phase::Paid));
    c.replay();
}

#[test]
fn exactly_three_valid_evenings_cross_calendar_boundary() {
    let t = SimTime::from_ymd(2019, 12, 31);
    assert_eq!(
        timetable(SCHEDULE, t).unwrap()[0],
        SimTime::from_ymd(2020, 1, 3).plus_minutes(1080)
    );
    for bad in [
        "",
        "03 18:00;12 19:30",
        "03 18:00;03 19:00;24 20:00",
        "Кф 19:00;12 20:00;24 21:00",
        "01 18:60;12 21:30;28 21:00",
        "01 17:00;12 19:30;24 20:00",
        "01 18:00;12 19:30;29 20:00",
        "01 18:00;12 19:30;24 20:00;25 20:00",
        "01 18:00;12 19:30;24 20:00<script>",
    ] {
        assert!(timetable(bad, t).is_none(), "{bad}");
    }
}

#[test]
fn no_duplicate_invitation_while_hired_and_rejection_remains_in_history() {
    let mut c = Case::approved(Funding::Open);
    c.ok(1, Invite { group: 1, to: 6 });
    c.ok(2, OFFER);
    c.no(1, Invite { group: 1, to: 6 });
    c.no(3, EveningSession { plan: u32::MAX });
    let mut c = Case::new(2);
    c.motion(Funding::Open);
    c.ok(1, NO);
    c.ok(
        1,
        Motion {
            group: 1,
            text: "Другое предложение".into(),
        },
    );
    let w = &c.s.world;
    let old = w.society.view(w, 1, w.now.plus_days(45), true);
    assert_eq!(old.evenings[0].outcome, Outcome::Rejected);
    c.replay();
}

#[test]
fn offline_policy_uses_trusted_link_not_a_spoofed_brief() {
    use crate::{model::WakeReason, rng::Rng};
    let mut c = Case::new(2);
    let copy = normalize(&OFFER).unwrap();
    c.ok(1, copy);
    let v = c.s.world.view(6, c.s.world.now);
    assert_eq!(v.society.orders[0].evening, None);
    assert!(evening_step(&v, WakeReason::Message, Rng::keyed(20, &[])).is_none());
    let mut c = Case::approved(Funding::Open);
    c.ok(1, OFFER);
    c.ok(6, Accept { deal: 1 });
    let v = c.s.world.view(6, c.s.world.now);
    assert_eq!(v.society.orders[0].evening, Some(1));
    let step = evening_step(&v, WakeReason::Weekly, Rng::keyed(20, &[])).unwrap();
    assert!(matches!(
        step.actions[0][0],
        Primitive::Society {
            action: Deliver { .. }
        }
    ));
    c.primitive(6, step.actions[0][0].clone(), true);
    let v = c.s.world.view(1, c.s.world.now);
    let step = evening_step(&v, WakeReason::Message, Rng::keyed(20, &[])).unwrap();
    assert_eq!(step.actions[0][0], Primitive::Society { action: PAY });
    c.primitive(1, step.actions[0][0].clone(), true);
    c.replay();
}
