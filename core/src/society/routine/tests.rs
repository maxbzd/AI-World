use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    society::Goal,
};
use Action::*;
use std::path::Path;

fn request(metric: Metric, behind: bool) -> Request {
    Request {
        metric,
        since: SimTime(0),
        behind,
        reserve: if metric == Metric::Cash { 5300 } else { 0 },
    }
}

#[test]
fn exchanges_are_about_content_not_identity() {
    let requests: Vec<_> = [
        Metric::Cash,
        Metric::Skill,
        Metric::Fitness,
        Metric::Friends,
    ]
    .into_iter()
    .flat_map(|m| [request(m, false), request(m, true)])
    .collect();
    for r in &requests {
        assert!(r.brief().chars().count() <= 180);
        let good = r.draft(true);
        assert!(good.chars().count() <= 320);
        assert!(r.inspect(&good).is_ok());
        for q in &requests {
            assert_eq!(q.inspect(&good).is_ok(), q == r);
        }
        assert_eq!(r.inspect(&r.draft(false)).is_ok(), !r.behind);
        assert!(
            Request {
                since: SimTime(83),
                ..*r
            }
            .inspect(&good)
            .is_ok()
        );
    }
}

#[test]
fn three_question_marks_are_not_three_covered_needs() {
    let r = request(Metric::Skill, true);
    let [a, b, _, c] = interview(r.metric).unwrap().prompts;
    assert!(r.inspect(&format!("{b} {c} {a}")).is_ok());
    for bad in [
        "???".into(),
        format!("{a} {a} {b}"),
        format!("{a} {b} {c} ?"),
        format!("{a} {b} {c} пропуск"),
    ] {
        assert!(r.inspect(&bad).is_err());
    }
}

#[test]
fn budget_requires_real_integer_sum_and_timing() {
    let r = request(Metric::Cash, true);
    for bad in [
        "1325; 1325; 1325; 1325",
        "2120; 1060; 1060; 1061",
        "-1; 0; 0; 5301",
        "2120; 1060; 1060; 1060; 0",
        "2120; 1060; 1060",
        "2120; 1060; 1060; 1060.00",
        "4294967295; 4294967295; 1; 1",
        "1; 01; 2; 3",
    ] {
        assert!(
            r.inspect(&format!("{RESERVE_LABEL}{bad}")).is_err(),
            "{bad}"
        );
    }
    assert!(
        r.inspect(&format!("{RESERVE_LABEL}2120; 1060; 1060; 1060"))
            .is_ok()
    );
    assert!(
        Request { reserve: 5301, ..r }
            .inspect(&r.draft(true))
            .is_err()
    );
}

#[test]
fn no_cheap_goal_or_overflow() {
    let mut p = Progress {
        plan: Goal {
            goal: "Запас".into(),
            metric: Metric::Cash,
            start: 5000,
            target: 10000,
            since: SimTime(0),
            due: SimTime(0).plus_days(180),
        },
        current: 5000,
        expected: 6000,
        deadline: String::new(),
        overdue: false,
    };
    let r = request(Metric::Cash, true);
    assert_eq!(Request::wanted(&p, SimTime(0)), Some(r));
    assert_eq!(Request::wanted(&p, p.plan.due.plus_days(-39)), None);
    assert!(!r.relevant(Some(&p), p.plan.due.plus_days(-27)));
    p.current = 10000;
    assert_eq!(Request::wanted(&p, SimTime(0)), None);
    p.current = i64::MIN;
    assert_eq!(Request::wanted(&p, SimTime(0)), None);
}

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

struct Temp(std::path::PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(self.0.join("case.db"));
        let _ = std::fs::remove_dir(&self.0);
    }
}

struct Case {
    s: Sim,
    dir: Temp,
}

