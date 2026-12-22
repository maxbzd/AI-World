//! Optional, offline story spaces. The raw event is for replay, never for a reader.
use crate::{events::Event, sim::Sim, time::SimTime, world::World};
use anyhow::{Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "op", deny_unknown_fields)]
pub enum Move {
    Story,
    Invite { room: u8, to: u32 },
    Accept { room: u8 },
    Decline { room: u8 },
    Leave { room: u8 },
    Revoke { room: u8, to: u32 },
    Close { room: u8 },
    Discuss { room: u8, text: String },
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Record {
    pub actor: u32,
    pub step: u64,
    pub action: Move,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Mode {
    Public,
    Link,
    Private,
    Alias,
}
const SPACES: [(Mode, &str, &str); 4] = [
    (
        Mode::Public,
        "Городская афиша",
        "Открытый календарь творческих встреч.",
    ),
    (
        Mode::Link,
        "Малая сцена",
        "Черновик программы следующего вечера.",
    ),
    (
        Mode::Private,
        "Независимое издательство",
        "Редакция выбирает обложку нового альманаха.",
    ),
    (
        Mode::Alias,
        "Комната эха",
        "Музыканты готовят камерный сет.",
    ),
];
#[derive(Clone, Debug, Default)]
struct Space {
    owner: u32,
    closed: bool,
    passes: BTreeMap<u32, i64>,
    members: BTreeMap<u32, u32>,
    serial: u32,
    lines: Vec<(u32, String)>,
}
#[derive(Clone, Debug, Default)]
pub struct Hidden {
    rooms: BTreeMap<u8, Space>,
    last: BTreeMap<u32, (u64, Move)>,
    opened: BTreeSet<u32>,
}
fn live(w: &World, id: u32) -> bool {
    w.residents.get(&id).is_some_and(|r| r.alive && !r.real)
}
fn host(w: &World, visitor: u32) -> Option<u32> {
    w.residents
        .keys()
        .copied()
        .find(|id| *id != visitor && live(w, *id))
}
fn story_available(w: &World, visitor: u32) -> bool {
    w.hidden.rooms.is_empty() && live(w, visitor) && host(w, visitor).is_some()
}
fn mode(room: u8) -> Mode {
    SPACES[room as usize].0
}
impl Space {
    fn pass(&self, actor: u32, now: i64) -> bool {
        !self.closed && self.passes.get(&actor).is_some_and(|d| now < *d)
    }
    fn member(&self, actor: u32) -> bool {
        !self.closed && self.members.contains_key(&actor)
    }
}
pub fn check(w: &World, at: SimTime, r: &Record) -> Result<()> {
    let h = &w.hidden;
    let a = r.actor;
    ensure!(live(w, a), "Герой недоступен");
    ensure!(
        at.0 >= 0 && at.0.checked_add(1440).is_some(),
        "Неверное время"
    );
    ensure!(
        r.step > 0 && r.step == h.step(a).checked_add(1).unwrap_or(0),
        "Обновите экран"
    );
    let room = match &r.action {
        Move::Story => {
            ensure!(story_available(w, a), "Сюжет недоступен");
            return Ok(());
        }
        Move::Invite { room, .. }
        | Move::Accept { room }
        | Move::Decline { room }
        | Move::Leave { room }
        | Move::Revoke { room, .. }
        | Move::Close { room }
        | Move::Discuss { room, .. } => *room,
    };
    let Some(s) = h.rooms.get(&room).filter(|s| !s.closed) else {
        bail!("Недоступно")
    };
    match &r.action {
        Move::Invite { to, .. } => ensure!(
            a == s.owner
                && live(w, *to)
                && *to != a
                && !s.member(*to)
                && !s.pass(*to, at.0)
                && matches!(mode(room), Mode::Private | Mode::Alias),
            "Недоступно"
        ),
        Move::Accept { .. } | Move::Decline { .. } => ensure!(
            s.pass(a, at.0) && !s.member(a) && s.serial < u32::MAX,
            "Недоступно"
        ),
        Move::Leave { .. } => ensure!(a != s.owner && s.member(a), "Недоступно"),
        Move::Revoke { to, .. } => ensure!(
            a == s.owner && *to != a && (s.member(*to) || s.pass(*to, at.0)),
            "Недоступно"
        ),
        Move::Close { .. } => ensure!(a == s.owner, "Недоступно"),
        Move::Discuss { text, .. } => ensure!(
            s.member(a)
                && !text.trim().is_empty()
                && text == text.trim()
                && text.chars().count() <= 240
                && !text.chars().any(char::is_control),
            "Недоступно"
        ),
        Move::Story => unreachable!(),
    }
    Ok(())
}
impl Hidden {
    pub fn step(&self, a: u32) -> u64 {
        self.last.get(&a).map_or(0, |x| x.0)
    }
    pub(crate) fn fold(&mut self, at: SimTime, r: &Record, owner: u32) {
        let a = r.actor;
        match &r.action {
            Move::Story => {
                self.opened.insert(a);
                for i in 0..4u8 {
                    let mut s = Space {
                        owner,
                        serial: 1,
                        ..Space::default()
                    };
                    s.members.insert(owner, 1);
                    if i >= 2 && owner != a {
                        s.passes.insert(a, at.0 + 1440);
                    }
                    self.rooms.insert(i, s);
                }
            }
            Move::Invite { room, to } => {
                self.rooms
                    .get_mut(room)
                    .unwrap()
                    .passes
                    .insert(*to, at.0 + 1440);
            }
            Move::Accept { room } => {
                let s = self.rooms.get_mut(room).unwrap();
                s.passes.remove(&a);
                s.serial += 1;
                s.members.insert(a, s.serial);
            }
            Move::Decline { room } => {
                self.rooms.get_mut(room).unwrap().passes.remove(&a);
            }
            Move::Revoke { room, to } => {
                let s = self.rooms.get_mut(room).unwrap();
                s.members.remove(to);
                s.passes.remove(to);
            }
            Move::Leave { room } => {
                self.rooms.get_mut(room).unwrap().members.remove(&a);
            }
            Move::Close { room } => {
                let s = self.rooms.get_mut(room).unwrap();
                s.closed = true;
                s.passes.clear();
                s.members.clear();
            }
            Move::Discuss { room, text } => {
                let s = self.rooms.get_mut(room).unwrap();
                let label = if mode(*room) == Mode::Alias {
                    s.members[&a]
                } else {
                    a
                };
                s.lines.push((label, text.clone()));
                if s.lines.len() > 80 {
                    s.lines.remove(0);
                }
            }
        }
        self.last.insert(a, (r.step, r.action.clone()));
    }
}
pub fn replay(w: &mut World, at: SimTime, r: &Record) -> Result<()> {
    check(w, at, r)?;
    let owner = if matches!(r.action, Move::Story) {
        host(w, r.actor).expect("validated two residents")
    } else {
        r.actor
    };
    w.hidden.fold(at, r, owner);
    Ok(())
}
pub fn submit(sim: &mut Sim, r: Record) -> Result<bool> {
    ensure!(
        sim.store.club_snapshot_current(),
        "Переоткройте изменённый мир"
    );
    ensure!(live(&sim.world, r.actor), "Герой недоступен");
    if sim.world.hidden.last.get(&r.actor) == Some(&(r.step, r.action.clone())) {
        return Ok(false);
    }
    let now = sim.world.now;
    check(&sim.world, now, &r)?;
    let event = Event::ClubMove { record: r };
    sim.store.append_club_current(now, &event)?;
    sim.world.apply(now, &event);
    Ok(true)
}
// Projection is assembled from scratch. No raw permission maps, discussion text or
// real identities are serialized first and hidden later in the browser.
pub fn view(w: &World, actor: Option<u32>, direct: Option<u8>, query: &str) -> Value {
    let a = actor.filter(|id| live(w, *id));
    let h = &w.hidden;
    let now = w.now.0;
    let mut search = vec![];
    let mut passes = vec![];
    let mut joined = vec![];
    let mut opened = Value::Null;
    for (&id, s) in &h.rooms {
        if s.closed {
            continue;
        }
        let (m, title, summary) = SPACES[id as usize];
        let member = a.is_some_and(|a| s.member(a));
        let item = json!({"room":id,"title":title});
        if m == Mode::Public && title.to_lowercase().contains(&query.to_lowercase()) {
            search.push(item.clone());
        }
        if member {
            joined.push(item.clone());
        }
        if let Some(a) = a.filter(|a| s.pass(*a, now)) {
            passes.push(json!({"room":id,"title":title,"until":s.passes[&a]}));
        }
        if direct == Some(id) && (member || matches!(m, Mode::Public | Mode::Link)) {
            let lines=s.lines.iter().map(|(id,text)|json!({"by":if m==Mode::Alias{format!("Голос {id}")}else{w.residents.get(id).map(|r|r.name.clone()).unwrap_or_default()},"text":text})).collect::<Vec<_>>();
            opened = json!({"room":id,"title":title,"summary":summary,"lines":lines,"member":member,"owner":a==Some(s.owner),"restricted":matches!(m,Mode::Private|Mode::Alias)});
        }
    }
    let story = a.is_some_and(|id| story_available(w, id));
    let reason = (!story && a.is_some() && h.rooms.is_empty())
        .then_some("Для письма нужен второй живой вымышленный житель.");
    json!({"hero":a,"step":a.map(|id|h.step(id)),"search":search,"invites":passes,"joined":joined,"open":opened,
        "story":story,"story_blocked":reason,"link":a.filter(|id|h.opened.contains(id)).and_then(|_|h.rooms.get(&1)).filter(|s|!s.closed).map(|_|1)})
}

#[cfg(test)]
mod tests;
