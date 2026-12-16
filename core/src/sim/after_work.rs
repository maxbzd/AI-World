//! Opt-in household requests inside Sim::run_until. Not a second planner
//! outside the game: one schedule, one ordered SQLite journal and one commit.
//! An offer is a note to a particular neighbour, not a generic chat (a normal
//! R6 message awards relationship points before anybody has done the work).
use super::{Sim, Task, TaskKind, weekly_phase};
use crate::{
    events::Event,
    life::{self, Change, Choice, Entry},
    model::{Delta, GodOp, Primitive, ResolvedAction},
    rng::{Rng, mix},
    time::{MIN_PER_DAY as DAY, MIN_PER_WEEK, SimTime},
    world::{Resident, World},
};
use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use std::cmp::Reverse;

mod book;
pub(super) use book::Book;
use book::Pending;
#[cfg(test)]
mod tests;

const ASK: i64 = 21 * 60;
const ANSWER: i64 = ASK + 10;
const WORK: i64 = ASK + 20;
const COST: i64 = 75;
const DONE: i64 = WORK + COST;
const THANKS: i64 = DONE + 10;
const TALK: i64 = 5;

fn day(t: SimTime) -> i64 {
    t.0.div_euclid(DAY)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default, Serialize, Deserialize, clap::ValueEnum)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    #[default]
    Off,
    /// Own evenings without requesting anyone's time.
    Personal,
    Fixed,
    Flex,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Job {
    day: i64,
    owner: u32,
    helper: u32,
    city: String,
    district: String,
    mode: Mode,
}
impl Job {
    fn last(&self) -> i64 {
        self.day + if self.mode == Mode::Flex { 2 } else { 0 }
    }
    fn contains(&self, id: u32) -> bool {
        id == self.owner || id == self.helper
    }
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Stage {
    Ask,
    Yes,
    No,
    Start,
    Done,
    Thanks,
    Stop,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    None,
    Choice,
    Occupied,
    Ill,
    Moved,
    Away,
    Covered,
    Expired,
    Switched,
    Relationship,
}
impl Reason {
    fn label(self) -> &'static str {
        match self {
            Self::Choice => "оставлю вечер себе",
            Self::Occupied => "на это время уже есть планы",
            Self::Ill => "болезнь",
            Self::Moved => "смена адреса",
            Self::Away => "нет на месте",
            Self::Covered => "уже сделано",
            Self::Expired => "срок истёк",
            Self::Switched => "режим изменился",
            Self::Relationship => "нет прежнего доверия",
            Self::None => "",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Receipt {
    Personal,
    Help {
        job: Job,
        stage: Stage,
        reason: Reason,
    },
}
impl Receipt {
    fn actor(&self) -> u32 {
        let Self::Help { job, stage, .. } = self else {
            unreachable!("not a dialogue")
        };
        match stage {
            Stage::Yes | Stage::No | Stage::Start => job.helper,
            _ => job.owner,
        }
    }
    fn minutes(&self) -> i64 {
        if matches!(
            self,
            Self::Help {
                stage: Stage::Ask | Stage::Yes | Stage::No | Stage::Thanks,
                ..
            }
        ) {
            TALK
        } else {
            0
        }
    }
    fn description(&self) -> String {
        let Self::Help { job, stage, reason } = self else {
            return String::new();
        };
        let (o, h) = (job.owner, job.helper);
        let until = SimTime(job.last() * DAY + WORK);
        let offer = match job.mode {
            Mode::Flex => format!("в один из трёх вечеров, не позднее {until}"),
            _ => format!("{until}"),
        };
        match stage {
            Stage::Ask => format!(
                "#{o} → #{h}: поможешь разобрать бельё {offer}? Это 75 минут без оплаты. Можно отказаться."
            ),
            Stage::Yes => format!("#{h} → #{o}: да, могу {offer}."),
            Stage::No => format!("#{h} → #{o}: нет, {}.", reason.label()),
            Stage::Start => format!("#{h}: разобрать бельё для #{o} · 75 минут без оплаты"),
            Stage::Done => format!("#{h} помогает с бельём для #{o} · 75 минут завершены"),
            Stage::Stop => format!("Просьба #{o} к #{h} закрыта: {}.", reason.label()),
            Stage::Thanks => format!("#{o} → #{h}: спасибо за помощь с бельём!"),
        }
    }
    pub(crate) fn conversation(&self, at: SimTime) -> Option<Entry> {
        (self.minutes() > 0).then(|| Entry {
            at,
            activity: "household".into(),
            subject: "".into(),
            note: self.description(),
            minutes: self.minutes(),
            change: 0.,
        })
    }
    fn delta(&self) -> Delta {
        life::delta(Change::AfterWork {
            receipt: Box::new(self.clone()),
        })
    }
    fn effects(&self) -> Vec<(u32, Delta)> {
        let Self::Help { job, stage, .. } = self else {
            unreachable!("not a dialogue")
        };
        let mut fx = vec![(self.actor(), self.delta())];
        for id in [job.owner, job.helper] {
            fx.push((
                id,
                Delta::Remember {
                    text: self.description(),
                },
            ));
        }
        if *stage == Stage::Thanks {
            fx.push((
                job.owner,
                Delta::Relation {
                    with: job.helper,
                    d: 0.02,
                },
            ));
        }
        fx
    }
}

fn local(r: &Resident, t: SimTime) -> bool {
    life::available(r, t) && r.age(t) >= 18 && !r.real && r.away_now(t).is_none()
}
fn ill(r: &Resident) -> bool {
    r.body.health < 25. || !r.conditions.is_empty()
}
fn tie(a: &Resident, b: &Resident) -> f32 {
    a.relations
        .get(&b.id)
        .copied()
        .unwrap_or(0.)
        .min(b.relations.get(&a.id).copied().unwrap_or(0.))
}
fn shift(r: &Resident, t: SimTime) -> i64 {
    r.occupation.as_ref().map_or_else(
        || {
            if r.profession.is_some() && t.weekday() < 5 {
                480
            } else {
                0
            }
        },
        |job| job.schedule.minutes(t),
    )
}
fn budget(w: &World, r: &Resident, t: SimTime) -> i64 {
    let minor = r
        .children
        .iter()
        .any(|c| w.residents.get(c).is_some_and(|b| b.alive && b.age(t) < 18));
    DAY - 480
        - 120
        - 75
        - shift(r, t)
        - if minor { 90 } else { 0 }
        - if r.studying.is_some() && t.weekday() < 5 {
            150
        } else {
            0
        }
}
fn interest(w: &World, r: &Resident) -> Option<&'static str> {
    if let Some(hobbies) = r
        .portrait
        .as_ref()
        .map(|p| &p.daily_life.hobbies)
        .filter(|h| !h.is_empty())
    {
        // Match catalogue IDs or exact localised labels. Do not reinterpret
        // an unrecognised free-text hobby as somebody else's preference.
        return hobbies.iter().find_map(|h| {
            let key = h.trim().to_lowercase();
            life::SUBJECTS
                .iter()
                .find(|s| s.0 == key || s.1.to_lowercase() == key)
                .map(|s| s.0)
        });
    }
    // Uncast R6 residents have no portrait. A stable interest to try in the
    // simulation; don't insert it into their profile or call it self-reported.
    let choices = [
        "drawing",
        "music",
        "writing",
        "photo",
        "craft",
        "gardening",
        "dance",
        "singing",
    ];
    Some(choices[(mix(w.seed ^ 0x7712, r.id as u64) % choices.len() as u64) as usize])
}

#[derive(Copy, Clone, Debug, Eq, PartialEq)]
enum Plan {
    Quiet,
    Hobby,
    Walk,
    Free,
}

fn personal(w: &World, r: &Resident, t: SimTime) -> Plan {
    if !local(r, t)
        || ill(r)
        || r.body.energy < 20.
        || w.paths.get(&r.id).is_some_and(|p| p.fatigue >= 75.)
    {
        return Plan::Quiet;
    }
    let phase = mix(w.seed, mix(r.id as u64, day(t) as u64 / 14)) % 7;
    match (day(t) + phase as i64) % 7 {
        0 | 3 if interest(w, r).is_some() => Plan::Hobby,
        0 | 1 | 5 => Plan::Walk,
        _ => Plan::Free,
    }
}
fn due(w: &World, id: u32, t: SimTime) -> bool {
    (day(t) + (mix(w.seed ^ 0x7711, id as u64) % 7) as i64) % 7 == 0
}

impl Sim {
    fn schedule_evening(&mut self, until: SimTime) {
        if self.after_work == Mode::Off {
            return;
        }
        let now = self.world.now;
        let next = [ASK, ANSWER, WORK, DONE, THANKS]
            .into_iter()
            .map(|m| now.next_periodic(m, DAY))
            .min()
            .unwrap();
        if next <= until {
            self.queue.push(Reverse(Task {
                at: next,
                kind: TaskKind::Evening,
                id: 0,
            }));
        }
    }

