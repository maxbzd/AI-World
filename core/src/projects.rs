//! Shared drafts. Both residents must consent and actually contribute. The event
//! stream is the source of truth: a draft never grants ownership, money or a job.
use crate::{
    model::{Primitive, ResidentId, ResolvedAction},
    time::SimTime,
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Debug, Copy, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Invited,
    Active,
    Finished,
    Declined,
    Stopped,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Entry {
    pub author: ResidentId,
    pub date: String,
    pub minutes: u32,
    pub text: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Project {
    pub id: u32,
    pub title: String,
    pub brief: String,
    pub team: [ResidentId; 2],
    pub status: Status,
    pub entries: Vec<Entry>,
    pub effort: [u32; 2],
    pub updated: String,
}
impl Project {
    pub fn open(&self) -> bool {
        matches!(self.status, Status::Invited | Status::Active)
    }
    pub fn side(&self, who: ResidentId) -> Option<usize> {
        self.team.iter().position(|&id| id == who)
    }
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct Projects {
    items: BTreeMap<u32, Project>,
    by_member: BTreeMap<ResidentId, Vec<u32>>,
}

impl Projects {
    pub fn for_member(&self, who: ResidentId) -> impl Iterator<Item = &Project> {
        self.by_member
            .get(&who)
            .into_iter()
            .flatten()
            .rev()
            .map(|id| &self.items[id])
    }
    fn next(&self) -> Option<u32> {
        self.items
            .last_key_value()
            .map_or(Some(1), |(id, _)| id.checked_add(1))
    }
    fn visible(&self, id: u32, who: ResidentId) -> Result<&Project, &'static str> {
        self.items
            .get(&id)
            .filter(|p| p.team.contains(&who) && p.open())
            .ok_or("Нет такого открытого проекта")
    }
    pub fn validate(
        &self,
        world: &World,
        who: ResidentId,
        at: SimTime,
        p: &Primitive,
    ) -> Result<Change, &'static str> {
        use Primitive::*;
        let valid = |s: &str, max| !s.trim().is_empty() && s.chars().count() <= max;
        let me = &world.residents[&who];
        if !me.alive || me.age(at) < 14 {
            return Err("Участник недоступен");
        }
        match p {
            Collaborate { with, title, brief } => {
                if *with == who
                    || !world
                        .residents
                        .get(with)
                        .is_some_and(|r| r.alive && r.age(at) >= 14)
                    || !(me.threads.contains_key(with) || me.relations.contains_key(with))
                {
                    return Err("Нужен знакомый, который может ответить");
                }
                if !valid(title, 70) || !valid(brief, 220) {
                    return Err("Нужны короткое название и описание результата");
                }
                if self
                    .for_member(who)
                    .any(|p| p.open() && p.team.contains(with))
                {
                    return Err("У вас уже есть общее дело");
                }
                if [who, *with]
                    .iter()
                    .any(|id| self.for_member(*id).filter(|p| p.open()).count() >= 3)
                {
                    return Err("Сначала разберитесь с текущими проектами");
                }
                let id = self.next().ok_or("Лимит проектов")?;
                Ok(Change::Mail(
                    *with,
                    format!("Предлагаю вместе подготовить «{title}» (№{id}). {brief} Возьмёшься?"),
                ))
            }
            ProjectReply { project, accept } => {
                let draft = self.visible(*project, who)?;
                if draft.team[1] != who || draft.status != Status::Invited {
                    return Err("Ответить может только приглашённый и только один раз");
                }
                let response = if *accept {
                    "Давай сделаем это вместе"
                } else {
                    "Сейчас не смогу присоединиться"
                };
                Ok(Change::Mail(
                    draft.team[0],
                    format!("«{}» (№{project}). {response}.", draft.title),
                ))
            }
            Contribute {
                project,
                entry,
                minutes,
            } => {
                let draft = self.visible(*project, who)?;
                if draft.status != Status::Active {
                    return Err("Сначала дождитесь согласия");
                }
                let i = draft.side(who).unwrap();
                if !valid(entry, 360)
                    || draft
                        .entries
                        .iter()
                        .any(|e| e.text.trim().to_lowercase() == entry.trim().to_lowercase())
                {
                    return Err("Нужен новый фрагмент работы до 360 символов");
                }
                if !matches!(*minutes, 30 | 60 | 90 | 120) || draft.effort[i] + minutes > 120 {
                    return Err("Выберите 30, 60, 90 или 120 минут в пределах своей доли");
                }
                if me.body.energy < 15.0 + *minutes as f32 / 10.0 {
                    return Err("Нужно отдохнуть перед работой");
                }
                Ok(Change::Work {
                    partner: draft.team[1 - i],
                    finished: draft.effort[i] + minutes == 120 && draft.effort[1 - i] == 120,
                    minutes: *minutes,
                })
            }
            StopProject { project } => {
                let draft = self.visible(*project, who)?;
                let i = draft.side(who).unwrap();
                Ok(Change::Mail(
                    draft.team[1 - i],
                    format!("Пока прекращаю работу над «{}» (№{project}).", draft.title),
                ))
            }
            _ => Err("Неизвестное действие"),
        }
    }

    pub fn record(
        &mut self,
        who: ResidentId,
        t: SimTime,
        action: &ResolvedAction,
    ) -> Option<&Project> {
        use Primitive::*;
        if !action.ok {
            return None;
        }
        let id = match &action.primitive {
            Collaborate { with, title, brief } => {
                let id = self.next()?;
                let team = [who, *with];
                for member in team {
                    self.by_member.entry(member).or_default().push(id);
                }
                self.items.insert(
                    id,
                    Project {
                        id,
                        title: title.clone(),
                        brief: brief.clone(),
                        team,
                        status: Status::Invited,
                        entries: vec![],
                        effort: [0, 0],
                        updated: t.date_string(),
                    },
                );
                id
            }
            ProjectReply { project, accept } => {
                self.items.get_mut(project)?.status = if *accept {
                    Status::Active
                } else {
                    Status::Declined
                };
                *project
            }
            Contribute {
                project,
                entry,
                minutes,
            } => {
                let p = self.items.get_mut(project)?;
                let i = p.side(who)?;
                p.effort[i] += minutes;
                p.entries.push(Entry {
                    author: who,
                    date: t.date_string(),
                    text: entry.clone(),
                    minutes: *minutes,
                });
                if p.effort == [120, 120] {
                    p.status = Status::Finished;
                }
                *project
            }
            StopProject { project } => {
                self.items.get_mut(project)?.status = Status::Stopped;
                *project
            }
            _ => return None,
        };
        self.items.get_mut(&id)?.updated = t.date_string();
        self.items.get(&id)
    }

    pub fn close_for(&mut self, who: ResidentId, t: SimTime) {
        for id in self.by_member.get(&who).into_iter().flatten() {
            if let Some(p) = self.items.get_mut(id).filter(|p| p.open()) {
                p.status = Status::Stopped;
                p.updated = t.date_string();
            }
        }
    }
}
pub enum Change {
    Mail(ResidentId, String),
    Work {
        partner: ResidentId,
        finished: bool,
        minutes: u32,
    },
}
