//! Fictional local communities. No external accounts or network operations.
pub mod io;
use crate::{time::SimTime, world::World};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Surface {
    Facebook,
    Vk,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Topic {
    Repair,
    Garden,
    Neighbours,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Venue {
    Library,
    Workshop,
    Park,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Section {
    Announcement,
    Discussion,
    Volunteer,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reply {
    Yes,
    No,
    Later,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Found {
        surface: Surface,
        name: String,
        topic: Topic,
    },
    Befriend {
        to: u32,
    },
    ConfirmFriend {
        from: u32,
    },
    Invite {
        club: u32,
        to: u32,
    },
    Member {
        club: u32,
        accept: bool,
    },
    Remove {
        club: u32,
        who: u32,
    },
    Transfer {
        club: u32,
        to: u32,
    },
    Close {
        club: u32,
    },
    Post {
        club: u32,
        section: Section,
        text: String,
    },
    Bulletin {
        club: u32,
        text: String,
    },
    Plan {
        club: u32,
        task: String,
        slots: [(i64, Venue); 2],
        minutes: u16,
        fee: i64,
        offline_board: bool,
    },
    Vote {
        meeting: u32,
        slot: u8,
    },
    Confirm {
        meeting: u32,
    },
    Hear {
        meeting: u32,
    },
    Respond {
        meeting: u32,
        reply: Reply,
    },
    Arrive {
        meeting: u32,
    },
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world: String,
    pub revision: i64,
    pub actor: u32,
    pub key: String,
    pub action: Op,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub request: Request,
    pub spent: i64,
    pub minutes: u16,
}
#[derive(Debug, Clone, Default)]
pub struct Ledger {
    clubs: Map<u32, Club>,
    meetings: Map<u32, Meeting>,
    friends: Set<(u32, u32)>,
    asks: Set<(u32, u32)>,
    pub(crate) seen: Map<(String, u32, String), (i64, Request)>,
    pub busy: Map<u32, i64>,
    native: Map<u32, Vec<(i64, i64)>>,
}
#[derive(Debug, Clone)]
struct Club {
    surface: Surface,
    name: String,
    topic: Topic,
    city: String,
    district: String,
    admin: u32,
    open: bool,
    members: Set<u32>,
    invites: Set<u32>,
    blocked: Set<u32>,
    posts: Vec<(i64, Section, String)>,
    bulletin: Option<String>,
}
#[derive(Debug, Clone)]
struct Meeting {
    club: u32,
    task: String,
    slots: [(i64, Venue); 2],
    minutes: u16,
    fee: i64,
    board: bool,
    chosen: Option<usize>,
    votes: Map<u32, u8>,
    heard: Set<u32>,
    replies: Map<u32, Reply>,
    visits: Set<u32>,
}
pub(crate) fn scope_valid(scope: &str) -> bool {
    scope.len() == 32 && scope.bytes().all(|b| b.is_ascii_hexdigit())
}
pub(crate) fn enabled(value: Option<&str>, scope: Option<&str>) -> Result<bool> {
    ensure!(matches!(value, None | Some("0") | Some("1")), "Повреждён режим районного модуля");
    ensure!(scope.is_none_or(scope_valid), "Повреждён идентификатор района");
    ensure!(value != Some("1") || scope.is_some(), "Нет идентификатора включённого модуля");
    Ok(value == Some("1"))
}
fn short(s: &str) -> bool {
    !s.trim().is_empty() && s.chars().count() <= 100 && !s.chars().any(char::is_control)
}
fn pair(a: u32, b: u32) -> (u32, u32) {
    (a.min(b), a.max(b))
}
fn resident(w: &World, id: u32) -> Result<&crate::world::Resident> {
    w.residents
        .get(&id)
        .filter(|r| r.alive && !r.real)
        .context("Нет доступного вымышленного жителя")
}
fn knows(c: &Club, m: &Meeting, id: u32) -> bool {
    c.open
        && !c.blocked.contains(&id)
        && (c.members.contains(&id) || (m.board && m.heard.contains(&id)))
}
fn present(r: &crate::world::Resident, t: i64) -> bool {
    !r.deployed && r.away_now(SimTime(t)).is_none() && !r.jail_until.is_some_and(|e| e.0 > t)
}
fn local(c: &Club, r: &crate::world::Resident) -> bool {
    c.city == r.city && c.district == r.district
}
impl Ledger {
    fn step(&mut self, w: &World, t: i64, seq: i64, r: &Request) -> Result<(i64, u16)> {
        ensure!(
            r.revision == seq - 1
                && seq > 0
                && scope_valid(&r.world)
                && r.key.len() <= 100
                && !r.key.is_empty()
                && r.key
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._:-".contains(&b)),
            "Неверная команда или ревизия"
        );
        let a = r.actor;
        let person = resident(w, a)?;
        let k = (r.world.clone(), a, r.key.clone());
        ensure!(!self.seen.contains_key(&k), "Повтор в журнале");
        let mut cost = (0, 0);
        let id = u32::try_from(seq)?;
        use Op::*;
        match &r.action {
            Found {
                surface,
                name,
                topic,
            } => {
                ensure!(short(name), "Укажите название до 100 символов");
                self.clubs.insert(
                    id,
                    Club {
                        surface: *surface,
                        name: name.clone(),
                        topic: *topic,
                        city: person.city.clone(),
                        district: person.district.clone(),
                        admin: a,
                        open: true,
                        members: Set::from([a]),
                        invites: Set::new(),
                        blocked: Set::new(),
                        posts: vec![],
                        bulletin: None,
                    },
                );
            }
            Befriend { to } => {
                let b = resident(w, *to)?;
                ensure!(
                    *to != a
                        && person.city == b.city
                        && !self.friends.contains(&pair(a, *to))
                        && self.asks.insert((a, *to)),
                    "Некорректное предложение дружбы"
                );
            }
            ConfirmFriend { from } => {
                resident(w, *from)?;
                ensure!(self.asks.remove(&(*from, a)), "Нет предложения");
                self.asks.remove(&(a, *from));
                self.friends.insert(pair(a, *from));
            }
            Invite { club, to } => {
                let c = self.clubs.get_mut(club).context("Клуб недоступен")?;
                let b = resident(w, *to)?;
                ensure!(
                    c.open
                        && c.admin == a
                        && !c.members.contains(to)
                        && !c.blocked.contains(to)
                        && ((c.surface == Surface::Facebook
                            && self.friends.contains(&pair(a, *to)))
                            || (c.surface == Surface::Vk && local(c, b)))
                        && c.invites.insert(*to),
                    "Нельзя пригласить"
                );
            }
            Member { club, accept } => {
                let c = self.clubs.get_mut(club).context("Клуб недоступен")?;
                ensure!(
                    c.open && c.invites.remove(&a) && !c.blocked.contains(&a),
                    "Нет приглашения"
                );
                if *accept {
                    c.members.insert(a);
                }
            }
            Remove { club, who } => {
                let c = self.clubs.get_mut(club).context("Клуб недоступен")?;
                ensure!(
                    c.open
                        && c.admin != *who
                        && (a == c.admin || a == *who)
                        && (c.members.contains(who) || c.invites.contains(who)),
                    "Нет прав"
                );
                c.members.remove(who);
                c.invites.remove(who);
                c.blocked.insert(*who);
            }
            Transfer { club, to } => {
                resident(w, *to)?;
                let c = self.clubs.get_mut(club).context("Клуб недоступен")?;
                ensure!(
                    c.open && c.admin == a && *to != a && c.members.contains(to),
                    "Нет прав"
                );
                c.admin = *to;
            }
            Close { club } => {
                let c = self.clubs.get_mut(club).context("Клуб недоступен")?;
                ensure!(c.open && c.admin == a, "Нет прав");
                c.open = false;
                c.invites.clear();
            }
            Post {
                club,
                section,
                text,
            } => {
                let c = self.clubs.get_mut(club).context("Клуб недоступен")?;
                ensure!(
                    c.open
                        && c.members.contains(&a)
                        && short(text)
                        && (*section != Section::Announcement || a == c.admin),
                    "Нет прав или некорректный текст"
                );
                c.posts.push((seq, *section, text.clone()));
            }
            Bulletin { club, text } => {
                let c = self.clubs.get_mut(club).context("Клуб недоступен")?;
                ensure!(c.open && c.admin == a && short(text), "Районную страницу может менять только администратор");
                c.bulletin = Some(text.clone());
            }
            Plan {
                club,
                task,
                slots,
                minutes,
                fee,
                offline_board,
            } => {
                let c = self.clubs.get(club).context("Клуб недоступен")?;
                ensure!(
                    c.open
                        && c.members.contains(&a)
                        && short(task)
                        && (15..=180).contains(minutes)
                        && (0..=100000).contains(fee)
                        && slots[0].0 != slots[1].0
                        && slots.iter().all(|s| s.0 > t && s.0 <= t + 90 * 1440),
                    "Нельзя предложить встречу"
                );
                self.meetings.insert(
                    id,
                    Meeting {
                        club: *club,
                        task: task.clone(),
                        slots: *slots,
                        minutes: *minutes,
                        fee: *fee,
                        board: *offline_board,
                        chosen: None,
                        votes: Map::new(),
                        heard: Set::new(),
                        replies: Map::new(),
                        visits: Set::new(),
                    },
                );
            }
            Vote { meeting, slot } => {
                let m = self
                    .meetings
                    .get_mut(meeting)
                    .context("Встреча недоступна")?;
                let c = &self.clubs[&m.club];
                ensure!(
                    c.open
                        && c.members.contains(&a)
                        && m.chosen.is_none()
                        && *slot < 2
                        && t < m.slots[0].0.min(m.slots[1].0),
                    "Голосование недоступно"
                );
                m.votes.insert(a, *slot);
            }
            Confirm { meeting } => {
                let m = self
                    .meetings
                    .get_mut(meeting)
                    .context("Встреча недоступна")?;
                let c = &self.clubs[&m.club];
                ensure!(
                    c.open
                        && c.admin == a
                        && m.chosen.is_none()
                        && t < m.slots[0].0.min(m.slots[1].0),
                    "Нельзя назначить"
                );
                let mut v = [0, 0];
                for (who, b) in &m.votes {
                    if c.members.contains(who) {
                        v[*b as usize] += 1
                    }
                }
                ensure!(v[0] + v[1] > 0, "Нужен хотя бы один голос");
                m.chosen = Some(usize::from(v[1] > v[0]));
            }
            Hear { meeting } => {
                let m = self
                    .meetings
                    .get_mut(meeting)
                    .context("Встреча недоступна")?;
                let c = &self.clubs[&m.club];
                ensure!(
                    m.chosen.is_some()
                        && c.open
                        && m.board
                        && local(c, person)
                        && present(person, t)
                        && !c.blocked.contains(&a)
                        && t <= m.slots[m.chosen.unwrap()].0
                        && m.heard.insert(a),
                    "Нет действующего районного объявления"
                );
            }
            Respond { meeting, reply } => {
                let m = self
                    .meetings
                    .get_mut(meeting)
                    .context("Встреча недоступна")?;
                let c = &self.clubs[&m.club];
                let s = m.chosen.context("Нет утверждённого времени")?;
                ensure!(knows(c, m, a) && t < m.slots[s].0, "Отклик недоступен");
                m.replies.insert(a, *reply);
            }
            Arrive { meeting } => {
                let m = self
                    .meetings
                    .get_mut(meeting)
                    .context("Встреча недоступна")?;
                let c = &self.clubs[&m.club];
                let s = m.chosen.context("Встреча не назначена")?;
                let begin = m.slots[s].0;
                let end = t + i64::from(m.minutes);
                ensure!(
                    knows(c, m, a)
                        && local(c, person)
                        && present(person, t)
                        && t == begin
                        && !m.visits.contains(&a)
                        && m.replies.get(&a) == Some(&Reply::Yes),
                    "Нет действующего отклика, места или времени"
                );
                ensure!(
                    person.cash_minor >= m.fee && self.busy.get(&a).copied().unwrap_or(-1) <= t,
                    "Нет денег или свободного времени"
                );
                ensure!(
                    !self
                        .native
                        .get(&a)
                        .is_some_and(|xs| xs.iter().any(|&(s, e)| s < end && t < e)),
                    "Уже занято действием в мире"
                );
                if let Some(b) = w.paths.get(&a).and_then(|p| p.booking.as_ref()) {
                    ensure!(
                        end <= b.when.0 || t >= b.when.0 + 60,
                        "Уже назначена встреча"
                    );
                }
                ensure!(
                    !person.profession.is_some()
                        || !(0..i64::from(m.minutes)).any(|i| {
                            let at = SimTime(t + i);
                            at.weekday() < 5 && (9 * 60..17 * 60).contains(&((t + i) % 1440))
                        }),
                    "Рабочая смена"
                );
                self.busy.insert(a, end);
                m.visits.insert(a);
                cost = (m.fee, m.minutes);
            }
        }
        self.seen.insert(k, (seq, r.clone()));
        Ok(cost)
    }
    pub fn proposed(w: &World, t: i64, seq: i64, r: &Request) -> Result<Receipt> {
        let (spent, minutes) = w.local121.clone().step(w, t, seq, r)?;
        Ok(Receipt {
            request: r.clone(),
            spent,
            minutes,
        })
    }
    pub fn check(w: &World, t: i64, seq: i64, r: &Receipt) -> Result<()> {
        ensure!(
            Self::proposed(w, t, seq, &r.request)? == *r,
            "Данные районной квитанции не совпадают"
        );
        Ok(())
    }
    pub fn apply(w: &mut World, t: i64, r: &Receipt) {
        let mut state = std::mem::take(&mut w.local121);
        if let Ok((fee, _)) = state.step(w, t, r.request.revision + 1, &r.request) {
            if let Some(p) = w.residents.get_mut(&r.request.actor) {
                p.cash_minor -= fee
            }
        }
        w.local121 = state
    }
    pub fn projection(&self, w: &World, a: u32, t: i64) -> Result<Value> {
        let person = resident(w, a)?;
        let mut clubs = vec![];
        let mut directory = vec![];
        let mut board = vec![];
        let mut meetings = vec![];
        for (id, c) in &self.clubs {
            if !c.open || c.blocked.contains(&a) {
                continue;
            }
            if local(c, person) && let Some(text) = &c.bulletin {
                directory.push(json!({"club":id,"district":c.district,"surface":c.surface,"name":c.name,"text":text}));
            }
            let member = c.members.contains(&a);
            if member || c.invites.contains(&a) {
                clubs.push(json!({"id":id,"name":c.name,"surface":c.surface,"topic":c.topic,"district":c.district,"admin":c.admin,"member":member,"posts":if member{json!(c.posts)}else{json!([])}}));
            }
        }
        for (id, m) in &self.meetings {
            let c = &self.clubs[&m.club];
            if !c.open || c.blocked.contains(&a) {
                continue;
            }
            if m.board
                && local(c, person)
                && present(person, t)
                && m.chosen.is_some_and(|s| t <= m.slots[s].0)
            {
                board.push(
                    json!({"id":id,"task":m.task,"slot":m.slots[m.chosen.unwrap()],"fee":m.fee}),
                );
            }
            if knows(c, m, a) {
                let member=c.members.contains(&a); let slots=if member{m.slots.to_vec()}else{m.chosen.map(|i|m.slots[i]).into_iter().collect()}; let picked=if member{m.chosen}else{m.chosen.map(|_|0)};
                meetings.push(json!({"id":id,"club":m.club,"task":m.task,"slots":slots,"chosen":picked,"fee":m.fee,"minutes":m.minutes,"reply":m.replies.get(&a),"attended":m.visits.contains(&a),"attendance":m.visits.len()}));
            }
        }
        Ok(
            json!({"clubs":clubs,"directory":directory,"board":board,"meetings":meetings,"cash_minor":person.cash_minor,"district":person.district,"city":person.city,"busy_until":self.busy.get(&a),"friend_requests":self.asks.iter().filter_map(|(from,to)|(*to==a).then_some(from)).collect::<Vec<_>>() }),
        )
    }
    pub fn due(&self, after: i64, until: i64) -> Vec<(i64, u32, u32)> {
        let mut out = vec![];
        for (&id, m) in &self.meetings {
            if let Some(s) = m.chosen {
                let at = m.slots[s].0;
                if after < at && at <= until {
                    for (&a, &r) in &m.replies {
                        if r == Reply::Yes && !m.visits.contains(&a) {
                            out.push((at, id, a))
                        }
                    }
                }
            }
        }
        out.sort();
        out
    }
    pub fn answer(&self, w: &World, a: u32, t: i64) -> Option<Op> {
        let p = resident(w, a).ok()?;
        for (&id, m) in &self.meetings {
            let c = &self.clubs[&m.club];
            if let Some(s) = m.chosen
                && knows(c, m, a)
                && t < m.slots[s].0
                && matches!(m.replies.get(&a), None | Some(Reply::Later))
            {
                let later = m.replies.get(&a) == Some(&Reply::Later);
                let interest = p.traits.agreeableness + p.traits.extraversion;
                return Some(Op::Respond {
                    meeting: id,
                    reply: if !local(c, p) || p.cash_minor < m.fee || interest < 0.8 {
                        Reply::No
                    } else if interest < 0.98 && !later {
                        Reply::Later
                    } else if later && p.traits.conscientiousness < 0.45 {
                        Reply::No
                    } else {
                        Reply::Yes
                    },
                });
            }
        }
        None
    }
}

impl Ledger {
    pub fn native_action(&mut self, actor: u32, t: i64, actions: &[crate::model::ResolvedAction]) {
        // A native action can start before the first club exists and still occupy
        // its first meeting slot. Keep the recent native intervals during replay.
        let n = actions
            .iter()
            .fold(0_i64, |n, a| n.saturating_add(a.minutes.max(0)));
        if n == 0 {
            return;
        }
        let v = self.native.entry(actor).or_default();
        v.retain(|&(_, e)| e > t - 1440);
        v.push((t, t.saturating_add(n)));
    }
    pub fn times(&self, from: i64, until: i64) -> Set<i64> {
        self.meetings
            .values()
            .filter(|m| self.clubs[&m.club].open)
            .filter_map(|m| m.chosen.map(|s| m.slots[s].0))
            .filter(|&t| from < t && t <= until)
            .collect()
    }
}
