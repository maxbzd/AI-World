//! One constrained search at the resident's own weekly turn. This module
//! receives no World, Store, other people's histories, outcomes or seeds.
use aiworld_core::{
    mind::{
        Brain, BusinessRequest, CacheMode, DecomposeRequest, Mind, ReflectRequest, ReflectResponse,
        ResidentView, SocialRequest,
    },
    mock::MockMind,
    model::{Activity, Primitive, Tier, WakeReason},
    rng::fnv1a,
    society::Metric,
};
use anyhow::Result;
use serde::Serialize;
use std::sync::{Arc, Mutex};

pub const GYM: &str = "gym_membership_month";
pub const CAP: usize = 32;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Ord, PartialOrd, Serialize)]
pub enum Op {
    Search,
    Extra,
    Pass,
    Train,
    Read,
    Greet,
}

impl Op {
    fn action(self, v: &ResidentView) -> Option<Primitive> {
        use Op::*;
        Some(match self {
            Search => Primitive::SpendTime {
                activity: Activity::JobSearch,
                minutes: 120,
            },
            Extra => Primitive::SpendTime {
                activity: Activity::WorkExtra,
                minutes: 120,
            },
            Pass => Primitive::Buy {
                category: GYM.into(),
                tier: Tier::Budget,
                seller: None,
            },
            Train => Primitive::SpendTime {
                activity: Activity::Exercise,
                minutes: 120,
            },
            Read => Primitive::SpendTime {
                activity: Activity::Study,
                minutes: 60,
            },
            Greet => Primitive::Say {
                to: v.nearby.iter().find(|x| x.closeness < 0.4)?.id,
                text: "Как вы обычно проводите выходные?".into(),
            },
        })
    }

    fn minutes(self) -> i32 {
        match self {
            Self::Pass => 20,
            Self::Read => 60,
            Self::Greet => 10,
            _ => 120,
        }
    }
}

#[derive(Debug, Serialize, PartialEq)]
pub struct Path {
    pub steps: Vec<Op>, // Conditional, never an execution right.
    pub blocked: Option<&'static str>,
    pub slot: usize,
    pub minus_coverage: i32,
    pub estimated_minutes: i32,
    pub estimated_uah: i32,
}
#[derive(Debug, Default, Serialize, PartialEq)]
pub struct Search {
    pub paths: Vec<Path>,
    pub slots: usize,
    pub choice: Option<Op>,
}
impl Search {
    pub fn first_slot(&self, pattern: &[Op]) -> Option<usize> {
        if pattern.is_empty() {
            return None;
        }
        self.paths
            .iter()
            .filter(|x| x.blocked.is_none())
            .find_map(|p| {
                p.steps
                    .windows(pattern.len())
                    .position(|w| w == pattern)
                    .map(|i| p.slot - p.steps.len() + i + pattern.len())
            })
    }
}

/// Conditional backward chaining. No prediction of a random wage, quote or
/// acceptance. The nominal 500 UAH is a budget-tier estimate, not a receipt.
pub fn search(v: &ResidentView, cap: usize) -> Search {
    use Op::*;
    let mut out = self::Search::default();
    let Some(g) = v
        .society
        .strategy
        .as_ref()
        .filter(|g| !g.overdue && g.current < g.plan.target)
    else {
        return out;
    };
    let job = v.job.is_some();
    let gym = v.owns.iter().any(|o| o == GYM);
    let mut offer = |steps: Vec<Op>, coverage: i32, blocked: Option<&'static str>| {
        if steps.is_empty() || steps.len() > 4 || out.slots + steps.len() > cap.min(CAP) {
            return;
        }
        out.slots += steps.len();
        let price = if steps.contains(&Pass) { 500 } else { 0 };
        let mut minutes = steps.iter().map(|x| x.minutes()).sum();
        // A recent failed search belongs to this resident. It adds no actual time.
        if steps.contains(&Search)
            && v.diary
                .iter()
                .rev()
                .take(4)
                .any(|line| line.contains("nothing came of it"))
        {
            minutes += 120;
        }
        let blocked = blocked.or_else(|| (v.energy < 20.).then_some("low_energy"));
        out.paths.push(Path {
            estimated_minutes: minutes,
            estimated_uah: price,
            minus_coverage: -coverage,
            steps,
            slot: out.slots,
            blocked,
        });
    };
    let paid = |mut rest: Vec<Op>| {
        if v.cash_uah < 500. {
            rest.insert(0, Extra);
            if !job {
                rest.insert(0, Search);
            }
        }
        rest
    };
    match g.plan.metric {
        Metric::Cash => {
            offer(vec![Extra], 100, (!job).then_some("no_work"));
            if !job {
                offer(vec![Search, Extra], 50, None);
            }
        }
        Metric::Fitness => {
            // Two hours of ordinary training are always an alternative to a purchase.
            let gap = (g.plan.target as f32 - v.fitness).max(0.01);
            let progress = |gain: f32| (100. * (gain / gap).min(1.)) as i32;
            offer(vec![Train], progress(if gym { 2.4 } else { 0.8 }), None);
            let blocked = if gym {
                Some("already_owned")
            } else if v.cash_uah < 500. {
                Some("budget_estimate")
            } else {
                None
            };
            offer(vec![Pass], progress(0.5), blocked);
            if !gym {
                let path = paid(vec![Pass, Train]);
                // Longer plans are discounted by the number of remaining windows.
                let score = progress(2.9) / path.len() as i32;
                offer(path, score, None);
            }
        }
        Metric::Skill => offer(vec![Read], 0, None), // no promise about general skill
        Metric::Friends => offer(
            vec![Greet],
            0,
            (!v.nearby.iter().any(|n| n.closeness < 0.4)).then_some("no_peer"),
        ),
    }
    out.choice = out
        .paths
        .iter()
        .filter(|p| p.blocked.is_none())
        .min_by_key(|p| {
            (
                p.minus_coverage,
                p.estimated_uah,
                p.estimated_minutes,
                p.slot,
            )
        })
        .map(|p| p.steps[0]);
    out
}

