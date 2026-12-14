//! Long-horizon preferences, not a planner or resolver. Feed a committed, ordered
//! stream per resident. Save the small fold beside its world, never in a prompt.
//! Only the owner sees the presentation; free wording stays in their Agenda.
use crate::{
    events::Event,
    initiatives::{Action, Record},
    life::Change,
    mind::ResidentView,
    model::{Activity, Delta, Primitive, ResidentId, ResolvedAction, Stat},
    time::{MIN_PER_DAY, SimTime},
};
use serde::{Deserialize, Serialize};

/// Independent axes, not exclusive resident types. A strong second interest
/// still gets a vote when the resident has made a commitment elsewhere.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Motive {
    Mastery,
    Connection,
    Security,
    Creation,
    Calm,
}

use Motive::*;
pub const MOTIVES: [Motive; 5] = [Mastery, Connection, Security, Creation, Calm];

/// Deliberately narrow: never weight a reply, another person's consent,
/// a transaction, sleep, or an unfamiliar action.
fn direction(p: &Primitive) -> Option<Motive> {
    match p {
        Primitive::SpendTime { activity, .. } => match activity {
            Activity::Study => Some(Mastery),
            Activity::Socialize => Some(Connection),
            Activity::JobSearch | Activity::WorkExtra => Some(Security),
            Activity::Relax | Activity::Exercise => Some(Calm),
            Activity::Sleep => None,
        },
        Primitive::Leisure { choice } => match choice.activity.as_str() {
            "book" | "course" | "video" | "practice" | "mentor" | "conference" => Some(Mastery),
            "party" => Some(Connection),
            "walk" | "sport" | "games" | "series" => Some(Calm),
            _ => None,
        },
        Primitive::StudyLanguage { .. } => Some(Mastery),
        Primitive::CreateWork { .. }
        | Primitive::Initiative {
            action: Action::Work { .. },
        } => Some(Creation),
        _ => None,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Slot {
    Optional,
    Player,
    Required,
}

/// Read-only explanation. The step is a suggestion, not a new scheduled task.
#[derive(Debug, PartialEq, Eq)]
pub struct Focus<'a> {
    pub motive: Motive,
    pub goal: &'a str,
    pub step: &'a str,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Outlook<'a> {
    pub focus: Option<Focus<'a>>,
    pub reason: &'static str,
    scores: [u8; 5],
}

impl Outlook<'_> {
    pub fn strength(&self, motive: Motive) -> u8 {
        self.scores[motive as usize]
    }

    /// For the caller's *already eligible* menu only. Keep player turns and
    /// required decisions outside the lottery. A zero weight stays zero.
    pub fn weight(&self, slot: Slot, action: &Primitive, base: f64) -> f64 {
        if !base.is_finite() || base <= 0. {
            return 0.;
        }
        let Some(motive) = direction(action).filter(|_| slot == Slot::Optional) else {
            return base;
        };
        let bonus = if self.focus.as_ref().is_some_and(|f| f.motive == motive) {
            15
        } else {
            0
        };
        let percent = 80 + 2 * u16::from(self.strength(motive)) / 5 + bonus;
        (base * (f64::from(percent) / 100.)).min(f64::MAX)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
struct Aim {
    motive: Motive,
    /// None = a broad aspiration, Some = an owner's active, private plan.
    plan: Option<u32>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
enum Reason {
    Inclination,
    Undecided,
    Chosen,
    Paused,
    Closed,
    Setbacks,
    Shortage,
    Default,
    Progress,
}

impl Reason {
    fn label(self) -> &'static str {
        match self {
            Self::Inclination => "Заметно выделяется один долгосрочный интерес",
            Self::Undecided => "Пока нет явного приоритета",
            Self::Chosen => "В центре внимания мой личный план",
            Self::Paused => "Пока хочу оставить время свободным",
            Self::Closed => "Личный план больше не активен",
            Self::Setbacks => "Несколько недель без результата: пересмотр приоритетов",
            Self::Shortage => "Нехватка денег повторяется не первый месяц",
            Self::Default => "После списания долга нужно восстановить устойчивость",
            Self::Progress => "Подтверждённый прогресс выделил новый интерес",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
struct Setbacks {
    first_day: i64,
    count: u8,
}

/// Private checkpoint from the game, not a model response. No biography,
/// partner ids, private text, unbounded histories or cached random choices.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Ambitions {
    owner: ResidentId,
    last_start: SimTime,
    through: SimTime,
    serial: u64,
    baseline: [u8; 5],
    experience: [i8; 5],
    last_day: [Option<i64>; 5],
    aim: Option<Aim>,
    reason: Reason,
    failures: Option<Setbacks>,
    shortage_day: Option<i64>,
}

fn check_view(v: &ResidentView, now: SimTime) -> Result<(), &'static str> {
    if v.id == 0 || v.date != now.date_string() {
        return Err("Нужен текущий снимок жителя");
    }
    Ok(())
}

fn private_plan(v: &ResidentView, id: u32) -> Option<&crate::agenda::Plan> {
    v.plans.iter().find(|p| p.id == id && p.to.is_none())
}

impl Ambitions {
    /// Initialise once, from the resident's own view at a known simulation time.
    pub fn new(v: &ResidentView, now: SimTime) -> Result<Self, &'static str> {
        check_view(v, now)?;
        let t = v.traits;
        let [open, diligent, social, kind, anxious] = [
            t.openness,
            t.conscientiousness,
            t.extraversion,
            t.agreeableness,
            t.neuroticism,
        ]
        .map(|x| if x.is_finite() { x.clamp(0., 1.) } else { 0.5 });
        let bond = v
            .people
            .iter()
            .filter(|p| p.id != v.id)
            .map(|p| p.closeness)
            .filter(|x| x.is_finite())
            .fold(0., f32::max)
            .min(1.);
        let mut state = Self {
            owner: v.id,
            last_start: now,
            through: now,
            serial: 0,
            baseline: [
                65. * open + 35. * diligent,
                45. * kind + 40. * social + 15. * bond,
                55. * diligent + 45. * anxious,
                55. * open + 30. * social + 15. * (1. - anxious),
                45. * (1. - social) + 30. * (1. - open) + 25. * anxious,
            ]
            .map(|x| x.round() as u8),
            experience: [0; 5],
            last_day: [None; 5],
            aim: None,
            reason: Reason::Undecided,
            failures: None,
            shortage_day: None,
        };
        if let Some(m) = state.leader(None) {
            state.switch(Some(m), Reason::Inclination);
        }
        Ok(state)
    }

    fn scores(&self) -> [u8; 5] {
        std::array::from_fn(|i| {
            (i16::from(self.baseline[i]) + i16::from(self.experience[i])).clamp(0, 100) as u8
        })
    }

    fn leader(&self, except: Option<Motive>) -> Option<Motive> {
        let scores = self.scores();
        let eligible = MOTIVES.into_iter().filter(|m| Some(*m) != except);
        let best = eligible.clone().max_by_key(|&m| scores[m as usize])?;
        let score = scores[best as usize];
        let clear = eligible
            .filter(|&m| m != best)
            .all(|m| score >= scores[m as usize] + 4);
        (score >= 60 && clear).then_some(best)
    }

    fn switch(&mut self, motive: Option<Motive>, why: Reason) {
        self.aim = motive.map(|motive| Aim { motive, plan: None });
        self.reason = why;
        self.failures = None;
    }

    fn check(&self, v: &ResidentView, now: SimTime) -> Result<(), &'static str> {
        if v.id != self.owner || now < self.through {
            return Err("Чужой житель или снимок из прошлого");
        }
        check_view(v, now)
    }

    /// Explicit choice of a freely worded private plan and its meaning.
    /// None = a period without a big goal. Never edits the plan itself.
    pub fn follow(
        &mut self,
        v: &ResidentView,
        now: SimTime,
        plan: Option<(u32, Motive)>,
    ) -> Result<(), &'static str> {
        self.check(v, now)?;
        if let Some((id, motive)) = plan {
            private_plan(v, id).ok_or("Нет такого личного плана")?;
            self.aim = Some(Aim {
                plan: Some(id),
                motive,
            });
            self.reason = Reason::Chosen;
            self.failures = None;
        } else {
            self.switch(None, Reason::Paused);
        }
        self.last_start = now;
        self.through = now;
        Ok(())
    }

    /// Reads current wording directly from Agenda. A closed or missing plan
    /// does not leave behind a bonus, a stale instruction or a copy of its text.
    pub fn outlook<'a>(
        &self,
        v: &'a ResidentView,
        now: SimTime,
    ) -> Result<Outlook<'a>, &'static str> {
        self.check(v, now)?;
        let focus = self.aim.and_then(|Aim { motive, plan }| {
            let (goal, step) = match plan {
                Some(id) => {
                    let p = private_plan(v, id)?;
                    (p.goal.as_str(), p.next.as_str())
                }
                None => match motive {
                    Mastery => ("Овладеть ремеслом", "Разобрать новый приём"),
                    Connection => ("Быть ближе к своим людям", "Выделить время на общение"),
                    Security => (
                        "Обрести финансовую устойчивость",
                        "Посмотреть варианты заработка",
                    ),
                    Creation => ("Довести свою идею до результата", "Испытать часть замысла"),
                    Calm => ("Жить в спокойном ритме", "Оставить время для прогулки"),
                },
            };
            let recent = self
                .failures
                .is_some_and(|s| now.0.div_euclid(MIN_PER_DAY).saturating_sub(s.first_day) <= 90);
            let step = if plan.is_none() && recent {
                match motive {
                    Mastery => "Разбить упражнение на части",
                    Connection => "Сменить формат общения",
                    Security => "Сравнить другие варианты работы",
                    Creation => "Испытать более простую версию",
                    Calm => "Подобрать другой способ отдохнуть",
                }
            } else {
                step
            };
            Some(Focus { motive, goal, step })
        });
        let reason = if self.aim.is_some() && focus.is_none() {
            Reason::Closed
        } else {
            self.reason
        };
        Ok(Outlook {
            focus,
            reason: reason.label(),
            scores: self.scores(),
        })
    }

    /// Feed only committed events, in ascending stable journal sequence (starting at 1).
    /// A bundle is not observable until all its minutes have elapsed. Retry a
    /// future entry before advancing the owner's stream. Ignored events return false.
    pub fn observe(&mut self, seq: u64, at: SimTime, event: &Event, now: SimTime) -> bool {
        // A calendar charge can fall inside a prior session. Keep its start
        // separate from the watermark of already known outcomes.
        if event.subject() != Some(self.owner)
            || seq <= self.serial
            || at > now
            || at < self.last_start
            || now < self.through
        {
            return false;
        }
        let mut end = at;
        let mut results = [None; 5];
        let mut closed = false;
        match event {
            Event::Distress { .. } | Event::BankMonthly { .. } | Event::Defaulted { .. } => {
                if matches!(event, Event::BankMonthly { missed, .. } if missed.is_empty()) {
                    return false;
                }
                let day = at.0.div_euclid(MIN_PER_DAY);
                let first = self.shortage_day.get_or_insert(day);
                let gap = day.saturating_sub(*first);
                if matches!(event, Event::Defaulted { .. }) {
                    self.switch(Some(Security), Reason::Default);
                    self.shortage_day = None;
                } else if gap > 100 {
                    *first = day;
                } else if gap >= 28 {
                    self.switch(Some(Security), Reason::Shortage);
                    self.shortage_day = None;
                }
            }
            Event::StudyMonthly { .. } => results[Mastery as usize] = Some(true),
            Event::WorkMonthly {
                finished_quality: Some(q),
                ..
            } if q.is_finite() => {
                results[Creation as usize] = Some(true);
            }
            Event::ActionResolved { actions, .. } => {
                for a in actions {
                    let Some(finish) = end.0.checked_add(a.minutes) else {
                        return false;
                    };
                    if a.minutes < 0 || finish > now.0 {
                        return false;
                    }
                    end = SimTime(finish);
                    if let Primitive::Review { id, next: None, .. } = a.primitive {
                        closed |= a.ok && self.aim.and_then(|x| x.plan) == Some(id);
                    }
                    if let Some((m, success)) = outcome(self.owner, at, a) {
                        // A real gain outweighs a failed attempt in the same bundle.
                        results[m as usize] = Some(success || results[m as usize].unwrap_or(false));
                    }
                }
                if !closed && results.iter().all(Option::is_none) {
                    return false;
                }
            }
            // No thoughts, prompts, mood drift or unconfirmed proposals.
            _ => return false,
        }
        end = end.max(self.through);
        let day = end.0.div_euclid(MIN_PER_DAY);
        let previous = self.aim.map(|a| a.motive);
        for m in MOTIVES {
            let i = m as usize;
            if let Some(success) = results[i]
                && self.last_day[i] != Some(day)
            {
                self.last_day[i] = Some(day);
                self.experience[i] = self.experience[i]
                    .saturating_add(if success { 2 } else { -4 })
                    .clamp(-20, 20);
            } else if results[i] == Some(false) {
                // Cap the day's setbacks too. A later real success still
                // interrupts the streak even if it earns no additional points.
                results[i] = None;
            }
        }
        if closed {
            self.switch(None, Reason::Closed);
        } else if let Some(m) = previous
            && let Some(success) = results[m as usize]
        {
            self.reconsider(day, success, m);
        } else if previous.is_none()
            && self.reason != Reason::Paused
            && let Some(m) = self.leader(None)
            && results[m as usize] == Some(true)
        {
            self.switch(Some(m), Reason::Progress);
        }
        self.serial = seq;
        self.last_start = at;
        self.through = end;
        true
    }

    fn reconsider(&mut self, day: i64, success: bool, motive: Motive) {
        if success {
            self.failures = None;
            return;
        }
        let streak = self.failures.get_or_insert(Setbacks {
            first_day: day,
            count: 0,
        });
        let span = day.saturating_sub(streak.first_day);
        if span > 90 {
            *streak = Setbacks {
                first_day: day,
                count: 1,
            };
        } else {
            streak.count = streak.count.saturating_add(1);
            if streak.count >= 3 && span >= 14 {
                self.switch(self.leader(Some(motive)), Reason::Setbacks);
            }
        }
    }
}

