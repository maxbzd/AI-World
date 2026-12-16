//! Subjective knowledge, personal goals, negotiated work and club decisions.
//! Only accepted actions change the projection. Cash and posts use normal deltas.
mod evenings;
pub mod routine;
pub(crate) const LEGACY_BRIEF: &str = "Составить три вопроса для интервью с новым жителем района.";
pub use evenings::{Evening, Funding, Need, evening_step};

pub fn evenings_enabled() -> bool {
    std::env::var_os("AIWORLD_EVENINGS").as_deref() == Some(std::ffi::OsStr::new("open"))
}

use crate::{
    model::{Primitive, ResidentId as Id, ResolvedAction},
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub enum Action {
    Found {
        name: String,
        mission: String,
    },
    Invite {
        group: u32,
        to: Id,
    },
    Decline {
        group: u32,
    },
    Check {
        person: Id,
    },
    Share {
        person: Id,
        to: Id,
    },
    Strategy {
        goal: String,
        metric: Metric,
        target: i64,
        days: u32,
    },
    Routine {
        to: Id,
        request: routine::Request,
    },
    Offer {
        to: Id,
        brief: String,
        fee: u32,
        days: u32,
    },
    Counter {
        deal: u32,
        fee: u32,
        days: u32,
    },
    Accept {
        deal: u32,
    },
    Deliver {
        deal: u32,
        text: String,
    },
    Revise {
        deal: u32,
        feedback: String,
    },
    Pay {
        deal: u32,
    },
    Cancel {
        deal: u32,
    },
    EveningNeed {
        group: u32,
    },
    EveningMotion {
        group: u32,
        funding: Funding,
    },
    Commission {
        plan: u32,
        to: Id,
        fee: u32,
        days: u32,
    },
    EveningSession {
        plan: u32,
    },
    Motion {
        group: u32,
        text: String,
    },
    Vote {
        group: u32,
        yes: bool,
    },
    Publish {
        group: u32,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Metric {
    Cash,
    Skill,
    Fitness,
    Friends,
}
impl Metric {
    fn measure(self, r: &Resident) -> i64 {
        match self {
            Self::Cash => r.cash_minor.div_euclid(100),
            Self::Skill => r.skill.floor() as i64,
            Self::Fitness => r.body.fitness.floor() as i64,
            Self::Friends => r.relations.values().filter(|&&c| c >= 0.4).count() as i64,
        }
    }
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Goal {
    pub goal: String,
    pub metric: Metric,
    pub start: i64,
    pub target: i64,
    pub since: SimTime,
    pub due: SimTime,
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Progress {
    #[serde(flatten)]
    pub plan: Goal,
    pub current: i64,
    pub expected: i64,
    pub deadline: String,
    pub overdue: bool,
}
impl Goal {
    fn progress(&self, r: &Resident, t: SimTime) -> Progress {
        let current = self.metric.measure(r);
        let elapsed = (t.0 - self.since.0).clamp(0, self.due.0 - self.since.0);
        let expected = self.start
            + ((self.target - self.start) as i128 * elapsed as i128
                / (self.due.0 - self.since.0) as i128) as i64;
        Progress {
            plan: self.clone(),
            current,
            expected,
            deadline: self.due.date_string(),
            overdue: t >= self.due && current < self.target,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Report {
    pub person: Id,
    pub name: String,
    pub district: String,
    pub city: String,
    pub job: Option<String>,
    pub observed: SimTime,
    pub received: SimTime,
    pub path: Vec<Id>,
    pub confidence: u8,
    pub corrected: bool,
}
impl Report {
    fn confidence_at(&self, t: SimTime) -> u8 {
        let weeks = ((t.0 - self.observed.0) / (7 * MIN_PER_DAY)).clamp(0, 20);
        self.confidence.saturating_sub(weeks as u8 * 5)
    }
    fn summary(&self) -> String {
        format!(
            "{} · {} / {} · {} ({})",
            self.name,
            self.city,
            self.district,
            self.job.as_deref().unwrap_or("без работы"),
            self.observed.date_string()
        )
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Offered,
    Working,
    Delivered,
    Paid,
    Cancelled,
    Expired,
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Terms {
    pub author: Id,
    pub fee: u32,
    pub days: u32,
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Deal {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub routine: Option<routine::Request>,
    pub id: u32,
    pub buyer: Id,
    pub worker: Id,
    pub brief: String,
    pub history: Vec<Terms>,
    pub phase: Phase,
    pub due: SimTime,
    pub result: Option<String>,
    pub feedback: Option<String>,
}
impl Deal {
    pub fn terms(&self) -> &Terms {
        self.history.last().unwrap()
    }
    fn phase_at(&self, t: SimTime) -> Phase {
        if self.phase == Phase::Offered && t >= self.due {
            Phase::Expired
        } else {
            self.phase
        }
    }
    fn open(&self, t: SimTime) -> bool {
        matches!(
            self.phase_at(t),
            Phase::Offered | Phase::Working | Phase::Delivered
        )
    }
    pub fn peer(&self, id: Id) -> Id {
        if id == self.buyer {
            self.worker
        } else {
            self.buyer
        }
    }
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Order {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub evening: Option<u32>,
    #[serde(flatten)]
    pub deal: Deal,
    pub deadline: String,
    pub late: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Ballot {
    pub text: String,
    pub author: Id,
    pub votes: BTreeMap<Id, Option<bool>>,
    pub due: SimTime,
    pub published: bool,
}
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Voting,
    Approved,
    Rejected,
    Expired,
    Published,
}
impl Ballot {
    fn outcome(&self, t: SimTime) -> Outcome {
        if self.published {
            return Outcome::Published;
        }
        if t >= self.due {
            return Outcome::Expired;
        }
        let n = self.votes.len();
        if self.count(true) * 2 > n {
            Outcome::Approved
        } else if self.count(false) * 2 >= n {
            Outcome::Rejected
        } else {
            Outcome::Voting
        }
    }
    fn count(&self, yes: bool) -> usize {
        self.votes.values().filter(|&&v| v == Some(yes)).count()
    }
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Invitation {
    pub group: u32,
    pub name: String,
    pub mission: String,
    pub from: Id,
    pub expires: SimTime,
    pub deadline: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Council {
    pub mission: Option<String>,
    pub chair: Id,
    pub team: Vec<Id>,
    pub group: u32,
    pub name: String,
    pub members: usize,
    pub text: String,
    pub outcome: Option<Outcome>,
    pub yes: usize,
    pub no: usize,
    pub required: usize,
    pub can_vote: bool,
    pub deadline: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct Society {
    goals: BTreeMap<Id, Goal>,
    reports: BTreeMap<Id, Vec<Report>>,
    deals: BTreeMap<u32, Deal>,
    by_member: BTreeMap<Id, Vec<u32>>,
    missions: BTreeMap<u32, String>,
    invitations: BTreeMap<Id, Vec<Invitation>>,
    ballots: BTreeMap<u32, Ballot>,
    #[serde(skip_serializing_if = "evenings::Registry::is_empty")]
    evenings: evenings::Registry,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Perspective {
    pub strategy: Option<Progress>,
    pub reports: Vec<Report>,
    pub orders: Vec<Order>,
    pub councils: Vec<Council>,
    #[serde(default)]
    pub invitations: Vec<Invitation>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub needs: Vec<Need>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub evenings: Vec<Evening>,
}

pub enum Change {
    Found(u32, String),
    Local(String),
    Mail(Id, String),
    Publish(String, String),
    Payment(Id, i64),
}
fn valid(s: &str, n: usize) -> bool {
    !s.trim().is_empty() && s.chars().count() <= n
}
fn terms(fee: u32, days: u32) -> Result<(), &'static str> {
    if !(1..=100_000).contains(&fee) || !(1..=90).contains(&days) {
        return Err("Нужны цена 1–100 000 ₴ и срок 1–90 дней");
    }
    Ok(())
}
impl Society {
    pub fn may_join(&self, id: Id, group: u32, t: SimTime) -> bool {
        (!self.missions.contains_key(&group) || self.invites(id, t).any(|i| i.group == group))
            && !self.evenings.hired_worker(group, id, t, &self.deals)
    }
    fn invites(&self, id: Id, t: SimTime) -> impl Iterator<Item = &Invitation> {
        self.invitations
            .get(&id)
            .into_iter()
            .flatten()
            .filter(move |i| i.expires > t)
    }
    pub fn leave(&mut self, group: u32, id: Id, empty: bool) {
        self.evenings.leave(group, id, empty, &mut self.deals);
        if empty {
            self.missions.remove(&group);
            self.ballots.remove(&group);
        }
        for invites in self.invitations.values_mut() {
            invites.retain(|i| i.group != group || i.from != id);
        }
    }
    pub fn has_strategy(&self, id: Id) -> bool {
        self.goals.contains_key(&id)
    }
    pub fn has_reports(&self, id: Id) -> bool {
        self.reports.contains_key(&id)
    }
    pub fn has_orders(&self, id: Id) -> bool {
        self.by_member.contains_key(&id)
    }
    fn orders(&self, id: Id) -> impl Iterator<Item = &Deal> {
        self.by_member
            .get(&id)
            .into_iter()
            .flatten()
            .rev()
            .map(|i| &self.deals[i])
    }
    fn report(&self, id: Id, person: Id, t: SimTime) -> Option<&Report> {
        self.reports
            .get(&id)?
            .iter()
            .find(|x| x.person == person && x.received <= t)
    }
    pub fn view(&self, w: &World, id: Id, t: SimTime, archive: bool) -> Perspective {
        let strategy = self
            .goals
            .get(&id)
            .map(|g| g.progress(&w.residents[&id], t));
        let reports = self
            .reports
            .get(&id)
            .into_iter()
            .flatten()
            .rev()
            .filter(|r| r.received <= t)
            .map(|r| Report {
                confidence: r.confidence_at(t),
                ..r.clone()
            })
            .collect();
        let orders = self
            .orders(id)
            .filter(|d| d.open(t))
            .chain(
                self.orders(id)
                    .filter(|d| !d.open(t))
                    .take(if archive { 6 } else { 0 }),
            )
            .map(|d| Order {
                evening: self.evenings.linked(d.id),
                deal: Deal {
                    phase: d.phase_at(t),
                    ..d.clone()
                },
                deadline: d.due.date_string(),
                late: d.open(t) && t >= d.due,
            })
            .collect();
        let councils: Vec<_> = w
            .groups
            .values()
            .filter(|g| g.members.contains(&id))
            .map(|g| {
                let b = self.ballots.get(&g.id);
                let outcome = b.map(|x| x.outcome(t));
                Council {
                    mission: self.missions.get(&g.id).cloned(),
                    chair: g.chair().unwrap(),
                    team: g.members.iter().copied().collect(),
                    group: g.id,
                    name: g.name.clone(),
                    members: g.members.len(),
                    outcome,
                    text: b.map(|b| b.text.clone()).unwrap_or_default(),
                    yes: b.map_or(0, |b| b.count(true)),
                    no: b.map_or(0, |b| b.count(false)),
                    required: b.map_or(0, |b| b.votes.len() / 2 + 1),
                    can_vote: outcome == Some(Outcome::Voting)
                        && self.evenings.can_vote(g.id, id)
                        && b.is_some_and(|b| b.votes.get(&id) == Some(&None)),
                    deadline: b.map(|b| b.due.date_string()).unwrap_or_default(),
                }
            })
            .collect();
        Perspective {
            invitations: self.invites(id, t).cloned().collect(),
            needs: self.evenings.needs(&councils, id, t),
            evenings: self.evenings.history(&self.deals, id, t, archive),
            strategy,
            reports,
            orders,
            councils,
        }
    }
    pub fn validate(
        &self,
        w: &World,
        id: Id,
        t: SimTime,
        cash: i64,
        op: &Action,
    ) -> Result<Change, &'static str> {
        use Action::*;
        use Change::{Local, Mail, Payment};
        let me = &w.residents[&id];
        if !me.alive {
            return Err("Житель недоступен");
        }
        let contact = |to: &Id| {
            *to != id
                && w.residents.get(to).is_some_and(|p| p.alive)
                && (me.relations.contains_key(to) || me.threads.contains_key(to))
        };
        match op {
            EveningNeed { .. }
            | EveningMotion { .. }
            | Commission { .. }
            | EveningSession { .. } => self.validate_evening(w, id, t, cash, op),
            Found { name, mission } => {
                if me.age(t) < 16
                    || !valid(name, 50)
                    || !valid(mission, 180)
                    || w.groups
                        .values()
                        .any(|g| g.name.to_lowercase() == name.trim().to_lowercase())
                    || w.groups
                        .values()
                        .filter(|g| g.members.contains(&id))
                        .count()
                        >= 4
                {
                    return Err(
                        "Нужны уникальное название, цель организации и место среди четырёх сообществ",
                    );
                }
                Ok(Change::Found(w.last_group + 1, name.trim().into()))
            }
            Invite { group, to } => {
                let g = w
                    .groups
                    .get(group)
                    .filter(|g| {
                        g.chair() == Some(id) && !g.members.contains(to) && g.members.len() < 40
                    })
                    .ok_or("Проверьте состав организации")?;
                let mission = self
                    .missions
                    .get(group)
                    .ok_or("В открытый клуб можно войти без приглашения")?;
                if !contact(to)
                    || w.residents[to].age(t) < 14
                    || self.invites(*to, t).count() >= 4
                    || self.invites(*to, t).any(|i| i.group == *group)
                    || self.evenings.hired_worker(*group, *to, t, &self.deals)
                {
                    return Err("Сейчас нельзя отправить приглашение");
                }
                Ok(Mail(
                    *to,
                    format!(
                        "Приглашаю в «{}» (№{group}). {mission} Присоединишься?",
                        g.name
                    ),
                ))
            }
            Decline { group } => {
                let i = self
                    .invites(id, t)
                    .find(|i| i.group == *group)
                    .ok_or("Нет такого приглашения")?;
                Ok(Mail(
                    i.from,
                    format!(
                        "Спасибо за приглашение в «{}». В этот раз откажусь.",
                        i.name
                    ),
                ))
            }
            Check { person } => {
                let other = w
                    .residents
                    .get(person)
                    .filter(|p| me.can_talk_here(p, t))
                    .ok_or("Нужна личная встреча в одном районе")?;
                Ok(Local(format!(
                    "Уточнил при встрече · {} · {} · {}",
                    other.name,
                    other.district,
                    other.profession.as_deref().unwrap_or("без работы")
                )))
            }
            Share { person, to } => {
                let r = self
                    .report(id, *person, t)
                    .ok_or("Нет сведений об этом человеке")?;
                if !contact(to)
                    || *to == *person
                    || r.path.contains(to)
                    || r.path.len() >= 4
                    || r.confidence_at(t) < 25
                {
                    return Err("Нужен другой знакомый или более свежие сведения");
                }
                Ok(Mail(
                    *to,
                    format!(
                        "По моим сведениям, {}. Возможно, с тех пор что-то изменилось.",
                        r.summary()
                    ),
                ))
            }
            Strategy {
                goal,
                metric,
                target,
                days,
            } => {
                if self.orders(id).any(|d| routine::aliases_goal(d, id, *metric, t)) {
                    return Err("Для этого ориентира уже отправлен заказ. Смените цель через минуту");
                }
                let limit = if *metric == Metric::Cash {
                    1_000_000_000
                } else {
                    100
                };
                if !valid(goal, 160)
                    || !(30..=3650).contains(days)
                    || *target <= metric.measure(me)
                    || *target > limit
                    || *target < 1
                {
                    return Err(
                        "Нужны цель, достижимый ориентир выше текущего и срок 30–3650 дней",
                    );
                }
                Ok(Local(format!("Моя цель на {days} дн. · {goal}")))
            }
            Routine { request, .. } => {
                let progress = self.goals.get(&id).map(|g| g.progress(me, t));
                routine::check_offer(*request, progress.as_ref(), t)?;
                self.validate(w, id, t, cash, &routine::normalize(op).unwrap())
            }
            Offer {
                to,
                brief,
                fee,
                days,
            } => {
                if !contact(to) || me.age(t) < 18 || w.residents[to].age(t) < 18 {
                    return Err("Договор доступен взрослым знакомым");
                }
                terms(*fee, *days)?;
                if !valid(brief, 180) || cash < i64::from(*fee) * 100 {
                    return Err("Проверьте задание и бюджет");
                }
                if self.orders(id).any(|d| d.open(t) && d.peer(id) == *to)
                    || [id, *to]
                        .iter()
                        .any(|&x| self.orders(x).filter(|d| d.open(t)).count() >= 3)
                {
                    return Err("Сначала завершите текущие договоры");
                }
                Ok(Mail(
                    *to,
                    format!(
                        "Есть заказ №{} за {fee} ₴, срок {days} дн. {brief}",
                        self.deals.len() + 1
                    ),
                ))
            }
            Counter { deal, .. }
            | Accept { deal }
            | Deliver { deal, .. }
            | Pay { deal }
            | Cancel { deal }
            | Revise { deal, .. } => {
                let d = self
                    .deals
                    .get(deal)
                    .filter(|d| d.open(t) && (d.buyer == id || d.worker == id))
                    .ok_or("Нет такого открытого договора")?;
                self.evenings.check_terms(d, op)?;
                if d.routine.is_some() {
                    let goal = self.goals.get(&d.buyer).map(|g| g.progress(&w.residents[&d.buyer], t));
                    routine::check_terms(d, op, goal.as_ref(), t)?;
                }
                let other = d.peer(id);
                let turn = d.phase == Phase::Offered && d.terms().author != id;
                let amount = i64::from(d.terms().fee) * 100;
                let funds = if d.buyer == id {
                    cash
                } else {
                    w.residents[&d.buyer].cash_minor
                };
                let msg = match op {
                    Counter { fee, days, .. } if turn && d.history.len() < 5 => {
                        terms(*fee, *days)?;
                        if (*fee, *days) == (d.terms().fee, d.terms().days) {
                            return Err("Условия не изменились");
                        }
                        if id == d.buyer && cash < i64::from(*fee) * 100 {
                            return Err("Не хватает денег");
                        }
                        format!(
                            "По заказу №{deal} предлагаю {fee} ₴ за {days} дн. Вариант №{}",
                            d.history.len() + 1
                        )
                    }
                    Accept { .. } if turn => {
                        if funds < amount {
                            return Err("Согласование оплаты не прошло");
                        }
                        format!(
                            "Принимаю условия договора №{deal}. {} ₴, срок {} дн.",
                            d.terms().fee,
                            d.terms().days
                        )
                    }
                    Deliver { text, .. } if id == d.worker && d.phase == Phase::Working => {
                        if !valid(text, 320)
                            || me.body.energy < 25.
                            || d.result.as_ref().is_some_and(|s| s.trim() == text.trim())
                        {
                            return Err(
                                "Нужна новая работа до 320 символов и силы на её подготовку",
                            );
                        }
                        if d.feedback.is_some() && self.evenings.linked(*deal).is_some() {
                            // A corrected numeric timetable contains no new words.
                            // Tell the message filter which revision this is.
                            format!("Исправленное расписание занятий №{deal}. {text}")
                        } else if d.feedback.is_some() && d.routine.is_some() {
                            format!("Исправление после проверки №{deal}. {text}")
                        } else {
                            format!("Работа по договору №{deal} готова. {text}")
                        }
                    }
                    Revise { feedback, .. }
                        if id == d.buyer
                            && d.phase == Phase::Delivered
                            && d.feedback.is_none()
                            && valid(feedback, 160) =>
                    {
                        format!("По договору №{deal} нужна доработка. {feedback}")
                    }
                    Pay { .. } if id == d.buyer && d.phase == Phase::Delivered => {
                        if funds < amount {
                            return Err("Недостаточно средств для оплаты");
                        }
                        return Ok(Payment(other, amount));
                    }
                    Cancel { .. }
                        if d.phase == Phase::Offered
                            || id == d.worker
                            || (d.routine.is_some() && d.phase == Phase::Delivered)
                            || (d.phase == Phase::Working && t >= d.due) =>
                    {
                        format!("Прекращаю работу по заказу №{deal}.")
                    }
                    _ => return Err("Сейчас этот шаг по договору недоступен"),
                };
                Ok(Mail(other, msg))
            }
            Motion { group, .. } | Vote { group, .. } | Publish { group } => {
                let g = w
                    .groups
                    .get(group)
                    .filter(|g| g.members.contains(&id))
                    .ok_or("Только для участников")?;
                self.evenings.check_ballot(*group, id, t, op)?;
                let b = self.ballots.get(group);
                let status = b.map(|b| b.outcome(t));
                match op {
                    Motion { text, .. }
                        if valid(text, 320)
                            && g.members.len() >= 2
                            && !matches!(status, Some(Outcome::Voting | Outcome::Approved)) =>
                    {
                        Ok(Local(format!("Предложение для «{}» · {text}", g.name)))
                    }
                    Vote { yes, .. }
                        if status == Some(Outcome::Voting)
                            && b.unwrap().votes.get(&id) == Some(&None) =>
                    {
                        Ok(Local(format!(
                            "Голос в «{}» · {}",
                            g.name,
                            if *yes { "за" } else { "против" }
                        )))
                    }
                    Publish { .. } if status == Some(Outcome::Approved) => Ok(Change::Publish(
                        format!("От сообщества «{}»\n{}", g.name, b.unwrap().text),
                        g.topic.clone(),
                    )),
                    _ => Err("Проверьте состав, сроки и результат голосования"),
                }
            }
        }
    }
    fn learn(&mut self, id: Id, mut r: Report) {
        let list = self.reports.entry(id).or_default();
        if let Some(i) = list.iter().position(|x| x.person == r.person) {
            let old = &list[i];
            if old.observed > r.observed || (old.observed == r.observed && r.path.len() > 1) {
                return;
            }
            r.corrected = old.district != r.district || old.job != r.job || old.city != r.city;
            list.remove(i);
        }
        if list.len() >= 16 {
            list.remove(0);
        }
        list.push(r);
    }
    pub fn close_for(&mut self, id: Id, t: SimTime) {
        self.invitations.remove(&id);
        for key in self.by_member.get(&id).into_iter().flatten() {
            let d = self.deals.get_mut(key).unwrap();
            if d.open(t) {
                d.phase = Phase::Cancelled
            }
        }
    }
    /// Called before the deltas of this intent, using the exact snapshot seen by the judge.
    pub fn record(
        &mut self,
        people: &BTreeMap<Id, Resident>,
        groups: &BTreeMap<u32, crate::world::Group>,
        id: Id,
        t: SimTime,
        a: &ResolvedAction,
    ) {
        use Action::*;
        if !a.ok {
            return;
        }
        let op = match &a.primitive {
            Primitive::Society { action } => action,
            Primitive::JoinGroup { group } => {
                if let Some(list) = self.invitations.get_mut(&id) {
                    list.retain(|i| i.group != *group)
                }
                return;
            }
            Primitive::Say { to, .. } => {
                for (who, person) in [(id, *to), (*to, id)] {
                    if let Some(p) = people.get(&person) {
                        self.observe(who, p, t);
                    }
                }
                return;
            }
            _ => return,
        };
        // Keep the original op in the event; reuse the exact same ballot and
        // deal projections as a plain motion or private order.
        let normalized = evenings::normalize(op).or_else(|| routine::normalize(op));
        match normalized.as_ref().unwrap_or(op) {
            EveningNeed { .. } | EveningSession { .. } => {}
            EveningMotion { .. } | Commission { .. } | Routine { .. } => unreachable!("normalized above"),
            Found { mission, .. } => {
                if let Some((_, crate::model::Delta::GroupCreate { id: group, .. })) =
                    a.effects.first()
                {
                    self.missions.insert(*group, mission.clone());
                }
            }
            Invite { group, to } => {
                let list = self.invitations.entry(*to).or_default();
                list.retain(|i| i.expires > t);
                let expires = t.plus_days(21);
                list.push(Invitation {
                    group: *group,
                    name: groups[group].name.clone(),
                    mission: self.missions[group].clone(),
                    from: id,
                    expires,
                    deadline: expires.date_string(),
                });
            }
            Decline { group } => self
                .invitations
                .get_mut(&id)
                .unwrap()
                .retain(|i| i.group != *group),
            Check { person } => self.observe(id, &people[person], t),
            Share { person, to } => {
                if let Some(mut r) = self.report(id, *person, t).cloned() {
                    let trust = people[to]
                        .relations
                        .get(&id)
                        .copied()
                        .unwrap_or_default()
                        .clamp(-1., 1.);
                    r.confidence = (r.confidence as f32 * (0.7 + 0.2 * trust)).round() as u8;
                    r.path.push(*to);
                    r.received = t;
                    r.corrected = false;
                    self.learn(*to, r)
                }
            }
            Strategy {
                goal,
                metric,
                target,
                days,
            } => {
                self.goals.insert(
                    id,
                    Goal {
                        goal: goal.clone(),
                        metric: *metric,
                        start: metric.measure(&people[&id]),
                        target: *target,
                        since: t,
                        due: t.plus_days(*days as i64),
                    },
                );
            }
            Offer {
                to,
                brief,
                fee,
                days,
            } => {
                let key = self.deals.len() as u32 + 1;
                for who in [id, *to] {
                    self.by_member.entry(who).or_default().push(key);
                }
                self.deals.insert(
                    key,
                    Deal {
                        routine: match op {
                            Routine { request, .. } => Some(*request),
                            _ => None,
                        },
                        id: key,
                        buyer: id,
                        worker: *to,
                        brief: brief.clone(),
                        history: vec![Terms {
                            author: id,
                            fee: *fee,
                            days: *days,
                        }],
                        phase: Phase::Offered,
                        due: t.plus_days(14),
                        result: None,
                        feedback: None,
                    },
                );
            }
            Counter { deal, fee, days } => {
                let d = self.deals.get_mut(deal).unwrap();
                d.history.push(Terms {
                    author: id,
                    fee: *fee,
                    days: *days,
                });
                d.due = t.plus_days(14);
            }
            Accept { deal } => {
                let d = self.deals.get_mut(deal).unwrap();
                d.phase = Phase::Working;
                d.due = t.plus_days(d.terms().days as i64);
            }
            Deliver { deal, text } => {
                let d = self.deals.get_mut(deal).unwrap();
                d.phase = Phase::Delivered;
                d.result = Some(text.clone());
                d.due = t.plus_days(7);
            }
            Revise { deal, feedback } => {
                let d = self.deals.get_mut(deal).unwrap();
                d.phase = Phase::Working;
                d.feedback = Some(feedback.clone());
                d.due = t.plus_days(d.terms().days as i64);
            }
            Pay { deal } => self.deals.get_mut(deal).unwrap().phase = Phase::Paid,
            Cancel { deal } => self.deals.get_mut(deal).unwrap().phase = Phase::Cancelled,
            Motion { group, text } => {
                let votes = groups[group]
                    .members
                    .iter()
                    .map(|&m| (m, (m == id).then_some(true)))
                    .collect();
                self.ballots.insert(
                    *group,
                    Ballot {
                        author: id,
                        text: text.clone(),
                        votes,
                        due: t.plus_days(21),
                        published: false,
                    },
                );
            }
            Vote { group, yes } => {
                self.ballots
                    .get_mut(group)
                    .unwrap()
                    .votes
                    .insert(id, Some(*yes));
            }
            Publish { group } => self.ballots.get_mut(group).unwrap().published = true,
        }
        self.evenings
            .record(id, t, op, &self.ballots, &self.deals, groups);
    }
    fn observe(&mut self, id: Id, p: &Resident, t: SimTime) {
        self.learn(
            id,
            Report {
                person: p.id,
                name: p.name.clone(),
                district: p.district.clone(),
                city: p.city.clone(),
                job: p.profession.clone(),
                observed: t,
                received: t,
                path: vec![id],
                confidence: 100,
                corrected: false,
            },
        )
    }
}