    pub(super) fn begin_evenings(&mut self, until: SimTime) -> Result<()> {
        // Changing mode cannot resurrect or silently reinterpret an old promise.
        let stale: Vec<_> = self
            .evenings
            .open
            .values()
            .filter(|p| p.job.mode != self.after_work)
            .map(|p| p.job.clone())
            .collect();
        for job in stale {
            self.note(&job, Stage::Stop, Reason::Switched)?;
        }
        self.schedule_evening(until);
        Ok(())
    }

    pub(super) fn after_work_tick(&mut self, until: SimTime) -> Result<()> {
        let t = self.world.now;
        if t.minute_of_day() == ASK && matches!(self.after_work, Mode::Fixed | Mode::Flex) {
            self.offer(t)?;
        }
        let pending: Vec<_> = self.evenings.open.values().cloned().collect();
        for p in pending {
            self.advance_request(t, &p)?;
        }
        if t.minute_of_day() == WORK {
            self.own_evening(t)?;
        }
        self.schedule_evening(until);
        Ok(())
    }

    fn note(&mut self, job: &Job, stage: Stage, reason: Reason) -> Result<()> {
        let receipt = Receipt::Help {
            job: job.clone(),
            stage,
            reason,
        };
        self.emit(
            self.world.now,
            Event::Effects {
                id: receipt.actor(),
                cause: receipt.description(),
                effects: receipt.effects(),
            },
        )
    }