/// For an executed action, look at the owner's structured effects, never at
/// the note or another resident's deltas. "Spent time" is not "found a job".
fn outcome(owner: ResidentId, at: SimTime, a: &ResolvedAction) -> Option<(Motive, bool)> {
    // A meeting can influence a person's own social outlook. This does
    // not make the meeting an action this layer can rank or consent to.
    if let Primitive::Meet { who: peer, .. } = a.primitive {
        return a.effects.iter().find_map(|(who, d)| match d {
            Delta::Relation { with, d }
                if a.ok
                    && a.minutes > 0
                    && *who == owner
                    && *with == peer
                    && peer != owner
                    && d.is_finite()
                    && *d != 0. =>
            {
                Some((Connection, *d > 0.))
            }
            _ => None,
        });
    }
    let m = direction(&a.primitive)?;
    if !a.ok {
        return Some((m, false));
    }
    if a.minutes <= 0 {
        return None;
    }
    let mut searched = false;
    for (who, delta) in &a.effects {
        if *who != owner {
            continue;
        }
        match (&a.primitive, delta) {
            (
                Primitive::Initiative {
                    action: Action::Work { id, .. },
                },
                Delta::Initiative { record },
            ) => {
                if let Record::Save {
                    card,
                    step: Some(s),
                } = record.as_ref()
                    && card.id == *id
                    && (card.owner == owner || card.partner == Some(owner))
                    && card.created <= at
                    && card.updated == at
                    && s.who == owner
                    && s.at == at
                {
                    return Some((Creation, s.passed));
                }
            }
            (
                Primitive::SpendTime {
                    activity: Activity::Study,
                    ..
                }
                | Primitive::Leisure { .. },
                Delta::Life { record },
            ) => {
                if let Change::Session { entry, .. } = record.as_ref()
                    && entry.at == at
                    && entry.change.is_finite()
                    && entry.minutes > 0
                    && entry.minutes == a.minutes
                    && match &a.primitive {
                        Primitive::Leisure { choice } => {
                            entry.activity == choice.activity
                                && (m != Mastery || entry.subject == choice.subject)
                        }
                        _ => entry.activity == "book",
                    }
                {
                    if m == Mastery {
                        return Some((m, entry.change > 0.01));
                    }
                    if m == Calm {
                        return Some((m, true));
                    }
                }
            }
            (Primitive::StudyLanguage { .. }, Delta::Language { d, .. })
                if d.is_finite() && *d > 0. =>
            {
                return Some((m, true));
            }
            (
                Primitive::SpendTime {
                    activity: Activity::JobSearch,
                    ..
                },
                Delta::Stat {
                    stat: Stat::Energy,
                    d,
                },
            ) if d.is_finite() && *d < 0. => searched = true,
            (
                Primitive::SpendTime {
                    activity: Activity::JobSearch,
                    ..
                },
                Delta::SetJob {
                    profession: Some(_),
                    ..
                },
            ) => return Some((m, true)),
            (
                Primitive::SpendTime {
                    activity: Activity::WorkExtra,
                    ..
                },
                Delta::Cash { amount },
            ) if *amount > 0 => return Some((m, true)),
            (
                Primitive::SpendTime {
                    activity: Activity::Exercise | Activity::Relax,
                    ..
                },
                Delta::Stat {
                    stat: Stat::Fitness | Stat::Energy,
                    d,
                },
            ) if d.is_finite() && *d > 0. => return Some((m, true)),
            (_, Delta::Relation { d, .. }) if m == Connection && d.is_finite() && *d > 0. => {
                return Some((m, true));
            }
            (Primitive::CreateWork { .. }, Delta::StartWork { work })
                if work.published.is_none() =>
            {
                return Some((m, true));
            }
            _ => {}
        }
    }
    searched.then_some((Security, false))
}
