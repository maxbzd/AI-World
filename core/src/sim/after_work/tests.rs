//! Counterfactual fixtures, NOT the independent worlds in the report.
use super::*;
use crate::{
    life::Booking,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Condition, Occupation, WorkSchedule},
    pack::Pack,
};
use std::path::{Path, PathBuf};

struct Temp(PathBuf);
impl Temp {
    fn make(label: &str) -> Self {
        let path = std::env::temp_dir().join(format!("aiworld-77-{}-{label}", std::process::id()));
        std::fs::create_dir(&path).unwrap();
        Self(path.join("world.db"))
    }
    fn reopen(&self) -> Sim {
        Sim::open_saved(&self.0, pack(), brain()).unwrap()
    }
}
impl Drop for Temp {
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

fn at(job: &Job, minute: i64) -> SimTime {
    SimTime(job.day * DAY + minute)
}
fn set_time(s: &mut Sim, t: SimTime) {
    s.world.now = t;
    s.store.meta_set("now", &t.0.to_string()).unwrap();
    s.rebuild_queue();
}
fn asked(label: &str, mode: Mode) -> (Temp, Sim, Job) {
    let f = Temp::make(label);
    let mut s = Sim::create(&f.0, pack(), 77001, 5, brain()).unwrap();
    let city = s.world.residents[&1].city.clone();
    let district = s.world.residents[&1].district.clone();
    s.god(
        vec![1, 2],
        vec![
            GodOp::SetAge { years: 35 },
            GodOp::MoveCity {
                city: city.clone(),
                district: district.clone(),
            },
            GodOp::SetStat {
                stat: "health".into(),
                value: 85.,
            },
            GodOp::SetStat {
                stat: "energy".into(),
                value: 80.,
            },
        ],
        "тестовая семья".into(),
    )
    .unwrap();
    for i in [1u32, 2] {
        s.god(
            vec![i],
            vec![GodOp::SetRelation {
                with: 3 - i,
                value: 0.6,
            }],
            "соседи".into(),
        )
        .unwrap();
    }
    // Controlled start without running an unrelated weekly reflection first.
    let day = (0..28)
        .find(|d| {
            let t = SimTime(d * DAY + WORK);
            !due(&s.world, 2, t)
                && personal(&s.world, &s.world.residents[&2], t) == Plan::Free
                && s.room(2, t, COST, true)
        })
        .unwrap();
    let job = Job {
        day,
        owner: 1,
        helper: 2,
        city,
        district,
        mode,
    };
    set_time(&mut s, at(&job, ASK));
    s.after_work = mode;
    s.note(&job, Stage::Ask, Reason::None).unwrap();
    (f, s, job)
}

fn yes(label: &str) -> (Temp, Sim, Job) {
    let (f, mut s, job) = asked(label, Mode::Fixed);
    set_time(&mut s, at(&job, ANSWER));
    s.note(&job, Stage::Yes, Reason::None).unwrap();
    (f, s, job)
}
fn actions(s: &Sim) -> Vec<(Stage, Reason)> {
    let mut entries = vec![];
    let mut append = |effects: &[(u32, Delta)]| {
        for (_, d) in effects {
            if let Delta::Life { record } = d
                && let Change::AfterWork { receipt } = record.as_ref()
                && let Receipt::Help { stage, job, reason } = receipt.as_ref()
                && job.owner == 1
                && job.helper == 2
            {
                entries.push((*stage, *reason))
            }
        }
    };
    for (_, ev) in s.store.load_events().unwrap() {
        match ev {
            Event::Effects { effects, .. } => append(&effects),
            Event::ActionResolved { actions, .. } => {
                for a in actions {
                    append(&a.effects);
                }
            }
            _ => {}
        }
    }
    entries
}

#[test]
fn reply_and_completion_are_separate_and_charged() {
    let (_f, mut s, j) = yes("timing");
    let energy = s.world.residents[&2].body.energy;
    let before = s.world.residents[&1].relations[&2];
    let cash = s.world.residents[&2].cash_minor;
    assert_eq!(before, 0.6);
    assert_eq!(s.evenings.used(1, s.world.now), 5);
    assert_eq!(s.evenings.used(2, s.world.now), 5);
    s.run_until(at(&j, DONE - 1)).unwrap();
    assert_eq!(s.evenings.used(2, s.world.now), 80);
    assert_eq!(s.world.residents[&2].body.energy, energy - 5.);
    assert_eq!(s.world.residents[&2].cash_minor, cash);
    assert_eq!(s.world.residents[&1].relations[&2], before);
    assert_eq!(actions(&s).last().unwrap().0, Stage::Start);
    s.run_until(at(&j, DONE)).unwrap();
    assert_eq!(actions(&s).last().unwrap().0, Stage::Done);
    assert_eq!(s.world.residents[&1].relations[&2], before);
    s.run_until(at(&j, THANKS)).unwrap();
    assert!(s.world.residents[&1].relations[&2] > before);
    assert_eq!(actions(&s).last().unwrap().0, Stage::Thanks);
    assert!(s.evenings.open.is_empty());
    assert!(s.note(&j, Stage::Thanks, Reason::None).is_err());
}

#[test]
fn duplicate_offer_other_helper_and_free_text_cannot_accept() {
    let (_f, mut s, j) = asked("offer", Mode::Fixed);
    assert!(s.note(&j, Stage::Ask, Reason::None).is_err());
    set_time(&mut s, at(&j, ANSWER));
    let mut other = j.clone();
    other.helper = 3;
    assert!(s.note(&other, Stage::Yes, Reason::None).is_err());
    s.emit(
        s.world.now,
        Event::Effects {
            id: 2,
            cause: "согласен".into(),
            effects: vec![(
                2,
                Delta::Remember {
                    text: "Хорошо, помогу!".into(),
                },
            )],
        },
    )
    .unwrap();
    assert_eq!(s.evenings.open[&1].stage, Stage::Ask);
    assert!(s.note(&j, Stage::Thanks, Reason::None).is_err());
    s.note(&j, Stage::No, Reason::Choice).unwrap();
    assert!(s.note(&j, Stage::Yes, Reason::None).is_err());
    s.run_until(at(&j, THANKS)).unwrap();
    assert_eq!(
        actions(&s),
        vec![(Stage::Ask, Reason::None), (Stage::No, Reason::Choice)]
    );
}

#[test]
fn illness_in_the_gap_cancels_and_survives_reopen() {
    let (f, mut s, j) = yes("sick");
    let now = s.world.now;
    s.emit(
        now,
        Event::HealthMonthly {
            id: 2,
            new: vec![Condition {
                kind: "cold".into(),
                severity: 1,
                since: now,
                chronic: false,
                treated_until: None,
            }],
            ended: vec![],
            worsened: vec![],
            health_d: -1.,
            mood_d: 0.,
            energy_d: 0.,
        },
    )
    .unwrap();
    drop(s);
    let mut s = f.reopen();
    s.after_work = Mode::Fixed;
    s.run_until(at(&j, THANKS)).unwrap();
    assert_eq!(actions(&s).last(), Some(&(Stage::Stop, Reason::Ill)));
    assert_eq!(s.evenings.used(2, s.world.now), TALK);
}

#[test]
fn moving_out_and_back_does_not_revive_a_request() {
    let (f, mut s, j) = yes("moved");
    for district in ["другой район", &j.district] {
        s.god(
            vec![1],
            vec![GodOp::MoveCity {
                city: j.city.clone(),
                district: district.into(),
            }],
            "переезд".into(),
        )
        .unwrap();
    }
    drop(s);
    let mut s = f.reopen();
    s.after_work = Mode::Fixed;
    s.run_until(at(&j, THANKS)).unwrap();
    assert_eq!(actions(&s).last(), Some(&(Stage::Stop, Reason::Moved)));
}

#[test]
fn life_change_before_completion_keeps_the_work_but_not_the_thanks() {
    let (_f, mut s, j) = yes("mid");
    s.run_until(at(&j, WORK + 15)).unwrap();
    s.god(
        vec![2],
        vec![GodOp::SetStat {
            stat: "health".into(),
            value: 8.,
        }],
        "болезнь".into(),
    )
    .unwrap();
    s.run_until(at(&j, THANKS)).unwrap();
    assert_eq!(actions(&s).last(), Some(&(Stage::Stop, Reason::Ill)));
    assert_eq!(s.evenings.used(2, s.world.now), 80);
    assert_eq!(s.world.residents[&1].relations[&2], 0.6);
}

#[test]
fn partial_overlap_pending_and_adjacent_boundaries() {
    let (_f, mut s, j) = yes("booking");
    let t = at(&j, WORK);
    for (start, ok) in [(-90, true), (-89, false), (74, false), (75, true)] {
        s.world.paths.entry(2).or_default().booking = Some(Booking {
            host: 2,
            guest: 3,
            when: t.plus_minutes(start),
            place: "парк".into(),
        });
        assert_eq!(s.room(2, t, COST, true), ok);
    }
    let p = s.world.paths.get_mut(&2).unwrap();
    p.booking = None;
    p.pending = Some(Choice {
        activity: "walk".into(),
        ..Default::default()
    });
    assert!(!s.room(2, t, COST, true));
    s.run_until(at(&j, THANKS)).unwrap();
    assert_eq!(actions(&s).last(), Some(&(Stage::Stop, Reason::Expired)));
}

#[test]
fn shift_and_family_reserves_not_claimed_as_rest() {
    let (_f, mut s, _) = yes("shift");
    let r = s.world.residents.get_mut(&2).unwrap();
    r.occupation = Some(Occupation {
        field: "service".into(),
        schedule: WorkSchedule::Shifts,
    });
    r.children = vec![3];
    s.world.residents.get_mut(&3).unwrap().born = SimTime(-3 * 365 * DAY);
    let t = SimTime(28 * DAY + WORK);
    assert_eq!(shift(&s.world.residents[&2], t), 660);
    assert_eq!(budget(&s.world, &s.world.residents[&2], t), 15);
    assert!(!s.room(2, t, COST, true));
    assert!(!s.room(2, SimTime(28 * DAY + 1199), 5, false));
}

#[test]
fn protected_people_and_minors_cannot_be_helpers() {
    let (_f, mut s, j) = yes("protected");
    s.world.residents.get_mut(&2).unwrap().real = true;
    assert!(!s.room(2, at(&j, WORK), COST, true));
    s.world.residents.get_mut(&2).unwrap().real = false;
    s.world.residents.get_mut(&2).unwrap().born = SimTime(-17 * 365 * DAY);
    assert!(!s.room(2, at(&j, WORK), COST, true));
}

#[test]
fn disabling_does_not_forget_or_resurrect_a_promise() {
    let (f, mut s, j) = yes("off");
    let history = s.store.load_events().unwrap();
    s.after_work = Mode::Off;
    s.run_until(at(&j, ANSWER + 1)).unwrap();
    assert_eq!(actions(&s).last(), Some(&(Stage::Stop, Reason::Switched)));
    s.run_until(at(&j, ANSWER).plus_days(120)).unwrap();
    drop(s);
    let mut s = f.reopen();
    assert_eq!(s.after_work, Mode::Off);
    assert!(s.evenings.open.is_empty());
    assert!(s.store.load_events().unwrap().starts_with(&history));
    s.after_work = Mode::Flex;
    let start = s.world.now;
    s.run_until(start.plus_days(12)).unwrap();
    assert!(s.store.load_events().unwrap().iter().any(
        |(_, e)| matches!(e,Event::ActionResolved{intent,..} if intent.starts_with("После работы"))
    ));
}

#[test]
fn reopen_inside_75_minutes_and_continue_exactly_once() {
    let (f, mut s, j) = yes("resume");
    s.run_until(at(&j, WORK + 1)).unwrap();
    let mut again = f.reopen();
    assert_eq!(s.world.digest(), again.world.digest());
    assert_eq!(again.evenings.read_at(2, at(&j, DONE - 1)), at(&j, DONE));
    assert_eq!(again.evenings.read_at(2, at(&j, DONE)), at(&j, DONE));
    assert!(
        again
            .act_now(2, "ещё одно дело", vec![Primitive::Noop], again.world.now)
            .is_err()
    );
    again.after_work = Mode::Fixed;
    let until = at(&j, THANKS).plus_days(2);
    s.run_until(until).unwrap();
    again.run_until(until).unwrap();
    assert_eq!(s.world.digest(), again.world.digest());
    assert_eq!(
        s.store.load_events().unwrap(),
        again.store.load_events().unwrap()
    );
}

#[test]
fn interrupted_completion_rolls_back_the_whole_chunk() {
    let (f, mut s, j) = yes("rollback");
    let original = s.store.load_events().unwrap();
    let c = rusqlite::Connection::open(&f.0).unwrap();
    c.execute_batch(
        "CREATE TRIGGER stop77 BEFORE INSERT ON events
      WHEN NEW.kind='effects' AND instr(NEW.payload,'\"stage\":\"done\"')>0
      BEGIN SELECT RAISE(ABORT,'interrupted'); END;",
    )
    .unwrap();
    assert!(s.run_until(at(&j, THANKS)).is_err());
    drop(s);
    c.execute_batch("DROP TRIGGER stop77").unwrap();
    let mut reopened = f.reopen();
    assert_eq!(reopened.store.load_events().unwrap(), original);
    reopened.after_work = Mode::Fixed;
    reopened.run_until(at(&j, THANKS)).unwrap();
    assert_eq!(
        actions(&reopened)
            .iter()
            .filter(|x| x.0 == Stage::Start)
            .count(),
        1
    );
}

#[test]
fn reject_duplicate_or_rewarded_answer_before_replay() {
    let (f, s, _) = yes("damaged");
    let (time, ev) = s.store.load_events().unwrap().pop().unwrap();
    let Event::Effects {
        mut effects,
        id,
        cause,
    } = ev
    else {
        unreachable!()
    };
    let original = effects.clone();
    effects.push((1, Delta::Relation { with: 2, d: 0.9 }));
    let mut book = Book::default();
    assert!(
        book.observe(
            time,
            &Event::Effects {
                id,
                cause: cause.clone(),
                effects
            }
        )
        .is_err()
    );
    s.store
        .append(
            time,
            &Event::Effects {
                id,
                cause,
                effects: original,
            },
        )
        .unwrap();
    drop(s);
    assert!(Sim::open_saved(&f.0, pack(), brain()).is_err());
}