    fn room(&self, id: u32, t: SimTime, n: i64, session: bool) -> bool {
        let w = &self.world;
        let Some(r) = w.residents.get(&id) else {
            return false;
        };
        let end = t.plus_minutes(n);
        let p = w.paths.get(&id);
        if !local(r, t)
            || ill(r)
            || t.minute_of_day() + n > DAY
            || t.minute_of_day() < 9 * 60 + shift(r, t)
            || budget(w, r, t) < n + self.evenings.used(id, t)
            || self.evenings.occupied(id, t, end)
            || p.is_some_and(|p| {
                p.pending.is_some()
                    || p.booking
                        .as_ref()
                        .is_some_and(|b| b.when < end && b.when.plus_minutes(90) > t)
            })
            || r.wake_at.is_some_and(|when| when >= w.now && when < end)
            || w.agendas
                .get(&id)
                .is_some_and(|a| a.active.iter().any(|x| x.due >= w.now && x.due < end))
        {
            return false;
        }
        // Do not crowd out tomorrow's normal choice (including invitations):
        // a leisure session blocks the resident's next 24 hours in R6.
        !session
            || (p
                .and_then(|p| p.last_session)
                .is_none_or(|at| t.0 - at.0 >= DAY)
                && t.next_periodic(weekly_phase(id), MIN_PER_WEEK) >= t.plus_days(1))
    }

