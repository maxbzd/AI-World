//! Paired experiments, local SQLite worlds and the real weekly scheduler.
use super::*;
use crate::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Goals, GodOp},
    pack::Pack,
    sim::Sim,
    time::MIN_PER_DAY,
};
use std::{
    collections::BTreeSet,
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};

const TOPICS: [(&str, &str); 8] = [
    ("writing", "Написать книгу"),
    ("music", "Научиться играть на гитаре"),
    ("drawing", "Научиться рисовать"),
    ("photo", "Научиться фотографировать"),
    ("language", "Выучить английский"),
    ("cooking", "Научиться готовить"),
    ("", ""),
    ("coding", "Научиться программировать"),
];

fn pack() -> Pack {
    let mut p =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    p.start_cities.clear();
    p
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

pub(super) struct Db(PathBuf);

impl Drop for Db {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}

impl Db {
    pub(super) fn open(&self) -> Sim {
        Sim::open(&self.0, pack(), brain()).unwrap()
    }

    /// Construct temporary, synthetic adult fixtures; give paired arms
    /// exactly the same starting events, including the same occupations.
    pub(super) fn new(seed: u64, mode: Mode, swap_names: bool) -> Self {
        static SERIAL: AtomicUsize = AtomicUsize::new(0);
        let path = std::env::temp_dir().join(format!(
            "aiw17-{}-{}.db",
            std::process::id(),
            SERIAL.fetch_add(1, Ordering::Relaxed)
        ));
        let sim = Sim::create(Path::new(":memory:"), pack(), seed, 8, brain()).unwrap();
        let store = Store::create(&path).unwrap();
        for (t, mut event) in sim.store.load_events().unwrap() {
            if let Event::Born {
                id,
                name,
                born,
                profession,
                wage_minor,
                cash_minor,
                ..
            } = &mut event
            {
                if swap_names {
                    *name = sim.world.residents[&(9 - *id)].name.clone();
                }
                *born = SimTime::from_ymd(1990, *id, 1);
                *profession = Some("software_developer".into());
                *cash_minor = 6_500_000;
                *wage_minor = 3_000_000;
            }
            store.append(t, &event).unwrap();
        }
        for (i, &(_, goal)) in TOPICS.iter().enumerate() {
            let id = i as u32 + 1;
            let mut portrait = Portrait::default();
            if !goal.is_empty() {
                portrait.goals = Goals {
                    short_term: vec!["Пересмотреть бюджет".into()],
                    long_term: vec![goal.into()],
                };
                if id == 2 || id == 4 {
                    portrait
                        .memories
                        .push(format!("Я люблю {}", goal.to_lowercase()));
                }
            }
            store
                .append(
                    sim.world.now,
                    &Event::Portrait {
                        id,
                        portrait,
                        initial_skill: None,
                    },
                )
                .unwrap();
        }
        set_mode(&store, mode).unwrap();
        Self(path)
    }
}

#[derive(Default)]
struct Summary {
    sessions: u32,
    minutes: i64,
    spent: i64,
    loops: u32,
    goal_sessions: u32,
    returns: u32,
    changes: u32,
    pivots: u32,
    forms: usize,
}

fn measure(events: &[(SimTime, Event)]) -> Summary {
    let mut result = Summary::default();
    let mut forms = BTreeSet::new();
    let mut previous = [None; 8];
    let mut streaks = [None; 8];
    let mut earlier = [None; 8];
    let mut active = [None; 8];
    for (at, event) in events {
        let Event::ActionResolved {
            id: id @ 1..=8,
            intent,
            actions,
        } = event
        else {
            continue;
        };
        let n = *id as usize - 1;
        for action in actions.iter().filter(|a| a.ok) {
            let Primitive::Leisure { choice } = &action.primitive else {
                continue;
            };
            result.sessions += 1;
            result.minutes += action.minutes;
            result.spent += (-action.cash_delta_for(*id)).max(0);
            forms.insert((*id, &choice.activity));
            let pair = (&choice.activity, &choice.subject);
            if streaks[n] == Some(pair) && earlier[n].is_some_and(|x| x >= at.plus_days(-28)) {
                result.loops += 1;
            }
            streaks[n] = if previous[n].is_some_and(|(_, last)| last == pair) {
                Some(pair)
            } else {
                None
            };
            earlier[n] = previous[n].map(|(t, _)| t);
            previous[n] = Some((*at, pair));
            if !choice.subject.is_empty() && choice.subject == TOPICS[n].0 {
                result.goal_sessions += 1;
                if active[n]
                    .is_some_and(|last| last >= at.plus_days(-90) && last <= at.plus_days(-14))
                {
                    result.returns += 1;
                }
                active[n] = Some(*at);
            }
            if intent.contains(" · [личное #") {
                result.changes += 1;
                if intent.contains(" пауза A")
                    && choice.subject == "finance"
                    && active[n].is_some_and(|last| last >= at.plus_days(-28))
                {
                    result.pivots += 1;
                }
            }
        }
    }
    result.forms = forms.len();
    result
}

fn start_trial(seed: u64, variant: Mode, swap: bool) -> (Db, Sim) {
    let db = Db::new(seed, variant, swap);
    let mut s = db.open();
    let start = s.world.start;
    s.run_until(start.plus_days(28)).unwrap();
    s.god(
        vec![8],
        vec![GodOp::SetJob {
            profession: None,
            wage_uah: 0.,
        }],
        "Увольнение",
    )
    .unwrap();
    assert_eq!(s.world.residents[&8].wage_minor, 0);
    (db, s)
}

fn trial(seed: u64, variant: Mode, swap: bool) {
    let (_db, mut s) = start_trial(seed, variant, swap);
    let start = s.world.start;
    for days in [91, 730] {
        s.run_until(start.plus_days(days)).unwrap();
        let events = s.store.load_events().unwrap();
        let m = measure(&events);
        if variant == Mode::Off {
            assert_eq!(m.changes, 0);
        }
        let rate = m.returns as f64 * 100. * MIN_PER_WEEK as f64 / (7 * days * MIN_PER_DAY) as f64;
        println!(
            "PAIR {seed} {variant:?} {swap} {days} {} {} {} {} {} {} {} {} {} {:.6}",
            m.sessions,
            m.minutes,
            m.spent,
            m.loops,
            m.forms,
            m.goal_sessions,
            m.returns,
            m.changes,
            m.pivots,
            rate
        );
    }
}

#[test]
#[ignore = "explicit protocol: full 2-year paired worlds; run with --ignored --nocapture"]
fn paired_worlds() {
    let (first, n) = match std::env::var("AIWORLD_SERIES").as_deref() {
        Ok("test") => (17201, 12),
        Ok("names") => return name_controls(),
        _ => (17101, 4),
    };
    for seed in first..first + n {
        for variant in [Mode::Off, Mode::Memory, Mode::Focus] {
            trial(seed, variant, false);
            trial(seed, variant, true);
        }
    }
}

#[derive(Debug, PartialEq)]
struct Step(SimTime, u32, String, bool);

struct Run {
    returns: u32,
    steps: Vec<Step>,
    first_tag: usize,
    checked: usize,
    proposed: usize,
}

fn observe(seed: u64, variant: Mode, swap: bool) -> Run {
    let (_db, mut s) = start_trial(seed, variant, swap);
    s.run_until(s.world.start.plus_days(91)).unwrap();
    let events = s.store.load_events().unwrap();
    let mut run = Run {
        returns: measure(&events).returns,
        steps: vec![],
        first_tag: usize::MAX,
        checked: 0,
        proposed: 0,
    };
    let mut w = World::default();
    for (t, event) in &events {
        if let Event::ActionResolved {
            id,
            intent,
            actions,
        } = event
        {
            for a in actions {
                if intent.contains(" · [личное #") {
                    run.first_tag = run.first_tag.min(run.steps.len());
                }
                // Ignore prose, including all names in dialogue.
                let kind = match &a.primitive {
                    Primitive::Leisure { choice } => {
                        format!("{}:{}", choice.activity, choice.subject)
                    }
                    Primitive::SpendTime { activity, .. } => format!("time:{activity:?}"),
                    other => serde_json::to_value(other).unwrap()["kind"]
                        .as_str()
                        .unwrap()
                        .to_string(),
                };
                run.steps.push(Step(*t, *id, kind, a.ok));
                // Replay the same pre-action state and accepted leisure
                // candidate twice. Only the name on the owner copy changes.
                if variant == Mode::Off
                    && !swap
                    && *id <= 8
                    && a.ok
                    && matches!(a.primitive, Primitive::Leisure { .. })
                {
                    let r = &w.residents[id];
                    let mut renamed = r.clone();
                    renamed.name = w.residents[&(9 - *id)].name.clone();
                    let selected = suggest(&w, r, *t, Mode::Focus, a);
                    assert_eq!(selected, suggest(&w, &renamed, *t, Mode::Focus, a));
                    run.checked += 1;
                    run.proposed += usize::from(selected.is_some());
                }
            }
        }
        if variant == Mode::Off && !swap {
            w.apply(*t, event);
        }
    }
    run
}

fn name_controls() {
    for seed in 17301..=17396 {
        let mut counts = vec![];
        let mut first = vec![];
        let mut checks = 0;
        let mut proposals = 0;
        for mode in [Mode::Off, Mode::Focus] {
            let a = observe(seed, mode, false);
            let b = observe(seed, mode, true);
            counts.extend([a.returns, b.returns]);
            let n = a
                .steps
                .iter()
                .zip(&b.steps)
                .position(|(x, y)| x != y)
                .unwrap_or_else(|| a.steps.len().min(b.steps.len()));
            if seed == 17301 {
                println!(
                    "FIRST {mode:?} {} {:?} <> {:?}",
                    n + 1,
                    a.steps.get(n),
                    b.steps.get(n)
                );
            }
            let same = n == a.steps.len() && n == b.steps.len();
            first.push(if same {
                "same"
            } else if n < a.first_tag.min(b.first_tag) {
                "before"
            } else if n == a.first_tag.min(b.first_tag) {
                "tag"
            } else {
                "after"
            });
            checks += a.checked;
            proposals += a.proposed;
        }
        println!(
            "NAMES {seed} {} {} {} {} {} {} {checks} {proposals}",
            counts[0], counts[1], counts[2], counts[3], first[0], first[1]
        );
    }
}
