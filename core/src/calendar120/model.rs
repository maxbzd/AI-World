//! Private, versioned projection. The native clock, roster and activity journal remain authoritative.
use crate::{
    model::WorkSchedule,
    time::SimTime,
    world::{Resident, World},
};
use anyhow::{Result, bail, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Zoom,
    Meet,
}
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Member {
    pub answer: Answer,
    pub proposal: Option<i64>,
    pub arrival: Option<i64>,
    pub admitted: bool,
    pub withdrawn: bool,
    pub recording: bool,
    pub spans: Vec<(i64, i64)>,
    pub charged: usize,
    pub event_refs: Vec<i64>,
}
#[derive(Clone, Copy, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Answer {
    #[default]
    Invited,
    Accepted,
    Declined,
    Alternative,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Meeting {
    pub id: u32,
    pub host: u32,
    pub service: Service,
    pub agenda: String,
    pub start: i64,
    pub duration: i64,
    pub version: u64,
    pub members: BTreeMap<u32, Member>,
    pub finished: bool,
    pub minutes: Option<String>,
}
#[derive(Default, Debug, Serialize, Deserialize)]
pub struct Calendar {
    pub enabled: bool,
    pub seq: i64,
    pub next: u32,
    pub zones: BTreeMap<u32, i64>,
    pub auto: BTreeSet<u32>,
    pub rooms: BTreeMap<u32, Meeting>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Switch {
        on: bool,
    },
    Zone {
        offset: i64,
    },
    Auto {
        on: bool,
    },
    Create {
        service: Service,
        agenda: String,
        local_start: i64,
        duration: i64,
    },
    Invite {
        room: u32,
        person: u32,
    },
    Reply {
        room: u32,
        answer: Answer,
        local_alternative: Option<i64>,
    },
    Reschedule {
        room: u32,
        proposer: u32,
    },
    Attend {
        room: u32,
        delay: i64,
    },
    Admit {
        room: u32,
        person: u32,
    },
    Leave {
        room: u32,
    },
    Revoke {
        room: u32,
        person: u32,
    },
    Minutes {
        room: u32,
        text: String,
    },
    Recording {
        room: u32,
        person: u32,
        on: bool,
    },
}
pub fn clean(s: &str, max: usize) -> bool {
    !s.trim().is_empty()
        && s.chars().count() <= max
        && !s.chars().any(|c| c.is_control() && c != '\n')
}
fn window(now: i64, start: i64, duration: i64) -> Result<()> {
    ensure!(
        (5..=240).contains(&duration)
            && start >= now
            && start <= now + 525600
            && start + duration <= SimTime::from_ymd(9999, 12, 31).0,
        "Время: от 5 до 240 минут, не в прошлом и не дальше года"
    );
    Ok(())
}
pub fn work(r: &Resident, t: i64) -> bool {
    if !r.alive {
        return true;
    }
    let schedule = if let Some(o) = &r.occupation {
        o.schedule
    } else {
        match r.profession.as_deref() {
            None => return false,
            Some(_) => WorkSchedule::FullTime,
        }
    };
    let local = SimTime(t);
    let start = 540; // R6 does not store exact shift starts; same explicit anchor as №95.
    (start..start + schedule.minutes(local)).contains(&local.minute_of_day())
}
pub fn overlap(a: i64, b: i64, x: i64, y: i64) -> bool {
    a < y && x < b
}
fn other(rooms: &BTreeMap<u32, Meeting>, skip: u32, id: u32, a: i64, b: i64) -> bool {
    rooms.values().any(|m| {
        m.id != skip
            && !m.finished
            && m.members.get(&id).is_some_and(|p| {
                !p.withdrawn
                    && p.arrival
                        .is_some_and(|t| overlap(a, b, t, m.start + m.duration))
            })
    })
}
fn resident(w: &World, id: u32) -> Result<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| r.alive)
        .ok_or_else(|| anyhow::anyhow!("Нет живого жителя с таким номером"))
}
fn local_time(z: i64, n: i64) -> Result<i64> {
    n.checked_sub(z)
        .ok_or_else(|| anyhow::anyhow!("Некорректное местное время"))
}
impl Calendar {
    pub fn command(&mut self, w: &World, actor: u32, op: &Op) -> Result<()> {
        let now = w.now.0;
        if let Op::Switch { on } = op {
            ensure!(actor == 0, "Настройка мира, не действие жителя");
            if self.enabled && !*on {
                for m in self.rooms.values_mut().filter(|m| !m.finished) {
                    m.finished = true;
                }
            }
            self.enabled = *on;
            return Ok(());
        }
        ensure!(self.enabled, "Календарь выключен");
        let me = resident(w, actor)?;
        let zone = *self.zones.get(&actor).unwrap_or(&0);
        match op {
            Op::Zone { offset } => {
                ensure!(
                    (-720..=840).contains(offset) && offset % 15 == 0,
                    "Смещение от часов мира: −12:00 … +14:00, шаг 15 минут"
                );
                self.zones.insert(actor, *offset);
            }
            Op::Auto { on } => {
                if *on {
                    self.auto.insert(actor);
                } else {
                    self.auto.remove(&actor);
                }
            }
            Op::Create {
                service,
                agenda,
                local_start,
                duration,
            } => {
                ensure!(
                    self.rooms.len() < 4096 && clean(agenda, 500),
                    "Проверьте повестку (1–500 символов) или лимит встреч"
                );
                let start = local_time(zone, *local_start)?;
                window(now, start, *duration)?;
                self.next = self
                    .next
                    .checked_add(1)
                    .ok_or_else(|| anyhow::anyhow!("Исчерпаны номера"))?;
                let id = self.next;
                self.rooms.insert(
                    id,
                    Meeting {
                        id,
                        host: actor,
                        service: *service,
                        agenda: agenda.trim().into(),
                        start,
                        duration: *duration,
                        version: 1,
                        members: [(
                            actor,
                            Member {
                                answer: Answer::Accepted,
                                admitted: true,
                                ..Default::default()
                            },
                        )]
                        .into(),
                        finished: false,
                        minutes: None,
                    },
                );
            }
            _ => {
                let key = match op {
                    Op::Invite { room, .. }
                    | Op::Reply { room, .. }
                    | Op::Reschedule { room, .. }
                    | Op::Attend { room, .. }
                    | Op::Admit { room, .. }
                    | Op::Leave { room }
                    | Op::Revoke { room, .. }
                    | Op::Minutes { room, .. }
                    | Op::Recording { room, .. } => *room,
                    _ => unreachable!(),
                };
                let m = self
                    .rooms
                    .get(&key)
                    .ok_or_else(|| anyhow::anyhow!("Встреча недоступна"))?;
                let actor_member = m
                    .members
                    .get(&actor)
                    .filter(|p| !p.withdrawn)
                    .ok_or_else(|| anyhow::anyhow!("Встреча недоступна"))?;
                let host = m.host == actor;
                let end = m.start + m.duration;
                if let Op::Attend { delay, .. } = op {
                    ensure!(*delay >= 0 && *delay < m.duration, "Некорректное опоздание");
                    let at = (m.start + delay).max(now);
                    ensure!(
                        actor_member.answer == Answer::Accepted && !m.finished && at < end,
                        "Сначала подтвердите приглашение, пока встреча не закончена"
                    );
                    ensure!(
                        !(at..end).any(|t| work(me, t)),
                        "Пересечение с рабочей сменой"
                    );
                    ensure!(
                        !other(&self.rooms, key, actor, at, end),
                        "В это время уже выбрана другая встреча"
                    );
                }
                let m = self.rooms.get_mut(&key).unwrap();
                match op {
                    Op::Invite { person, .. } => {
                        ensure!(
                            host && !m.finished && now < end,
                            "Только организатор действующей встречи"
                        );
                        resident(w, *person)?;
                        ensure!(
                            m.members.contains_key(person) || m.members.len() < 32,
                            "До 32 участников"
                        );
                        ensure!(
                            !m.members.get(person).is_some_and(|p| p.withdrawn),
                            "Участие прекращено"
                        );
                        m.members.entry(*person).or_default();
                    }
                    Op::Reply {
                        answer,
                        local_alternative,
                        ..
                    } => {
                        ensure!(!host && !m.finished && now < end, "Нельзя изменить ответ");
                        ensure!(*answer != Answer::Invited, "Требуется ответ");
                        let p = m.members.get_mut(&actor).unwrap();
                        let alt = match (answer, local_alternative) {
                            (Answer::Alternative, Some(l)) => {
                                let a = local_time(zone, *l)?;
                                window(now, a, m.duration)?;
                                ensure!(a != m.start, "Это прежнее время");
                                Some(a)
                            }
                            (Answer::Alternative, None) => bail!("Укажите другое время"),
                            (_, Some(_)) => bail!("Лишнее время"),
                            _ => None,
                        };
                        ensure!(
                            now < m.start || p.arrival.is_none(),
                            "Встреча уже идёт: используйте выход"
                        );
                        p.proposal = alt;
                        p.answer = *answer;
                        if *answer != Answer::Accepted {
                            p.arrival = None;
                        }
                    }
                    Op::Reschedule { proposer, .. } => {
                        ensure!(
                            host && !m.finished && now < m.start,
                            "Перенос возможен до начала организатором"
                        );
                        let a = m
                            .members
                            .get(proposer)
                            .filter(|p| !p.withdrawn)
                            .and_then(|p| p.proposal)
                            .ok_or_else(|| anyhow::anyhow!("Нет действующего предложения"))?;
                        window(now, a, m.duration)?;
                        m.start = a;
                        m.version += 1;
                        for (&rid, p) in &mut m.members {
                            p.proposal = None;
                            p.arrival = None;
                            p.admitted = rid == m.host;
                            if !p.withdrawn && p.answer != Answer::Declined {
                                p.answer = if rid == m.host {
                                    Answer::Accepted
                                } else {
                                    Answer::Invited
                                };
                            }
                        }
                    }
                    Op::Attend { delay, .. } => {
                        let p = m.members.get_mut(&actor).unwrap();
                        ensure!(p.arrival.is_none(), "Решение явиться уже зафиксировано");
                        p.arrival = Some((m.start + delay).max(now));
                    }
                    Op::Admit { person, .. } => {
                        ensure!(
                            host && !m.finished && m.service == Service::Zoom,
                            "Допуск только в зал Zoom организатором"
                        );
                        let p = m
                            .members
                            .get_mut(person)
                            .filter(|p| !p.withdrawn)
                            .ok_or_else(|| anyhow::anyhow!("Нет участника"))?;
                        p.admitted = true;
                    }
                    Op::Leave { .. } | Op::Revoke { .. } => {
                        let who = if let Op::Revoke { person, .. } = op {
                            ensure!(host && *person != actor, "Чужой доступ меняет организатор");
                            *person
                        } else {
                            actor
                        };
                        let p = m
                            .members
                            .get_mut(&who)
                            .ok_or_else(|| anyhow::anyhow!("Нет участника"))?;
                        p.withdrawn = true;
                        p.recording = false;
                        p.arrival = None;
                        p.proposal = None;
                        if who == m.host {
                            m.finished = true;
                        }
                    }
                    Op::Minutes { text, .. } => {
                        ensure!(
                            host && m.finished
                                && clean(text, 2000)
                                && m.members[&actor].charged > 0,
                            "Протокол доступен после состоявшейся встречи"
                        );
                        m.minutes = Some(text.trim().into());
                    }
                    Op::Recording { person, on, .. } => {
                        ensure!(host && m.minutes.is_some(), "Нет доступной записи");
                        let p = m
                            .members
                            .get_mut(person)
                            .filter(|p| !p.withdrawn && p.charged > 0)
                            .ok_or_else(|| anyhow::anyhow!("Не было действительного участия"))?;
                        p.recording = *on;
                    }
                    _ => unreachable!(),
                }
            }
        }
        Ok(())
    }
    /// Explicitly opt-in, deterministic policy. An invitation is never itself permission to participate.
    pub fn decisions(&mut self, w: &World, now: i64) {
        if !self.enabled {
            return;
        }
        let mut choices = vec![];
        for m in self
            .rooms
            .values()
            .filter(|m| !m.finished && now < m.start + m.duration)
        {
            for (&rid, p) in &m.members {
                if rid == m.host
                    || !self.auto.contains(&rid)
                    || p.withdrawn
                    || p.answer != Answer::Invited
                {
                    continue;
                }
                let Ok(r) = resident(w, rid) else { continue };
                let from = m.start.max(now);
                let until = m.start + m.duration;
                if (from..until).any(|t| work(r, t)) || other(&self.rooms, m.id, rid, from, until) {
                    let alt = (1..=96).map(|i| until + 30 * i).find(|&a| {
                        !(a..a + m.duration).any(|t| work(r, t))
                            && !other(&self.rooms, m.id, rid, a, a + m.duration)
                    });
                    choices.push((
                        m.id,
                        rid,
                        if alt.is_some() {
                            Answer::Alternative
                        } else {
                            Answer::Declined
                        },
                        alt,
                        None,
                    ));
                } else if r.traits.extraversion
                    + r.traits.agreeableness
                    + r.relations.get(&m.host).copied().unwrap_or(0.) / 100.
                    >= 0.85
                {
                    choices.push((
                        m.id,
                        rid,
                        Answer::Accepted,
                        None,
                        Some(
                            (from + ((1. - r.traits.conscientiousness).clamp(0., 1.) * 8.) as i64)
                                .min(until - 1),
                        ),
                    ));
                } else {
                    choices.push((m.id, rid, Answer::Declined, None, None));
                }
            }
        }
        for (room, rid, ans, proposal, arrival) in choices {
            let end = self.rooms[&room].start + self.rooms[&room].duration;
            let conflict = arrival.is_some_and(|at| other(&self.rooms, room, rid, at, end));
            let p = self
                .rooms
                .get_mut(&room)
                .unwrap()
                .members
                .get_mut(&rid)
                .unwrap();
            p.answer = if conflict { Answer::Declined } else { ans };
            p.proposal = proposal;
            p.arrival = if conflict { None } else { arrival };
        }
    }
}

#[cfg(test)]
mod boundary_tests {
    use super::*;
    #[test]
    fn fixed_offset_and_half_open_edges() {
        assert_eq!(local_time(345, 90).unwrap(), -255);
        assert!(local_time(840, i64::MIN).is_err());
        assert!(!overlap(60, 75, 75, 76));
        assert!(overlap(60, 75, 74, 76));
        assert!(window(20, 20, 5).is_ok());
        assert!(window(20, 19, 5).is_err());
        assert!(window(0, i64::MAX, 240).is_err());
        assert!(window(0, 10, 241).is_err());
    }
    #[test]
    fn reject_unrecognized_claims_at_command_boundary() {
        // A caller cannot supply fabricated duration, balance, arrival or an address in place of a resident id.
        for input in [
            r#"{"kind":"attend","room":1,"delay":1,"charged":60}"#,
            r#"{"kind":"invite","room":1,"person":"1"}"#,
            r#"{"kind":"create","service":"external","agenda":"a","local_start":90,"duration":30}"#,
        ] {
            assert!(serde_json::from_str::<Op>(input).is_err());
        }
    }
}