    fn possible(&self, id: u32, t: SimTime) -> bool {
        let w = &self.world;
        let r = &w.residents[&id];
        let first = SimTime(day(t) * DAY + WORK);
        let extra = if self.after_work == Mode::Flex { 2 } else { 0 };
        (0..=extra).any(|days| {
            let when = first.plus_days(days);
            self.evenings.may_help(id, day(when))
                && !due(w, id, when)
                && personal(w, r, when) == Plan::Free
                && self.room(id, when, COST, true)
                && (days != 0 || budget(w, r, t) >= self.evenings.used(id, t) + COST + TALK)
        })
    }

    fn offer(&mut self, t: SimTime) -> Result<()> {
        for owner in self.world.alive_ids() {
            let w = &self.world;
            let r = &w.residents[&owner];
            if !due(w, owner, t)
                || self.evenings.covered(owner, day(t))
                || !self.evenings.free_role(owner, t)
                || !self.room(owner, t, TALK, false)
                || personal(w, r, t) == Plan::Quiet
                || (personal(w, r, t) == Plan::Free
                    && self.room(owner, t.plus_minutes(WORK - ASK), COST, true))
            {
                continue;
            }
            // Pick from actual acquaintances, not from a global list of available labour.
            let helper = r
                .relations
                .keys()
                .copied()
                .filter(|&id| {
                    let Some(h) = w.residents.get(&id) else {
                        return false;
                    };
                    id != owner
                        && h.city == r.city
                        && h.district == r.district
                        && tie(h, r) > 0.
                        && self.evenings.free_role(id, t)
                        && !due(w, id, t)
                        && self.room(id, t.plus_minutes(ANSWER - ASK), TALK, false)
                        && self.possible(id, t)
                })
                .min_by_key(|&id| {
                    (
                        self.evenings.recent(id, day(t)),
                        Reverse((100. * tie(r, &w.residents[&id])) as i32),
                        mix(w.seed ^ day(t) as u64, id as u64),
                    )
                });
            if let Some(helper) = helper {
                let job = Job {
                    day: day(t),
                    owner,
                    helper,
                    city: r.city.clone(),
                    district: r.district.clone(),
                    mode: self.after_work,
                };
                self.note(&job, Stage::Ask, Reason::None)?;
            }
        }
        Ok(())
    }

    fn stale(&self, p: &Pending, t: SimTime) -> Option<Reason> {
        let w = &self.world;
        let job = &p.job;
        if let Some(cause) = p.invalid {
            return Some(cause);
        }
        for id in [job.owner, job.helper] {
            let Some(r) = w.residents.get(&id) else {
                return Some(Reason::Away);
            };
            if r.city != job.city || r.district != job.district {
                return Some(Reason::Moved);
            }
            if !local(r, t) {
                return Some(Reason::Away);
            }
            if ill(r) {
                return Some(Reason::Ill);
            }
        }
        if tie(&w.residents[&job.helper], &w.residents[&job.owner]) <= 0. {
            return Some(Reason::Relationship);
        }
        if day(t) > job.last() {
            return Some(Reason::Expired);
        }
        if p.stage != Stage::Done && self.evenings.covered(job.owner, job.day) {
            return Some(Reason::Covered);
        }
        None
    }