impl Case {
    fn new(metric: Metric) -> Self {
        use std::sync::atomic::{AtomicUsize, Ordering};
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let dir = Temp(std::env::temp_dir().join(format!(
            "orders-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        )));
        std::fs::create_dir(&dir.0).unwrap();
        let mut s = Sim::create(&dir.0.join("case.db"), pack(), 6800, 6, brain()).unwrap();
        s.god(
            vec![1, 2, 3],
            vec![
                GodOp::SetAge { years: 30 },
                GodOp::SetCash { uah: 5000. },
                GodOp::SetStat {
                    stat: "energy".into(),
                    value: 80.,
                },
                GodOp::SetStat {
                    stat: "skill".into(),
                    value: 30.,
                },
            ],
            "",
        )
        .unwrap();
        s.god(
            vec![1],
            vec![GodOp::SetRelation {
                with: 2,
                value: 0.5,
            }],
            "",
        )
        .unwrap();
        let mut c = Self { s, dir };
        c.act(
            1,
            Strategy {
                goal: "Нужен план".into(),
                metric,
                target: if metric == Metric::Cash { 10000 } else { 60 },
                days: 180,
            },
            true,
        );
        c
    }

    fn act(&mut self, id: Id, action: Action, yes: bool) {
        let before = self.cash();
        let p = Primitive::Society { action };
        assert_eq!(
            crate::llm::parse_action(&serde_json::to_value(&p).unwrap()),
            p
        );
        let a = self
            .s
            .act_now(id, "заказ", vec![p], self.s.world.now)
            .unwrap()
            .remove(0);
        assert_eq!(a.ok, yes, "{a:?}");
        if !yes {
            assert!(a.effects.is_empty());
            assert_eq!(self.cash(), before);
        }
    }

    fn cash(&self) -> [i64; 2] {
        [1, 2].map(|id| self.s.world.residents[&id].cash_minor)
    }

    fn reopen(&mut self) {
        let again = Sim::open_saved(&self.dir.0.join("case.db"), pack(), brain()).unwrap();
        assert_eq!(self.s.world.digest(), again.world.digest());
        assert_eq!(self.s.world.society.deals, again.world.society.deals);
        self.s = again;
    }

    fn agree(&mut self, r: Request) {
        self.act(1, Routine { to: 2, request: r }, true);
        self.act(2, Accept { deal: 1 }, true);
    }
}

// Environment switches in this codebase are process-wide. Never mutate the
// environment of a multi-threaded Rust test runner.
fn in_review_mode() -> bool {
    if std::env::var("AIWORLD_ORDERS").as_deref() == Ok("review") {
        return true;
    }
    let child = std::process::Command::new(std::env::current_exe().unwrap())
        .env("AIWORLD_ORDERS", "review")
        .args([
            "--exact",
            std::thread::current().name().unwrap(),
            "--nocapture",
        ])
        .output()
        .unwrap();
    assert!(
        child.status.success() && String::from_utf8_lossy(&child.stdout).contains("1 passed"),
        "{} {}",
        String::from_utf8_lossy(&child.stdout),
        String::from_utf8_lossy(&child.stderr)
    );
    false
}

#[test]
fn engine_one_specific_revision_one_payment_even_after_reopen() {
    if !in_review_mode() {
        return;
    }
    let mut c = Case::new(Metric::Skill);
    let r = request(Metric::Skill, false);
    let bad = request(Metric::Fitness, false).draft(true);
    c.act(
        1,
        Routine {
            to: 2,
            request: request(Metric::Fitness, false),
        },
        false,
    );
    c.agree(r);
    c.act(
        2,
        Deliver {
            deal: 1,
            text: bad.clone(),
        },
        true,
    );
    c.act(1, Pay { deal: 1 }, false);
    c.act(
        1,
        Revise {
            deal: 1,
            feedback: "Нужны другие вопросы.".into(),
        },
        false,
    );
    let correction = Revise {
        deal: 1,
        feedback: r.inspect(&bad).unwrap_err(),
    };
    c.act(1, correction.clone(), true);
    c.reopen();
    c.act(2, Deliver { deal: 1, text: bad }, false);
    c.act(
        2,
        Deliver {
            deal: 1,
            text: r.draft(true),
        },
        true,
    );
    c.act(1, correction, false);
    c.act(2, Pay { deal: 1 }, false);
    c.act(3, Pay { deal: 1 }, false);
    assert_eq!(c.cash(), [500000, 500000]);
    c.act(1, Pay { deal: 1 }, true);
    c.reopen();
    c.act(1, Pay { deal: 1 }, false);
    assert_eq!(c.cash(), [475000, 525000]);
}

#[test]
fn voluntary_refusal_is_terminal_even_with_valid_amounts() {
    if !in_review_mode() {
        return;
    }
    let mut c = Case::new(Metric::Cash);
    let r = request(Metric::Cash, false);
    c.agree(r);
    c.act(
        2,
        Deliver {
            deal: 1,
            text: r.draft(true),
        },
        true,
    );
    c.act(
        1,
        Revise {
            deal: 1,
            feedback: "Ещё раз.".into(),
        },
        false,
    );
    c.act(1, Cancel { deal: 1 }, true);
    c.reopen();
    c.act(1, Pay { deal: 1 }, false);
    c.act(
        2,
        Deliver {
            deal: 1,
            text: r.draft(true),
        },
        false,
    );
    assert_eq!(c.cash(), [500000, 500000]);
}

#[test]
fn no_pay_after_death_or_goal_completion() {
    if !in_review_mode() {
        return;
    }
    for stop in [GodOp::Kill, GodOp::SetCash { uah: 10000. }] {
        let mut c = Case::new(Metric::Cash);
        let r = request(Metric::Cash, false);
        c.agree(r);
        c.act(
            2,
            Deliver {
                deal: 1,
                text: r.draft(true),
            },
            true,
        );
        c.s.god(vec![1], vec![stop], "").unwrap();
        c.reopen();
        c.act(1, Pay { deal: 1 }, false);
    }
}

#[test]
fn copied_text_is_still_a_legacy_order() {
    let mut c = Case::new(Metric::Skill);
    let r = request(Metric::Skill, false);
    c.act(
        1,
        Offer {
            to: 2,
            brief: r.brief(),
            fee: 250,
            days: 10,
        },
        true,
    );
    c.reopen();
    assert!(c.s.world.society.deals[&1].routine.is_none());
    c.act(2, Accept { deal: 1 }, true);
    c.act(
        2,
        Deliver {
            deal: 1,
            text: "???".into(),
        },
        true,
    );
    c.act(1, Cancel { deal: 1 }, false);
}

#[test]
fn reserve_needs_four_viable_weeks_not_an_impossible_deposit() {
    let mut p = Progress {
        plan: Goal {
            goal: "Запас".into(),
            metric: Metric::Cash,
            start: 1000,
            target: 1100,
            since: SimTime(0),
            due: SimTime(0).plus_days(80),
        },
        current: 1040,
        expected: 1050,
        deadline: String::new(),
        overdue: false,
    };
    assert!(Request::wanted(&p, SimTime(0)).is_none());
    assert!(
        Request {
            reserve: 400,
            ..request(Metric::Cash, true)
        }
        .inspect("По неделям (₴): 160; 80; 80; 80")
        .is_err()
    );
    p.current = 800;
    let r = Request::wanted(&p, SimTime(0)).unwrap();
    assert_eq!(r.reserve, 600);
    for minute in [0, 1, 1439] {
        let day = SimTime(minute).plus_days(40);
        assert!(Request::wanted(&p, day).is_none());
        assert!(!r.relevant(Some(&p), day.plus_days(12)));
        assert!(r.relevant(Some(&p), day.plus_days(11)));
    }
}

#[test]
fn completing_a_goal_mid_work_does_not_waste_the_next_wake() {
    if !in_review_mode() {
        return;
    }
    let mut c = Case::new(Metric::Cash);
    c.agree(request(Metric::Cash, false));
    c.s.god(vec![1], vec![GodOp::SetCash { uah: 10000. }], "")
        .unwrap();
    let v = c.s.world.view(1, c.s.world.now);
    let o = &v.society.orders[0];
    assert!(respond(&v, o).is_none());
    c.act(1, Cancel { deal: 1 }, false);
    c.act(2, Cancel { deal: 1 }, true);
    c.reopen();
}

#[test]
fn timeouts_close_without_payment_or_revision() {
    if !in_review_mode() {
        return;
    }
    for delivered in [true, false] {
        let mut c = Case::new(Metric::Skill);
        let r = request(Metric::Skill, false);
        c.agree(r);
        let deliver = Deliver {
            deal: 1,
            text: r.draft(true),
        };
        if delivered {
            c.act(2, deliver.clone(), true)
        }
        let t = c.s.world.society.deals[&1].due;
        let check = |who, op| {
            c.s.world
                .society
                .validate(&c.s.world, who, t, 500000, &op)
                .is_ok()
        };
        assert!(!check(1, Pay { deal: 1 }));
        assert!(!check(
            1,
            Revise {
                deal: 1,
                feedback: "Что-то ещё".into()
            }
        ));
        assert!(!check(2, deliver));
        assert!(check(1, Cancel { deal: 1 }));
        assert!(check(2, Cancel { deal: 1 }));
    }
}

#[test]
fn wrong_second_attempt_cannot_be_paid_or_reworked_again() {
    if !in_review_mode() {
        return;
    }
    let mut c = Case::new(Metric::Skill);
    let r = request(Metric::Skill, false);
    c.agree(r);
    for (n, text) in [
        "???".to_string(),
        request(Metric::Friends, true).draft(true),
    ]
    .into_iter()
    .enumerate()
    {
        c.act(
            2,
            Deliver {
                deal: 1,
                text: text.clone(),
            },
            true,
        );
        c.act(1, Pay { deal: 1 }, false);
        c.act(
            1,
            Revise {
                deal: 1,
                feedback: r.inspect(&text).unwrap_err(),
            },
            n == 0,
        );
    }
    c.act(1, Cancel { deal: 1 }, true);
    c.reopen();
    assert_eq!(c.cash(), [500000, 500000]);
}

#[test]
fn cannot_rebind_same_minute_contract_to_another_goal() {
    if !in_review_mode() {
        return;
    }
    let mut c = Case::new(Metric::Skill);
    let r = request(Metric::Skill, false);
    c.agree(r);
    let change = Strategy {
        goal: "Уже другая работа".into(),
        metric: Metric::Skill,
        target: 98,
        days: 60,
    };
    c.act(1, change.clone(), false);
    c.act(2, Cancel { deal: 1 }, true);
    c.act(1, change, true);
    c.reopen();
}
