//! Versioned charters for existing R6 clubs. No extra identity, scheduler or journal.
use super::*;
use crate::world::Group;
use std::collections::BTreeSet;

pub fn enabled() -> bool {
    std::env::var_os("AIWORLD_INSTITUTIONS").as_deref() == Some(std::ffi::OsStr::new("open"))
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Floor {
    #[default]
    Members,
    Chair,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Choice {
    Yes,
    No,
    Abstain,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Discussion,
    Voting,
    NoQuorum,
    Tie,
    Rejected,
    Scheduled,
    Effective,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Target {
    Set(Floor),
    Restore(u32),
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "step", rename_all = "snake_case", deny_unknown_fields)]
pub enum Move {
    Propose {
        target: Target,
        reason: String,
        quorum: u8,
        days: u8,
    },
    Discuss {
        proposal: u32,
        text: String,
    },
    Amend {
        proposal: u32,
        quorum: u8,
        days: u8,
    },
    Open {
        proposal: u32,
    },
    Cast {
        proposal: u32,
        choice: Choice,
    },
    Withdraw {
        proposal: u32,
    },
    Transfer {
        to: Id,
    },
    Alternative {
        name: String,
        mission: String,
    },
}
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Version {
    pub number: u32,
    pub floor: Floor,
    pub since: SimTime,
    pub proposal: u32,
}
#[derive(Debug, Clone, Serialize)]
struct Proposal {
    id: u32,
    author: Id,
    target: Target,
    floor: Floor,
    reason: String,
    quorum: u8,
    days: u8,
    initiated: SimTime,
    due: Option<SimTime>,
    eligible: BTreeSet<Id>,
    votes: BTreeMap<Id, Choice>,
    comments: Vec<(Id, String)>,
}
impl Proposal {
    fn counts(&self) -> (usize, usize, usize) {
        self.votes.values().fold((0, 0, 0), |(y, n, a), c| match c {
            Choice::Yes => (y + 1, n, a),
            Choice::No => (y, n + 1, a),
            Choice::Abstain => (y, n, a + 1),
        })
    }
    fn required(&self) -> usize {
        (self.eligible.len() * usize::from(self.quorum)).div_ceil(100)
    }
    fn phase(&self, t: SimTime) -> Phase {
        let Some(due) = self.due else {
            return Phase::Discussion;
        };
        if t < due {
            return Phase::Voting;
        }
        let (y, n, a) = self.counts();
        if y + n + a < self.required() {
            Phase::NoQuorum
        } else if y == n {
            Phase::Tie
        } else if y < n {
            Phase::Rejected
        } else if t < due.plus_days(1) {
            Phase::Scheduled
        } else {
            Phase::Effective
        }
    }
}
#[derive(Debug, Clone, Default, Serialize)]
struct Book {
    serial: u32,
    history: Vec<Version>,
    current: Option<Proposal>,
}
impl Book {
    fn latest(&self, t: SimTime, origin: SimTime) -> Version {
        let prev = self.history.last().cloned().unwrap_or(Version {
            number: 0,
            floor: Floor::Members,
            since: origin,
            proposal: 0,
        });
        if let Some(p) = &self.current
            && p.phase(t) == Phase::Effective
        {
            Version {
                number: prev.number + 1,
                floor: p.floor,
                since: p.due.expect("effective vote has deadline").plus_days(1),
                proposal: p.id,
            }
        } else {
            prev
        }
    }
}
#[derive(Debug, Clone, Default, Serialize)]
pub struct Registry(BTreeMap<u32, Book>);
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct View {
    pub group: u32,
    pub chair: Id,
    pub current: Version,
    pub versions: Vec<Version>,
    pub serial: u32,
    pub proposal: Option<u32>,
    pub author: Option<Id>,
    pub phase: Option<Phase>,
    pub reason: Option<String>,
    pub target: Option<Target>,
    #[serde(default)]
    pub proposed_floor: Option<Floor>,
    pub quorum_percent: Option<u8>,
    pub days: Option<u8>,
    pub deadline: Option<SimTime>,
    pub effective_if_passed: Option<SimTime>,
    pub required: Option<usize>,
    pub yes: usize,
    pub no: usize,
    pub abstained: usize,
    pub can_participate: bool,
    pub may_vote: bool,
    pub comments: Vec<(Id, String)>,
}
fn eligible(people: &BTreeMap<Id, Resident>, id: Id, t: SimTime) -> bool {
    people
        .get(&id)
        .is_some_and(|r| !r.real && r.age(t) >= 18 && crate::life::available(r, t))
}
impl Registry {
    pub fn has_club(&self, group: u32) -> bool {
        self.0.contains_key(&group)
    }
    pub fn empty(&self) -> bool {
        self.0.is_empty()
    }
    pub(crate) fn joined(&mut self, group: u32) {
        if let Some(b) = self.0.get_mut(&group) {
            b.serial += 1;
        }
    }
    pub(super) fn remove_member(&mut self, g: u32, id: Id, empty: bool) {
        if empty {
            self.0.remove(&g);
            return;
        }
        if let Some(b) = self.0.get_mut(&g) {
            b.serial += 1;
            if b.current
                .as_ref()
                .is_some_and(|p| p.author == id && p.due.is_none())
            {
                b.current = None
            }
        }
    }
    pub(super) fn floor(&self, g: &Group, t: SimTime) -> Floor {
        self.0
            .get(&g.id)
            .map(|b| b.latest(t, g.founded).floor)
            .unwrap_or_default()
    }
    pub fn view(
        &self,
        people: &BTreeMap<Id, Resident>,
        g: &Group,
        id: Id,
        t: SimTime,
    ) -> Option<View> {
        if !g.members.contains(&id) {
            return None;
        }
        let b = self.0.get(&g.id);
        let p = b.and_then(|b| b.current.as_ref());
        let phase = p.map(|p| p.phase(t));
        let (y, n, a) = p.map(|p| p.counts()).unwrap_or_default();
        let current = b.map(|b| b.latest(t, g.founded)).unwrap_or(Version {
            number: 0,
            floor: Floor::Members,
            since: g.founded,
            proposal: 0,
        });
        let mut versions = vec![Version {
            number: 0,
            floor: Floor::Members,
            since: g.founded,
            proposal: 0,
        }];
        if let Some(b) = b {
            versions.extend(b.history.iter().cloned());
        }
        if versions.last() != Some(&current) {
            versions.push(current.clone())
        }
        Some(View {
            group: g.id,
            chair: g.chair()?,
            current,
            versions,
            serial: b.map_or(0, |b| b.serial),
            proposal: p.map(|p| p.id),
            author: p.map(|p| p.author),
            phase,
            reason: p.map(|p| p.reason.clone()),
            target: p.map(|p| p.target),
            proposed_floor: p.map(|p| p.floor),
            quorum_percent: p.map(|p| p.quorum),
            days: p.map(|p| p.days),
            deadline: p.and_then(|p| p.due),
            effective_if_passed: p.and_then(|p| p.due).map(|d| d.plus_days(1)),
            required: p.filter(|p| p.due.is_some()).map(|p| p.required()),
            yes: y,
            no: n,
            abstained: a,
            can_participate: eligible(people, id, t),
            may_vote: eligible(people, id, t)
                && phase == Some(Phase::Voting)
                && p.is_some_and(|p| p.eligible.contains(&id) && !p.votes.contains_key(&id)),
            comments: p.map(|p| p.comments.clone()).unwrap_or_default(),
        })
    }
    pub(super) fn check(
        &self,
        w: &World,
        id: Id,
        t: SimTime,
        group: u32,
        serial: u32,
        op: &Move,
    ) -> Result<Change, &'static str> {
        if !eligible(&w.residents, id, t) {
            return Err("Нужен доступный совершеннолетний вымышленный участник");
        }
        let g = w
            .groups
            .get(&group)
            .filter(|g| g.members.contains(&id))
            .ok_or("Только действующие участники клуба")?;
        let v = self.view(&w.residents, g, id, t).ok_or("Клуб недоступен")?;
        if v.serial != serial {
            return Err("Обновите карточку: версия предложения изменилась");
        }
        let p = self.0.get(&group).and_then(|b| b.current.as_ref());
        let terms = |q: u8, d: u8| (1..=100).contains(&q) && (1..=30).contains(&d);
        let draft = |i: u32| p.is_some_and(|p| p.id == i && p.due.is_none());
        let desc = match op {
            Move::Propose {
                target,
                reason,
                quorum,
                days,
            } => {
                if matches!(
                    v.phase,
                    Some(Phase::Discussion | Phase::Voting | Phase::Scheduled)
                ) || !valid(reason, 180)
                    || !terms(*quorum, *days)
                    || g.members
                        .iter()
                        .filter(|&&m| eligible(&w.residents, m, t))
                        .take(2)
                        .count()
                        < 2
                {
                    return Err(
                        "Нужно свободное обсуждение, обоснование, кворум 1–100%, срок 1–30 дней и два участника",
                    );
                }
                let floor = match target {
                    Target::Set(f) => *f,
                    Target::Restore(index) => {
                        v.versions
                            .iter()
                            .find(|x| x.number == *index)
                            .ok_or("Версии нет в истории этого клуба")?
                            .floor
                    }
                };
                if floor == v.current.floor {
                    return Err("Предложение не меняет право");
                }
                "Поставлен вопрос об уставе; автор ещё не голосовал"
            }
            Move::Discuss { proposal, text }
                if draft(*proposal)
                    && valid(text, 180)
                    && p.is_some_and(|p| p.comments.len() < 32) =>
            {
                "Участник обсудил условия"
            }
            Move::Amend {
                proposal,
                quorum,
                days,
            } if draft(*proposal)
                && v.author == Some(id)
                && terms(*quorum, *days)
                && p.is_some_and(|p| (p.quorum, p.days) != (*quorum, *days)) =>
            {
                "До открытия уточнены кворум и срок"
            }
            Move::Open { proposal }
                if draft(*proposal)
                    && v.author == Some(id)
                    && g.members
                        .iter()
                        .filter(|&&m| eligible(&w.residents, m, t))
                        .take(2)
                        .count()
                        >= 2 =>
            {
                "Состав избирателей, кворум и срок зафиксированы"
            }
            Move::Cast { proposal, .. } if v.proposal == Some(*proposal) && v.may_vote => {
                "Учтён один голос"
            }
            Move::Withdraw { proposal } if draft(*proposal) && v.author == Some(id) => {
                "Обсуждение отозвано до начала голосования"
            }
            Move::Transfer { to }
                if g.chair() == Some(id)
                    && *to != id
                    && g.members.contains(to)
                    && eligible(&w.residents, *to, t) =>
            {
                "Полномочия организатора переданы участнику"
            }
            Move::Alternative { name, mission } => {
                return w.society.validate(
                    w,
                    id,
                    t,
                    0,
                    &Action::Found {
                        name: name.clone(),
                        mission: mission.clone(),
                    },
                );
            }
            _ => return Err("Шаг не разрешён: проверьте срок, версию, состав и предыдущий голос"),
        };
        Ok(Change::Local(desc.into()))
    }
    pub(super) fn record(
        &mut self,
        people: &BTreeMap<Id, Resident>,
        g: &Group,
        id: Id,
        t: SimTime,
        op: &Move,
    ) {
        let b = self.0.entry(g.id).or_default();
        b.serial += 1;
        match op {
            Move::Propose {
                target,
                reason,
                quorum,
                days,
            } => {
                let prev = b.latest(t, g.founded);
                if prev.number > 0 && b.history.last().is_none_or(|v| v.number < prev.number) {
                    b.history.push(prev)
                }
                let floor = match target {
                    Target::Set(f) => *f,
                    Target::Restore(0) => Floor::Members,
                    Target::Restore(n) => b
                        .history
                        .iter()
                        .find(|v| v.number == *n)
                        .map_or(Floor::Members, |v| v.floor),
                };
                b.current = Some(Proposal {
                    id: b.serial,
                    author: id,
                    target: *target,
                    floor,
                    reason: reason.trim().into(),
                    quorum: *quorum,
                    days: *days,
                    initiated: t,
                    due: None,
                    eligible: BTreeSet::new(),
                    votes: BTreeMap::new(),
                    comments: vec![],
                })
            }
            Move::Transfer { .. } => {} // Native Group::chair is updated by the world fold.
            Move::Withdraw { .. } => b.current = None,
            Move::Alternative { .. } => {}
            other => {
                if let Some(p) = &mut b.current {
                    match other {
                        Move::Discuss { text, .. } => p.comments.push((id, text.trim().into())),
                        Move::Amend { quorum, days, .. } => {
                            p.quorum = *quorum;
                            p.days = *days
                        }
                        Move::Open { .. } => {
                            p.eligible = g
                                .members
                                .iter()
                                .copied()
                                .filter(|&m| eligible(people, m, t))
                                .collect();
                            p.due = Some(t.plus_days(i64::from(p.days)))
                        }
                        Move::Cast { choice, .. } => {
                            p.votes.entry(id).or_insert(*choice);
                        }
                        _ => {}
                    }
                }
            }
        }
    }
}

/// A resident may simply pursue a different intention. Only ordinary reflection slots are used.
pub fn decide(
    v: &crate::mind::ResidentView,
    reason: crate::model::WakeReason,
    mut rng: crate::rng::Rng,
) -> Option<crate::mind::ReflectResponse> {
    use crate::model::WakeReason;
    if !matches!(reason, WakeReason::Weekly | WakeReason::Message)
        || v.age < 18
        || v.energy < 25.0
        || !rng.chance(0.33)
    {
        return None;
    }
    for c in &v.society.charters {
        let Some(council) = v.society.councils.iter().find(|x| x.group == c.group) else {
            continue;
        };
        if !c.can_participate || council.members < 2 {
            continue;
        }
        let (wish, change) = match (c.phase, c.proposal) {
            (Some(Phase::Discussion), Some(p)) if c.author == Some(v.id) => {
                if !c.comments.is_empty()
                    && c.quorum_percent.is_some_and(|q| q > 50)
                    && v.traits.agreeableness > 0.45
                {
                    (
                        "Учту замечание о явке и дам участникам две недели.",
                        Move::Amend {
                            proposal: p,
                            quorum: 50,
                            days: 14,
                        },
                    )
                } else {
                    (
                        "Пора закрепить условия и открыть голосование.",
                        Move::Open { proposal: p },
                    )
                }
            }
            (Some(Phase::Discussion), Some(p)) if !c.comments.iter().any(|(id, _)| *id == v.id) => {
                let text = if c.quorum_percent.unwrap_or(0) > 50 {
                    "Не у всех свободен вечер. Предлагаю кворум в половину участников."
                } else {
                    "Оставим время тем, кто заходит не каждый день."
                };
                (
                    "Обсудим условия до первого голоса.",
                    Move::Discuss {
                        proposal: p,
                        text: text.into(),
                    },
                )
            }
            (Some(Phase::Voting), Some(p)) if c.may_vote => {
                let restrict = c.proposed_floor == Some(Floor::Chair);
                let prefers_chair = v.traits.conscientiousness - v.traits.openness > 0.15
                    || (v.id == c.chair && v.traits.agreeableness < 0.5);
                let choice = if rng.chance(0.12) {
                    Choice::Abstain
                } else if prefers_chair == restrict {
                    Choice::Yes
                } else {
                    Choice::No
                };
                (
                    "Выражу свою позицию по уставу клуба.",
                    Move::Cast {
                        proposal: p,
                        choice,
                    },
                )
            }
            (Some(Phase::Effective), _)
                if c.current.floor == Floor::Chair
                    && v.id != c.chair
                    && v.traits.openness > 0.72
                    && rng.chance(0.12) =>
            {
                let name = format!("Свободный круг {}.{}", c.group, v.id);
                if v.society.councils.len() >= 4
                    || v.society.councils.iter().any(|g| g.name == name)
                {
                    let wish = "Уйду из клуба: теперь мой вопрос не попадёт на повестку.";
                    return Some(crate::mind::ReflectResponse {
                        lookup: None,
                        thought: wish.into(),
                        intents: vec![wish.into()],
                        actions: vec![vec![Primitive::LeaveGroup { group: c.group }]],
                    });
                }
                (
                    "Соберу отдельный круг с открытой повесткой.",
                    Move::Alternative {
                        name,
                        mission: "Каждый участник может поставить вопрос на обсуждение.".into(),
                    },
                )
            }
            (None | Some(Phase::NoQuorum | Phase::Tie | Phase::Rejected | Phase::Effective), _)
                if rng.chance(0.20) =>
            {
                let target = if c.current.floor == Floor::Members {
                    Target::Set(Floor::Chair)
                } else {
                    Target::Restore(0)
                };
                let quorum = if v.traits.conscientiousness > 0.55 {
                    67
                } else {
                    50
                };
                let days = if v.job.is_some() { 14 } else { 7 };
                (
                    "Обсудим, кто вносит обычные предложения.",
                    Move::Propose {
                        target,
                        reason: "Изменить порядок внесения вопросов на собрание.".into(),
                        quorum,
                        days,
                    },
                )
            }
            _ => continue,
        };
        return Some(crate::mind::ReflectResponse {
            lookup: None,
            thought: wish.into(),
            intents: vec![wish.into()],
            actions: vec![vec![Primitive::Society {
                action: Action::Charter {
                    group: c.group,
                    serial: c.serial,
                    change,
                },
            }]],
        });
    }
    None
}

/// A resolution shares one free-form intent across its primitives. One internal
/// operation makes its narrative private, including refusals and mixed resolutions.
pub fn internal_receipt(actions: &[ResolvedAction]) -> bool {
    actions.iter().any(|a| internal_primitive(&a.primitive))
}
pub fn internal_primitive(p: &Primitive) -> bool {
    matches!(p, Primitive::Society { action: Action::Charter { .. } })
}

/// Reject a damaged accepted receipt on reload, even if the experiment is disabled.
/// A declined attempt never granted rights and cannot carry side effects.
pub fn check_replay(
    w: &World,
    actor: Id,
    t: SimTime,
    actions: &[ResolvedAction],
) -> anyhow::Result<()> {
    use crate::model::Delta;
    use anyhow::{Context, ensure};
    let mut accepted = 0;
    for a in actions {
        let Primitive::Society {
            action:
                Action::Charter {
                    group,
                    serial,
                    change,
                },
        } = &a.primitive
        else {
            continue;
        };
        if !a.ok {
            ensure!(
                a.effects.is_empty() && a.minutes == 0,
                "Отказ по уставу содержит эффект"
            );
            continue;
        }
        accepted += 1;
        let me = w
            .residents
            .get(&actor)
            .filter(|r| r.alive && !r.real)
            .context("Нет действующего игрового участника")?;
        let expected = w
            .society
            .institutions
            .check(w, actor, t, *group, *serial, change)
            .map_err(anyhow::Error::msg)?;
        match expected {
            Change::Local(_) => ensure!(
                a.minutes == 20 && a.effects.is_empty(),
                "Искажён эффект решения по уставу"
            ),
            Change::Found(id, name) => ensure!(
                a.minutes == 120
                    && matches!(a.effects.as_slice(),[(owner,Delta::GroupCreate { id: new,name: label,topic })] if *owner==me.id && *new==id && *label==name && topic=="по приглашению"),
                "Искажено создание альтернативного клуба"
            ),
            _ => anyhow::bail!("Недопустимый эффект устава"),
        }
    }
    if accepted > 0 {
        ensure!(
            actions
                .iter()
                .filter(|a| a.ok
                    && matches!(
                        a.primitive,
                        Primitive::Society { .. }
                            | Primitive::CreateGroup { .. }
                            | Primitive::JoinGroup { .. }
                            | Primitive::LeaveGroup { .. }
                    ))
                .count()
                == 1,
            "Два изменения состава или устава в одном намерении"
        );
    }
    Ok(())
}
