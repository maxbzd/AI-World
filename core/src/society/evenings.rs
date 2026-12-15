//! Opt-in association work. A vote never authorizes a withdrawal. This index
//! links ordinary, accepted actions; it cannot produce cash, messages or posts.
mod policy;
pub use policy::evening_step;

use super::*;
use crate::world::Group;
use std::collections::BTreeSet;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Funding {
    Author,
    Open,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Need {
    pub group: u32,
    pub count: usize,
    pub mine: bool,
}

/// Group-visible facts for a member of the original electorate. In particular
/// no private messages, free text from a delivery, or other people's ballots.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Evening {
    pub plan: u32,
    pub group: u32,
    pub name: String,
    pub funding: Funding,
    pub author: Id,
    pub opened: String,
    pub requests: usize,
    pub mine: bool,
    pub outcome: Outcome,
    pub published: Option<String>,
    pub expires: String,
    pub vote: Option<bool>,
    pub yes: usize,
    pub no: usize,
    pub required: usize,
    pub remaining_yes: usize,
    pub mandate: bool,
    pub can_commission: bool,
    pub can_attend: bool,
    pub dissolved: bool,
    pub closed: bool,
    pub left: bool,
    pub deal: Option<u32>,
    pub sponsor: Option<Id>,
    pub worker: Option<Id>,
    pub fee: Option<u32>,
    pub phase: Option<Phase>,
    pub deadline: Option<String>,
    pub late: bool,
    pub accepted: Option<String>,
    pub deliveries: Vec<String>,
    pub revised: Option<String>,
    pub paid: Option<String>,
    pub slots: Vec<String>,
    pub visits: usize,
    pub attended: usize,
}

#[derive(Debug, Clone, Serialize)]
struct Plan {
    group: u32,
    name: String,
    funding: Funding,
    opened: SimTime,
    requests: BTreeSet<Id>,
    // Keep the electoral snapshot even if another motion replaces the live one.
    ballot: Ballot,
    left: BTreeSet<Id>,
    dissolved: bool,
    published: Option<SimTime>,
    deal: Option<u32>,
    accepted: Option<SimTime>,
    deliveries: Vec<SimTime>,
    revised: Option<SimTime>,
    paid: Option<SimTime>,
    visits: BTreeMap<Id, Vec<SimTime>>,
}

impl Plan {
    fn remaining_yes(&self) -> usize {
        self.ballot
            .votes
            .iter()
            .filter(|(id, vote)| **vote == Some(true) && !self.left.contains(id))
            .count()
    }

    fn mandate(&self) -> bool {
        !self.dissolved
            && self.requests.difference(&self.left).count() >= 2
            && self.remaining_yes() * 2 > self.ballot.votes.len()
    }

    fn can_commission(&self, id: Id, t: SimTime) -> bool {
        self.deal.is_none()
            && self.published.is_some()
            && t < self.ballot.due
            && self.mandate()
            && !self.left.contains(&id)
            && self.ballot.votes.get(&id) == Some(&Some(true))
            && (self.funding == Funding::Open || self.ballot.author == id)
    }

    fn active_slot(&self, d: Option<&Deal>, id: Id, t: SimTime) -> Option<SimTime> {
        if self.dissolved || self.left.contains(&id) || !self.ballot.votes.contains_key(&id) {
            return None;
        }
        self.slots(d).into_iter().find(|s| {
            t >= *s
                && t.plus_minutes(20) <= s.plus_minutes(60)
                && !self
                    .visits
                    .get(&id)
                    .is_some_and(|visits| visits.contains(s))
        })
    }

    fn slots(&self, d: Option<&Deal>) -> Vec<SimTime> {
        let Some(at) = self.paid else {
            return vec![];
        };
        d.and_then(|d| d.result.as_deref())
            .and_then(|s| timetable(s, at))
            .unwrap_or_default()
    }
}

/// Exactly three distinct dates in the month after payment. No scraped prose
/// from a private message is ever copied into a participant's profile.
fn timetable(text: &str, paid: SimTime) -> Option<Vec<SimTime>> {
    let first = paid.next_monthly(1, 0);
    let mut slots = Vec::with_capacity(3);
    let mut last = 0;
    for part in text.split(';') {
        let b = part.as_bytes();
        if b.len() != 8 || b[2] != b' ' || b[5] != b':' || !part.is_ascii() {
            return None;
        }
        let two = |x: &str| {
            x.bytes()
                .all(|c| c.is_ascii_digit())
                .then(|| x.parse::<i64>().ok())
                .flatten()
        };
        let day = two(&part[..2])?;
        let hour = two(&part[3..5])?;
        let minute = two(&part[6..])?;
        if day <= last || day > 28 || !(18..=21).contains(&hour) || minute > 59 {
            return None;
        }
        slots.push(first.plus_days(day - 1).plus_minutes(60 * hour + minute));
        last = day;
    }
    (slots.len() == 3).then_some(slots)
}