#[derive(Default, Serialize, PartialEq, Debug)]
pub struct Audit {
    pub slots: usize,
    pub calls: usize,
    pub blocked: usize,
    pub max_slots: usize,
    pub search_windows: usize,
    pub chosen: usize,
    pub job_then_income: usize,
    pub income_then_pass: usize,
    pub pass_then_train: usize,
    pub different: usize,
    pub input_hash: u64,
    pub decisions_hash: u64,
    #[serde(skip)]
    pub windows: Vec<serde_json::Value>,
}
pub type Trace = Arc<Mutex<Audit>>;
struct Planner(Option<Trace>);
pub fn brain(trace: Option<Trace>) -> Brain {
    Brain::new(Box::new(Planner(trace)), CacheMode::Record)
}
pub fn stock() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
impl Mind for Planner {
    // The runtime requires this source to keep native offline initiatives enabled.
    fn name(&self) -> &str {
        MockMind.name()
    }
    fn cacheable(&self) -> bool {
        false
    }
    fn social(&self, q: &SocialRequest) -> Result<f64> {
        MockMind.social(q)
    }
    fn decompose(&self, q: &DecomposeRequest) -> Result<Vec<Primitive>> {
        MockMind.decompose(q)
    }
    fn assess_business(&self, q: &BusinessRequest) -> Result<f64> {
        MockMind.assess_business(q)
    }
    fn reflect(&self, q: &ReflectRequest) -> Result<ReflectResponse> {
        let v = &q.view;
        let mut response = MockMind.reflect(q)?;
        let mut plan = self::Search::default();
        let mut chosen = false;
        let mut different = false;
        if q.reason == WakeReason::Weekly {
            plan = search(v, CAP);
            // Don't append another action: only elaborate the strategy slot
            // selected by MockMind, never a reply, obligation, invitation or refusal.
            if let Some(op) = plan.choice
                && let Some(g) = &v.society.strategy
                && let [intent] = response.intents.as_slice()
                && matches!(
                    intent.as_str(),
                    "Отстаю от плана, выделю больше времени." | "Продолжу двигаться к цели."
                )
                && let [group] = response.actions.as_mut_slice()
                && let [p] = group.as_mut_slice()
                && matches!(
                    (&g.plan.metric, &*p),
                    (
                        Metric::Cash,
                        Primitive::SpendTime {
                            activity: Activity::JobSearch | Activity::WorkExtra,
                            ..
                        }
                    ) | (
                        Metric::Skill,
                        Primitive::SpendTime {
                            activity: Activity::Study,
                            ..
                        }
                    ) | (
                        Metric::Fitness,
                        Primitive::SpendTime {
                            activity: Activity::Exercise,
                            ..
                        }
                    )
                )
                && let Some(new) = op.action(v)
            {
                chosen = true;
                different = *p != new;
                *p = new;
            }
        }
        if let Some(trace) = &self.0 {
            use aiworld_core::rng::mix;
            let mut t = trace.lock().unwrap();
            t.calls += 1;
            t.input_hash = mix(t.input_hash, fnv1a(&serde_json::to_vec(q)?));
            t.decisions_hash = mix(
                t.decisions_hash,
                fnv1a(&serde_json::to_vec(&(&plan, &response))?),
            );
            t.slots += plan.slots;
            t.max_slots = t.max_slots.max(plan.slots);
            t.search_windows += usize::from(plan.slots > 0);
            t.blocked += plan.paths.iter().filter(|p| p.blocked.is_some()).count();
            t.job_then_income += usize::from(plan.first_slot(&[Op::Search, Op::Extra]).is_some());
            t.income_then_pass += usize::from(plan.first_slot(&[Op::Extra, Op::Pass]).is_some());
            t.pass_then_train += usize::from(plan.first_slot(&[Op::Pass, Op::Train]).is_some());
            t.chosen += usize::from(chosen);
            t.different += usize::from(different);
            if plan.slots > 0 {
                let record = serde_json::json!({"call":t.calls,"id":v.id,"input":fnv1a(&serde_json::to_vec(q)?),"goal":v.society.strategy,"plan":plan,"chosen":chosen,"changed":different});
                t.windows.push(record);
            }
        }
        Ok(response)
    }
}