    fn advance_request(&mut self, t: SimTime, p: &Pending) -> Result<()> {
        let job = &p.job;
        let h = job.helper;
        if let Some(cause) = self.stale(p, t) {
            return self.note(job, Stage::Stop, cause);
        }
        match (p.stage, t.minute_of_day()) {
            (Stage::Ask, ANSWER) => {
                if !self.room(h, t, TALK, false) {
                    return self.note(job, Stage::Stop, Reason::Occupied);
                }
                if !self.possible(h, t) {
                    return self.note(job, Stage::No, Reason::Occupied);
                }
                let r = &self.world.residents[&h];
                let opinion = r.relations.get(&job.owner).copied().unwrap_or_default();
                let willingness =
                    (0.11 + 0.42 * r.traits.agreeableness + 0.24 * opinion + 0.002 * r.body.mood
                        - 0.13 * self.evenings.recent(h, day(t)) as f32)
                        .clamp(0.04, 0.92);
                let yes = Rng::keyed(
                    self.world.seed,
                    &[0x77, job.day as u64, h as u64, job.owner as u64],
                )
                .chance(willingness as f64);
                if yes {
                    self.note(job, Stage::Yes, Reason::None)
                } else {
                    self.note(job, Stage::No, Reason::Choice)
                }
            }
            (Stage::Yes, WORK) => {
                // A flexible promise is not a reservation of three evenings.
                // Each day the helper keeps the right to their own plans.
                if !due(&self.world, h, t)
                    && self.evenings.may_help(h, day(t))
                    && personal(&self.world, &self.world.residents[&h], t) == Plan::Free
                    && self.room(h, t, COST, true)
                {
                    let r = Receipt::Help {
                        job: job.clone(),
                        stage: Stage::Start,
                        reason: Reason::None,
                    };
                    if self.session(
                        h,
                        Choice {
                            activity: "chores".into(),
                            ..Choice::default()
                        },
                        r,
                    )? {
                        return Ok(());
                    }
                }
                if day(t) >= job.last() {
                    self.note(job, Stage::Stop, Reason::Expired)?;
                }
                Ok(())
            }
            (Stage::Start, DONE) => self.note(job, Stage::Done, Reason::None),
            (Stage::Done, THANKS) => {
                if self.room(job.owner, t, TALK, false) {
                    self.note(job, Stage::Thanks, Reason::None)
                } else {
                    self.note(job, Stage::Stop, Reason::Occupied)
                }
            }
            _ => Ok(()),
        }
    }

    fn own_evening(&mut self, t: SimTime) -> Result<()> {
        for id in self.world.alive_ids() {
            let w = &self.world;
            let r = &w.residents[&id];
            let (activity, subject, n) = match personal(w, r, t) {
                Plan::Walk => ("walk", "", 60),
                Plan::Hobby => ("practice", interest(w, r).unwrap(), 90),
                Plan::Free
                    if due(w, id, t)
                        && !self.evenings.covered(id, day(t))
                        && !self.evenings.open.contains_key(&id) =>
                {
                    ("chores", "", COST)
                }
                _ => continue,
            };
            if self.room(id, t, n, true) {
                let action = Choice {
                    activity: activity.into(),
                    subject: subject.into(),
                    ..Choice::default()
                };
                self.session(id, action, Receipt::Personal)?;
            }
        }
        Ok(())
    }

    // Exactly the same leisure resolver as Judge, without starting a nested
    // Sim::act_now transaction (which would commit the open scheduler chunk).
    fn session(&mut self, id: u32, c: Choice, receipt: Receipt) -> Result<bool> {
        let t = self.world.now;
        let r = &self.world.residents[&id];
        let mut action = ResolvedAction::new(c.primitive());
        life::resolve(&self.world, r, t, r.cash_minor, &c, &mut action);
        if !action.ok {
            return Ok(false);
        }
        let intent = if receipt == Receipt::Personal {
            format!("После работы · {}", c.label())
        } else {
            receipt.description()
        };
        // Don't bury the beneficiary under R6's generic “chores” label.
        // Make the same work visible in the history and in the action result.
        if matches!(receipt, Receipt::Help { .. }) {
            action.note.clone_from(&intent);
            for (_, d) in &mut action.effects {
                if let Delta::Life { record } = d
                    && let Change::Session { entry, .. } = record.as_mut()
                {
                    entry.note.clone_from(&intent);
                }
            }
        }
        action.effects.push((id, receipt.delta()));
        self.emit(
            t,
            Event::ActionResolved {
                id,
                intent,
                actions: vec![action],
            },
        )?;
        self.stats.actions_ok += 1;
        Ok(true)
    }
}