#[derive(Debug, Default, Clone, Serialize)]
pub(super) struct Registry {
    needs: BTreeMap<u32, BTreeMap<Id, SimTime>>,
    plans: BTreeMap<u32, Plan>,
    #[serde(skip)]
    by_member: BTreeMap<Id, Vec<u32>>,
    #[serde(skip)]
    by_deal: BTreeMap<u32, u32>,
    #[serde(skip)]
    latest: BTreeMap<u32, u32>,
    #[serde(skip)]
    live_ballot: BTreeMap<u32, u32>,
}

pub(super) fn normalize(op: &Action) -> Option<Action> {
    use Action::*;
    match *op {
        EveningMotion {group, funding} => {
            let who = match funding {
                Funding::Author => "Автор может взять расходы на себя.",
                Funding::Open => "Ищем одного добровольца среди поддержавших.",
            };
            Some(Motion {
                group,
                text: format!("Дневные встречи подходят не всем. Предлагаем заказать расписание трёх вечерних занятий на месяц после оплаты. {who} Голос не обязывает платить. Занятия ещё не назначены."),
            })
        }
        Commission {to, fee, days, ..} => Some(Offer {
            to, fee, days,
            brief: "Кружок: 3 вечера в месяце после оплаты, дни 01–28 по возрастанию, 18:00–21:59. Формат: 03 18:00;12 19:30;24 20:00. Стороны, цена, этапы и расписание видны группе.".into(),
        }),
        _ => None,
    }
}

impl Society {
    pub(super) fn validate_evening(
        &self,
        w: &World,
        id: Id,
        t: SimTime,
        cash: i64,
        op: &Action,
    ) -> Result<Change, &'static str> {
        let reg = &self.evenings;
        let member = |group| {
            w.groups
                .get(&group)
                .filter(|g| g.members.contains(&id))
                .ok_or("Только для участников")
        };
        match *op {
            Action::EveningNeed { group } => {
                member(group)?;
                if reg.requests(group, t).any(|x| x == id) {
                    return Err("Заявка уже учтена на 30 дней");
                }
                return Ok(Change::Local(
                    "Днём не успеваю. Нужны вечерние занятия.".into(),
                ));
            }
            Action::EveningMotion { group, .. } => {
                member(group)?;
                if reg.requests(group, t).count() < 2 {
                    return Err("Нужны заявки двух участников за 30 дней");
                }
                if let Some(p) = reg.latest.get(&group).map(|key| &reg.plans[key]) {
                    let deal = p.deal.map(|k| &self.deals[&k]);
                    if deal.is_some_and(|d| d.open(t))
                        || p.slots(deal)
                            .last()
                            .is_some_and(|last| t < last.plus_minutes(60))
                    {
                        return Err("Сначала завершите прошлый заказ и занятия");
                    }
                }
            }
            Action::Commission { plan, to, .. } => {
                let p = reg.plans.get(&plan).ok_or("Нет такого решения")?;
                let g = member(p.group)?;
                if !p.can_commission(id, t) {
                    return Err("Нет действующего поручения или уже есть заказчик");
                }
                if p.ballot.votes.contains_key(&to) || g.members.contains(&to) {
                    return Err("Нужен независимый исполнитель вне клуба и голосования");
                }
            }
            Action::EveningSession { plan } => {
                let p = reg.plans.get(&plan).ok_or("Нет такого решения")?;
                member(p.group)?;
                if p.active_slot(p.deal.map(|k| &self.deals[&k]), id, t)
                    .is_none()
                {
                    return Err("Нужно ещё не посещённое занятие и 20 свободных минут");
                }
                return Ok(Change::Local(format!(
                    "Вечернее занятие №{plan} · 20 минут"
                )));
            }
            _ => unreachable!(),
        }
        self.validate(
            w,
            id,
            t,
            cash,
            &normalize(op).expect("motion or commission"),
        )
    }
}

impl Registry {
    pub(super) fn is_empty(&self) -> bool {
        self.needs.is_empty() && self.plans.is_empty()
    }

