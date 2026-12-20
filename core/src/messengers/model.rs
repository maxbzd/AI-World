//! Local, fictional messenger mechanics. All object IDs are native R6 event sequences.
//! No network, clock, replica account directory, public transcript, or second journal.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

pub type Person = u32;
type Id = i64;
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Whatsapp,
    Signal,
    Viber,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Room {
    Direct(Person),
    Group(Id),
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Body {
    Text(String),
    Voice { pcm_u8: Vec<u8> },
    Forward(Id),
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Enrol,
    RequestContact {
        to: Person,
    },
    Reply {
        invitation: Id,
        accept: bool,
    },
    Cancel {
        invitation: Id,
    },
    Refuse {
        person: Person,
    },
    Unblock {
        person: Person,
    },
    Receipts {
        enabled: bool,
    },
    CreateGroup {
        name: String,
    },
    Invite {
        group: Id,
        to: Person,
    },
    Leave {
        group: Id,
    },
    Remove {
        group: Id,
        member: Person,
    },
    Send {
        room: Room,
        body: Body,
        ttl: Option<i64>,
    },
    Read {
        message: Id,
    },
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: Id,
    pub actor: Person,
    pub service: Service,
    pub op: Op,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub version: u8,
    pub request: Request,
    pub delivered: Vec<Person>,
}
#[derive(Debug, Clone)]
struct Invitation {
    from: Person,
    to: Person,
    group: Option<Id>,
    pending: bool,
}
#[derive(Debug)]
struct Group {
    owner: Person,
    name: String,
    members: Map<Person, Id>,
}
#[derive(Debug)]
struct Message {
    from: Person,
    room: Room,
    body: Body,
    expires: Option<i64>,
    delivered: Set<Person>,
    read: Map<Person, Id>,
}
#[derive(Debug, Default)]
pub struct Channel {
    profiles: Map<Person, (bool, Id)>,
    blocks: Set<(Person, Person)>,
    contacts: Map<(Person, Person), Id>,
    invites: Map<Id, Invitation>,
    pending_by_recipient: Map<Person, Set<Id>>,
    groups: Map<Id, Group>,
    messages: Map<Id, Message>,
}
fn pair(a: Person, b: Person) -> (Person, Person) {
    if a < b { (a, b) } else { (b, a) }
}
fn clean(s: &str, max: usize) -> bool {
    !s.trim().is_empty() && s.len() <= max && !s.chars().any(|c| c.is_control() && c != '\n')
}
impl Channel {
    fn peers(&self, a: Person, b: Person) -> bool {
        a != b
            && self.profiles.contains_key(&a)
            && self.profiles.contains_key(&b)
            && !self.blocks.contains(&(a, b))
            && !self.blocks.contains(&(b, a))
    }
    fn linked(&self, a: Person, b: Person) -> bool {
        self.peers(a, b) && self.contacts.contains_key(&pair(a, b))
    }
    fn audience(
        &self,
        a: Person,
        r: Room,
        svc: Service,
        alive: &Set<Person>,
    ) -> Result<Vec<Person>> {
        match r {
            Room::Direct(b) => {
                ensure!(
                    self.linked(a, b) && alive.contains(&b),
                    "contact unavailable"
                );
                Ok(vec![b])
            }
            Room::Group(g) => {
                let g = self
                    .groups
                    .get(&g)
                    .filter(|g| g.members.contains_key(&a))
                    .ok_or_else(|| anyhow::anyhow!("group unavailable"))?;
                ensure!(
                    svc != Service::Viber || g.owner == a,
                    "only the Viber community owner posts announcements"
                );
                let members = g
                    .members
                    .keys()
                    .copied()
                    .filter(|b| self.peers(a, *b) && alive.contains(b))
                    .collect::<Vec<_>>();
                ensure!(!members.is_empty(), "no reachable recipient");
                Ok(members)
            }
        }
    }
    /// Current access and membership at send time both matter; entering again cannot resurrect history.
    fn own_scope(&self, v: Person, id: Id, m: &Message, now: i64) -> bool {
        if m.expires.is_some_and(|end| end <= now) || (v != m.from && !m.delivered.contains(&v)) {
            return false;
        }
        match m.room {
            Room::Direct(b) => self.linked(m.from, b) && self.contacts[&pair(m.from, b)] <= id,
            Room::Group(g) => {
                self.groups
                    .get(&g)
                    .is_some_and(|g| g.members.get(&v).is_some_and(|joined| *joined <= id))
                    && (v == m.from || self.peers(v, m.from))
            }
        }
    }
    fn visible(&self, v: Person, id: Id, now: i64) -> bool {
        let Some(m) = self.messages.get(&id) else {
            return false;
        };
        if !self.own_scope(v, id, m, now) {
            return false;
        }
        if let Body::Forward(src) = m.body {
            self.messages.get(&src).is_some_and(|original| {
                !matches!(original.body, Body::Forward(_))
                    && self.own_scope(v, src, original, now)
                    && self.own_scope(m.from, src, original, now)
            })
        } else {
            true
        }
    }
    fn pending_valid(&self, i: &Invitation) -> bool {
        i.pending
            && self.peers(i.from, i.to)
            && match i.group {
                Some(id) => self
                    .groups
                    .get(&id)
                    .is_some_and(|g| g.owner == i.from && !g.members.contains_key(&i.to)),
                None => !self.linked(i.from, i.to),
            }
    }
    fn new_invitation(
        &mut self,
        id: Id,
        from: Person,
        to: Person,
        group: Option<Id>,
    ) -> Result<()> {
        ensure!(self.peers(from, to), "counterparty unavailable");
        ensure!(
            !self.invites.values().any(|i| i.pending
                && i.group == group
                && (i.from == from && i.to == to
                    || group.is_none() && i.from == to && i.to == from)),
            "already pending"
        );
        self.pending_by_recipient.entry(to).or_default().insert(id);
        self.invites.insert(
            id,
            Invitation {
                from,
                to,
                group,
                pending: true,
            },
        );
        Ok(())
    }
    /// Called only on a candidate projection (discarded on validation error).
    pub fn apply(
        &mut self,
        id: Id,
        now: i64,
        r: &Request,
        alive: &Set<Person>,
    ) -> Result<Vec<Person>> {
        let a = r.actor;
        let s = r.service;
        ensure!(a > 0 && alive.contains(&a), "resident unavailable");
        if let Op::Enrol = r.op {
            ensure!(!self.profiles.contains_key(&a), "already enrolled");
            self.profiles.insert(a, (s != Service::Signal, id));
            return Ok(vec![]);
        }
        ensure!(
            self.profiles.contains_key(&a),
            "enrol on this service first"
        );
        match &r.op {
            Op::Enrol => unreachable!(),
            Op::RequestContact { to } => {
                ensure!(
                    alive.contains(to) && !self.linked(a, *to),
                    "contact unavailable"
                );
                self.new_invitation(id, a, *to, None)?
            }
            Op::CreateGroup { name } => {
                ensure!(clean(name, 120), "invalid group name");
                self.groups.insert(
                    id,
                    Group {
                        owner: a,
                        name: name.clone(),
                        members: Map::from([(a, id)]),
                    },
                );
            }
            Op::Invite { group, to } => {
                let g = self
                    .groups
                    .get(group)
                    .filter(|g| g.owner == a && !g.members.contains_key(to))
                    .ok_or_else(|| anyhow::anyhow!("group unavailable"))?;
                ensure!(
                    g.members.len() < 128 && alive.contains(to),
                    "group or recipient unavailable"
                );
                ensure!(
                    s == Service::Viber || self.linked(a, *to),
                    "contact permission required"
                );
                self.new_invitation(id, a, *to, Some(*group))?
            }
            Op::Reply { invitation, accept } => {
                let i = self
                    .invites
                    .get(invitation)
                    .filter(|i| i.to == a && alive.contains(&i.from) && self.pending_valid(i))
                    .ok_or_else(|| anyhow::anyhow!("invitation unavailable"))?
                    .clone();
                if *accept {
                    if let Some(g) = i.group {
                        let g = self.groups.get_mut(&g).unwrap();
                        ensure!(g.members.len() < 128, "group full");
                        g.members.insert(a, id);
                    } else {
                        self.contacts.insert(pair(a, i.from), id);
                    }
                }
                self.invites.get_mut(invitation).unwrap().pending = false;
                if let Some(waiting) = self.pending_by_recipient.get_mut(&a) {
                    waiting.remove(invitation);
                }
            }
            Op::Cancel { invitation } => {
                let i = self
                    .invites
                    .get_mut(invitation)
                    .filter(|i| i.from == a && i.pending)
                    .ok_or_else(|| anyhow::anyhow!("invitation unavailable"))?;
                i.pending = false;
                if let Some(waiting) = self.pending_by_recipient.get_mut(&i.to) {
                    waiting.remove(invitation);
                }
            }
            Op::Refuse { person } => {
                ensure!(
                    *person != a
                        && self.profiles.contains_key(person)
                        && !self.blocks.contains(&(a, *person)),
                    "counterparty unavailable"
                );
                self.blocks.insert((a, *person));
                self.contacts.remove(&pair(a, *person));
                for (key, i) in &mut self.invites {
                    if pair(i.from, i.to) == pair(a, *person) {
                        i.pending = false;
                        if let Some(waiting) = self.pending_by_recipient.get_mut(&i.to) {
                            waiting.remove(key);
                        }
                    }
                }
            }
            Op::Unblock { person } => {
                ensure!(self.blocks.remove(&(a, *person)), "not refused");
            }
            Op::Receipts { enabled } => {
                let p = self.profiles.get_mut(&a).unwrap();
                ensure!(p.0 != *enabled, "unchanged");
                *p = (*enabled, id);
            }
            Op::Leave { group } => {
                let g = self
                    .groups
                    .get_mut(group)
                    .filter(|g| g.owner != a && g.members.contains_key(&a))
                    .ok_or_else(|| anyhow::anyhow!("group unavailable"))?;
                g.members.remove(&a);
            }
            Op::Remove { group, member } => {
                let g = self
                    .groups
                    .get_mut(group)
                    .filter(|g| g.owner == a && a != *member && g.members.contains_key(member))
                    .ok_or_else(|| anyhow::anyhow!("group unavailable"))?;
                g.members.remove(member);
            }
            Op::Send { room, body, ttl } => {
                let mut aud = self.audience(a, *room, s, alive)?;
                match body {
                    Body::Text(t) => ensure!(clean(t, 2000), "invalid message"),
                    Body::Voice { pcm_u8 } => ensure!(
                        (80..=16000).contains(&pcm_u8.len()),
                        "voice must contain 10ms–2s of mono 8kHz PCM8"
                    ),
                    Body::Forward(src) => {
                        ensure!(
                            self.visible(a, *src, now)
                                && self
                                    .messages
                                    .get(src)
                                    .is_some_and(|m| !matches!(m.body, Body::Forward(_))),
                            "source unavailable"
                        );
                        aud.retain(|v| self.visible(*v, *src, now));
                        ensure!(!aud.is_empty(), "no eligible recipient");
                    }
                }
                let dur = ttl.or((s == Service::Signal).then_some(1440));
                ensure!(
                    dur.is_none_or(|d| (1..=43200).contains(&d)),
                    "invalid visibility duration"
                );
                let expires = dur
                    .map(|d| {
                        now.checked_add(d)
                            .ok_or_else(|| anyhow::anyhow!("clock overflow"))
                    })
                    .transpose()?;
                self.messages.insert(
                    id,
                    Message {
                        from: a,
                        room: *room,
                        body: body.clone(),
                        expires,
                        delivered: aud.iter().copied().collect(),
                        read: Map::new(),
                    },
                );
                return Ok(aud);
            }
            Op::Read { message } => {
                ensure!(self.visible(a, *message, now), "message unavailable");
                let m = self.messages.get_mut(message).unwrap();
                ensure!(
                    a != m.from && !m.read.contains_key(&a),
                    "no unread delivery"
                );
                // Read is an explicit resident action. Private reads never become visible retrospectively.
                let report = self.profiles[&a].0 && self.profiles[&m.from].0;
                m.read.insert(a, if report { id } else { 0 });
            }
        }
        Ok(vec![])
    }
    // None is an ordinary result; revocation/decline wins over a scheduled response.
    pub(super) fn pending_for(
        &self,
        who: Person,
        alive: impl Fn(Person) -> bool,
    ) -> Option<(Id, Person)> {
        self.pending_by_recipient.get(&who)?.iter().find_map(|id| {
            let i = self.invites.get(id)?;
            let room_has_capacity = i
                .group
                .is_none_or(|g| self.groups.get(&g).is_some_and(|g| g.members.len() < 128));
            (room_has_capacity && self.pending_valid(i) && alive(i.from)).then_some((*id, i.from))
        })
    }
    /// Read-only projection; resolving a forward never copies the original entitlement.
    pub fn view(&self, v: Person, now: i64) -> Value {
        let Some(&(receipts, _)) = self.profiles.get(&v) else {
            return json!({"enrolled":false});
        };
        let invitations = self
            .invites
            .iter()
            .filter(|(_, i)| i.to == v && self.pending_valid(i))
            .map(|(id, i)| json!({"id":id,"from":i.from,"group":i.group}))
            .collect::<Vec<_>>();
        let sent = self
            .invites
            .iter()
            .filter(|(_, i)| i.from == v && self.pending_valid(i))
            .map(|(id, i)| json!({"id":id,"to":i.to,"group":i.group}))
            .collect::<Vec<_>>();
        let groups = self
            .groups
            .iter()
            .filter(|(_, g)| g.members.contains_key(&v))
            .map(|(id, g)| json!({"id":id,"name":g.name,"owner":g.owner}))
            .collect::<Vec<_>>();
        let contacts = self
            .contacts
            .keys()
            .filter_map(|(a, b)| {
                if *a == v {
                    Some(*b)
                } else if *b == v {
                    Some(*a)
                } else {
                    None
                }
            })
            .collect::<Vec<_>>();
        let mut messages = Vec::new();
        for (id, m) in &self.messages {
            if !self.visible(v, *id, now) {
                continue;
            }
            let (body, expires, forwarded) = match m.body {
                Body::Forward(source) => {
                    let original = &self.messages[&source];
                    let effective = match (m.expires, original.expires) {
                        (Some(a), Some(b)) => Some(a.min(b)),
                        (a, b) => a.or(b),
                    };
                    (&original.body, effective, true)
                }
                _ => (&m.body, m.expires, false),
            };
            let mut line = json!({"id":id,"from":m.from,"room":m.room,"body":body,"expires":expires,"forwarded":forwarded});
            if v == m.from {
                if let Room::Direct(other) = m.room {
                    let (sender_on, sender_epoch) = self.profiles[&v];
                    let (recipient_on, recipient_epoch) = self.profiles[&other];
                    let read = sender_on
                        && recipient_on
                        && m.read
                            .get(&other)
                            .is_some_and(|at| *at > sender_epoch.max(recipient_epoch));
                    line["status"] = json!(if read { "read" } else { "delivered" });
                }
            } else {
                line["opened"] = json!(m.read.contains_key(&v));
            }
            messages.push(line);
        }
        json!({"enrolled":true,"receipts":receipts,"contacts":contacts,"invitations":invitations,"sent_invitations":sent,"groups":groups,"messages":messages})
    }
}