    fn requests(&self, group: u32, t: SimTime) -> impl Iterator<Item = Id> + '_ {
        self.needs
            .get(&group)
            .into_iter()
            .flatten()
            .filter(move |(_, expires)| **expires > t)
            .map(|(id, _)| *id)
    }

    pub(super) fn linked(&self, key: u32) -> Option<u32> {
        self.by_deal.get(&key).copied()
    }

    pub(super) fn needs(&self, councils: &[Council], id: Id, t: SimTime) -> Vec<Need> {
        councils
            .iter()
            .filter_map(|c| {
                let group = c.group;
                let count = self.requests(group, t).count();
                (count > 0).then(|| Need {
                    group,
                    count,
                    mine: self.requests(group, t).any(|i| i == id),
                })
            })
            .collect()
    }

    pub(super) fn can_vote(&self, group: u32, id: Id) -> bool {
        self.live_ballot
            .get(&group)
            .is_none_or(|n| !self.plans[n].left.contains(&id))
    }

    pub(super) fn check_ballot(
        &self,
        group: u32,
        id: Id,
        t: SimTime,
        op: &Action,
    ) -> Result<(), &'static str> {
        let Some(n) = self.live_ballot.get(&group) else {
            return Ok(());
        };
        let p = &self.plans[n];
        match op {
            Action::Motion { .. }
                if p.published.is_some() && p.deal.is_none() && t < p.ballot.due =>
            {
                Err("Ещё идёт набор заказчика")
            }
            Action::Vote { .. } if !self.can_vote(group, id) => {
                Err("Вы вышли из этого голосования")
            }
            Action::Publish { .. } if !p.mandate() || p.left.contains(&id) => {
                Err("После выхода участника не хватает заявок или голосов")
            }
            _ => Ok(()),
        }
    }

    pub(super) fn check_terms(&self, d: &Deal, op: &Action) -> Result<(), &'static str> {
        if !self.by_deal.contains_key(&d.id) {
            return Ok(());
        }
        match op {
            Action::Counter { fee, .. } if *fee != d.terms().fee => {
                Err("В заказе клуба можно менять срок, но не согласованную цену")
            }
            Action::Deliver { text, .. } if timetable(text, SimTime(0)).is_none() => {
                Err("Нужны три разные даты и время, например 03 18:00;12 19:30;24 20:00")
            }
            _ => Ok(()),
        }
    }

    pub(super) fn hired_worker(
        &self,
        group: u32,
        id: Id,
        t: SimTime,
        deals: &BTreeMap<u32, Deal>,
    ) -> bool {
        self.latest
            .get(&group)
            .and_then(|n| self.plans[n].deal)
            .map(|key| &deals[&key])
            .is_some_and(|d| d.worker == id && d.open(t))
    }

    pub(super) fn leave(
        &mut self,
        group: u32,
        id: Id,
        empty: bool,
        deals: &mut BTreeMap<u32, Deal>,
    ) {
        if let Some(requests) = self.needs.get_mut(&group) {
            requests.remove(&id);
            if requests.is_empty() {
                self.needs.remove(&group);
            }
        }
        if empty {
            self.live_ballot.remove(&group);
        }
        let Some(key) = self.latest.get(&group) else {
            return;
        };
        let p = self.plans.get_mut(key).unwrap();
        if p.ballot.votes.contains_key(&id) {
            p.left.insert(id);
        }
        p.dissolved = empty;
        // The personal obligation survives leaving or closing the club once
        // accepted; until then we can withdraw the invitation to work.
        if let Some(d) = p.deal.and_then(|k| deals.get_mut(&k))
            && d.phase == Phase::Offered
            && (id == d.buyer || !p.mandate())
        {
            d.phase = Phase::Cancelled;
        }
    }

    pub(super) fn record(
        &mut self,
        id: Id,
        t: SimTime,
        op: &Action,
        ballots: &BTreeMap<u32, Ballot>,
        deals: &BTreeMap<u32, Deal>,
        groups: &BTreeMap<u32, Group>,
    ) {
        use Action::*;
        match *op {
            EveningNeed { group } => {
                let requests = self.needs.entry(group).or_default();
                requests.retain(|_, expiry| *expiry > t);
                requests.insert(id, t.plus_days(30));
            }
            EveningMotion { group, funding } => {
                let plan = self.plans.len() as u32 + 1;
                let ballot = ballots[&group].clone();
                for &member in ballot.votes.keys() {
                    self.by_member.entry(member).or_default().push(plan);
                }
                self.plans.insert(
                    plan,
                    Plan {
                        group,
                        name: groups[&group].name.clone(),
                        funding,
                        opened: t,
                        requests: self.requests(group, t).collect(),
                        ballot,
                        published: None,
                        left: BTreeSet::new(),
                        dissolved: false,
                        deal: None,
                        accepted: None,
                        deliveries: Vec::new(),
                        revised: None,
                        paid: None,
                        visits: BTreeMap::new(),
                    },
                );
                self.needs.remove(&group);
                self.latest.insert(group, plan);
                self.live_ballot.insert(group, plan);
            }
            Motion { group, .. } => {
                self.live_ballot.remove(&group);
            }
            Vote { group, .. } | Publish { group } => {
                if let Some(n) = self.live_ballot.get(&group) {
                    let p = self.plans.get_mut(n).unwrap();
                    p.ballot = ballots[&group].clone();
                    if p.ballot.published {
                        p.published = Some(t);
                    }
                }
            }
            Commission { plan, .. } => {
                let deal = deals.len() as u32;
                self.by_deal.insert(deal, plan);
                self.plans.get_mut(&plan).unwrap().deal = Some(deal);
            }
            Accept { deal } | Deliver { deal, .. } | Revise { deal, .. } | Pay { deal } => {
                let Some(n) = self.by_deal.get(&deal) else {
                    return;
                };
                let p = self.plans.get_mut(n).unwrap();
                match op {
                    Accept { .. } => p.accepted = Some(t),
                    Deliver { .. } => p.deliveries.push(t),
                    Revise { .. } => p.revised = Some(t),
                    Pay { .. } => p.paid = Some(t),
                    _ => unreachable!(),
                }
            }
            EveningSession { plan } => {
                let p = self.plans.get_mut(&plan).unwrap();
                if let Some(slot) = p.active_slot(p.deal.map(|k| &deals[&k]), id, t) {
                    p.visits.entry(id).or_default().push(slot);
                }
            }
            _ => {}
        }
    }

    pub(super) fn history(
        &self,
        deals: &BTreeMap<u32, Deal>,
        id: Id,
        t: SimTime,
        archive: bool,
    ) -> Vec<Evening> {
        self.by_member
            .get(&id)
            .into_iter()
            .flatten()
            .rev()
            .take(if archive { 12 } else { 4 })
            .map(|&plan| {
                let p = &self.plans[&plan];
                let d = p.deal.map(|k| &deals[&k]);
                Evening {
                    plan,
                    group: p.group,
                    name: p.name.clone(),
                    funding: p.funding,
                    author: p.ballot.author,
                    opened: p.opened.date_string(),
                    requests: p.requests.len(),
                    mine: p.requests.contains(&id),
                    // The live ballot expires, but an actual defeat must not
                    // turn into a missing quorum in the historical record.
                    outcome: match p.ballot.outcome(p.opened) {
                        Outcome::Rejected => Outcome::Rejected,
                        _ => p.ballot.outcome(t),
                    },
                    published: p.published.map(SimTime::date_string),
                    expires: p.ballot.due.date_string(),
                    vote: p.ballot.votes[&id],
                    yes: p.ballot.count(true),
                    no: p.ballot.count(false),
                    required: p.ballot.votes.len() / 2 + 1,
                    remaining_yes: p.remaining_yes(),
                    mandate: p.mandate(),
                    can_commission: p.can_commission(id, t),
                    can_attend: p.active_slot(d, id, t).is_some(),
                    dissolved: p.dissolved,
                    closed: t >= p.ballot.due,
                    left: p.left.contains(&id),
                    deal: p.deal,
                    sponsor: d.map(|v| v.buyer),
                    worker: d.map(|v| v.worker),
                    fee: d.map(|v| v.terms().fee),
                    phase: d.map(|v| v.phase_at(t)),
                    deadline: d.map(|v| v.due.date_string()),
                    late: d.is_some_and(|v| v.open(t) && t >= v.due),
                    accepted: p.accepted.map(SimTime::date_string),
                    deliveries: p.deliveries.iter().map(|d| d.date_string()).collect(),
                    revised: p.revised.map(SimTime::date_string),
                    paid: p.paid.map(SimTime::date_string),
                    slots: p.slots(d).iter().map(ToString::to_string).collect(),
                    visits: p.visits.values().map(Vec::len).sum(),
                    attended: p.visits.get(&id).map_or(0, Vec::len),
                }
            })
            .collect()
    }
}

#[cfg(test)]
mod tests;
