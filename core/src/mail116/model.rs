//! Actor-scoped mailboxes. All addresses are keys in this synthetic world, not Internet addresses.
use crate::world::World;
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

type Id = u32;
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Address {
    Person { id: Id },
    Desk { company: Id, dept: Desk },
}
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(rename_all = "snake_case")]
pub enum Desk {
    Office,
    People,
    Orders,
}
impl Address {
    fn person(id: Id) -> Self {
        Self::Person { id }
    }
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Letter {
    pub from: Address,
    pub to: Address,
    pub subject: String,
    pub text: String,
    #[serde(default)]
    pub attachments: Vec<i64>,
    #[serde(default)]
    pub invitation: bool,
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Draft {
        slot: String,
        letter: Letter,
    },
    Discard {
        slot: String,
    },
    SendDraft {
        slot: String,
    },
    SendEditedDraft {
        slot: String,
        letter: Letter,
    },
    Send {
        letter: Letter,
    },
    Reply {
        source: i64,
        from: Address,
        text: String,
    },
    Forward {
        source: i64,
        from: Address,
        to: Address,
        text: String,
    },
    Read {
        message: i64,
    },
    Later {
        message: i64,
        until: i64,
    },
    Respond {
        message: i64,
        accept: bool,
    },
    Document {
        name: String,
        text: String,
    },
    Share {
        document: i64,
        with: Address,
        allow: bool,
    },
    Delegate {
        company: Id,
        dept: Desk,
        person: Id,
        allow: bool,
    },
    Auto {
        on: bool,
    },
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub actor: Id,
    pub revision: i64,
    pub key: String,
    pub op: Operation,
}
#[derive(Debug, Clone)]
struct Message {
    letter: Letter,
    thread: i64,
    reply: Option<i64>,
    forward: Option<i64>,
    at: i64,
}
#[derive(Debug, Clone)]
struct Document {
    owner: Id,
    name: String,
    text: String,
    grants: Set<Address>,
}
#[derive(Default)]
pub struct Mail {
    messages: Map<i64, Message>,
    docs: Map<i64, Document>,
    drafts: Map<(Id, String), Letter>,
    roles: Set<(Id, Desk, Id)>,
    read: Set<(Id, i64)>,
    later: Map<(Id, i64), i64>,
    answers: Map<(Address, i64), bool>,
    pub auto: Set<Id>,
    pub seen: Map<(String, Id, String), (Request, i64)>,
}
fn valid_text(s: &str, max: usize) -> bool {
    !s.trim().is_empty()
        && s.chars().count() <= max
        && !s
            .chars()
            .any(|c| c.is_control() && !matches!(c, '\n' | '\t'))
}
fn key(s: &str) -> bool {
    (1..=80).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_:.".contains(&b))
}
fn alive(w: &World, a: Id) -> bool {
    w.residents.get(&a).is_some_and(|r| r.alive)
}
fn employee(w: &World, org: Id, a: Id) -> bool {
    alive(w, a)
        && w.businesses.get(&org).is_some_and(|b| {
            b.open
                && (b.owner == a
                    || (b.employees.contains_key(&a) && w.residents[&a].employer == Some(org)))
        })
}
fn deliverable(w: &World, x: &Address) -> bool {
    match x {
        Address::Person { id } => alive(w, *id),
        Address::Desk { company, .. } => w.businesses.get(company).is_some_and(|b| b.open),
    }
}
impl Mail {
    pub fn retire_roles(&mut self, w: &World) {
        self.roles.retain(|(org, _, id)| employee(w, *org, *id));
    }
    fn owns(&self, w: &World, a: Id, box_: &Address) -> bool {
        alive(w, a)
            && match box_ {
                Address::Person { id } => *id == a,
                Address::Desk { company, dept } => {
                    employee(w, *company, a)
                        && (w.businesses[company].owner == a
                            || self.roles.contains(&(*company, *dept, a)))
                }
            }
    }
    fn visible(&self, w: &World, a: Id, m: &Message) -> bool {
        self.owns(w, a, &m.letter.from) || self.owns(w, a, &m.letter.to)
    }
    fn doc_allowed(&self, w: &World, a: Id, d: &Document) -> bool {
        d.owner == a || d.grants.iter().any(|g| self.owns(w, a, g))
    }
    fn letter_ok(&self, w: &World, a: Id, l: &Letter) -> Result<()> {
        ensure!(
            self.owns(w, a, &l.from) && deliverable(w, &l.to),
            "Адрес недоступен"
        );
        ensure!(
            valid_text(&l.subject, 120) && valid_text(&l.text, 2400),
            "Проверьте тему и текст"
        );
        ensure!(
            l.attachments.len() <= 6
                && l.attachments.iter().collect::<Set<_>>().len() == l.attachments.len(),
            "Повтор или слишком много вложений"
        );
        for n in &l.attachments {
            ensure!(
                self.docs.get(n).is_some_and(|d| self.doc_allowed(w, a, d)),
                "Вложение недоступно"
            )
        }
        Ok(())
    }
    fn load(&self, w: &World, a: Id, s: i64) -> Result<&Message> {
        self.messages
            .get(&s)
            .filter(|m| self.visible(w, a, m))
            .context("Письмо недоступно")
    }
    fn delivered(&self, w: &World, a: Id, s: i64) -> Result<&Message> {
        self.messages
            .get(&s)
            .filter(|m| self.owns(w, a, &m.letter.to))
            .context("Письмо недоступно")
    }
    fn put(&mut self, s: i64, t: i64, l: Letter, base: Option<(i64, i64)>, forward: Option<i64>) {
        self.messages.insert(
            s,
            Message {
                thread: base.map_or(s, |v| v.0),
                reply: base.map(|v| v.1),
                forward,
                letter: l,
                at: t,
            },
        );
    }
    pub fn apply(&mut self, w: &World, seq: i64, at: i64, r: &Request) -> Result<()> {
        let a = r.actor;
        ensure!(
            alive(w, a) && key(&r.key) && r.revision == seq - 1,
            "Недействительная команда или ревизия"
        );
        ensure!(
            !self
                .seen
                .contains_key(&(r.world_id.clone(), a, r.key.clone())),
            "Повторная квитанция"
        );
        match &r.op {
            Operation::Send { letter } => {
                self.letter_ok(w, a, letter)?;
                self.put(seq, at, letter.clone(), None, None);
            }
            Operation::Draft { slot, letter } => {
                ensure!(key(slot), "Некорректный черновик");
                self.letter_ok(w, a, letter)?;
                self.drafts.insert((a, slot.clone()), letter.clone());
            }
            Operation::Discard { slot } => {
                ensure!(
                    self.drafts.remove(&(a, slot.clone())).is_some(),
                    "Черновик недоступен"
                );
            }
            Operation::SendDraft { slot } => {
                let l = self
                    .drafts
                    .get(&(a, slot.clone()))
                    .context("Черновик недоступен")?
                    .clone();
                self.letter_ok(w, a, &l)?;
                self.drafts.remove(&(a, slot.clone()));
                self.put(seq, at, l, None, None);
            }
            Operation::SendEditedDraft { slot, letter } => {
                let old = self
                    .drafts
                    .get(&(a, slot.clone()))
                    .context("Черновик недоступен")?;
                ensure!(self.owns(w, a, &old.from), "Черновик недоступен");
                self.letter_ok(w, a, letter)?;
                self.drafts.remove(&(a, slot.clone()));
                self.put(seq, at, letter.clone(), None, None);
            }
            Operation::Reply { source, from, text } => {
                let m = self.delivered(w, a, *source)?;
                let same_org = matches!((&m.letter.to,from),(Address::Desk{company:x,..},Address::Desk{company:y,..}) if x==y);
                ensure!(
                    &m.letter.to == from || same_org,
                    "Ответьте от имени адресата"
                );
                let th = m.thread;
                let l = Letter {
                    from: from.clone(),
                    to: m.letter.from.clone(),
                    subject: m.letter.subject.clone(),
                    text: text.clone(),
                    attachments: vec![],
                    invitation: false,
                };
                self.letter_ok(w, a, &l)?;
                self.put(seq, at, l, Some((th, *source)), None);
            }
            Operation::Forward {
                source,
                from,
                to,
                text,
            } => {
                self.load(w, a, *source)?;
                let l = Letter {
                    from: from.clone(),
                    to: to.clone(),
                    subject: "Пересылка".into(),
                    text: text.clone(),
                    attachments: vec![],
                    invitation: false,
                };
                self.letter_ok(w, a, &l)?;
                self.put(seq, at, l, None, Some(*source));
            }
            Operation::Read { message } => {
                self.delivered(w, a, *message)?;
                self.read.insert((a, *message));
                self.later.remove(&(a, *message));
            }
            Operation::Later { message, until } => {
                self.delivered(w, a, *message)?;
                ensure!(
                    *until > at && *until <= at.saturating_add(366 * 1440),
                    "Неверный срок"
                );
                self.later.insert((a, *message), *until);
            }
            Operation::Respond { message, accept } => {
                let m = self.delivered(w, a, *message)?;
                ensure!(m.letter.invitation, "Это не приглашение");
                let k = (m.letter.to.clone(), *message);
                ensure!(!self.answers.contains_key(&k), "Ответ уже зафиксирован");
                self.answers.insert(k, *accept);
                self.read.insert((a, *message));
                self.later.remove(&(a, *message));
            }
            Operation::Document { name, text } => {
                ensure!(
                    valid_text(name, 100) && valid_text(text, 4000),
                    "Неверное вложение"
                );
                self.docs.insert(
                    seq,
                    Document {
                        owner: a,
                        name: name.clone(),
                        text: text.clone(),
                        grants: Set::new(),
                    },
                );
            }
            Operation::Share {
                document,
                with,
                allow,
            } => {
                ensure!(!*allow || deliverable(w, with), "Адрес недоступен");
                let d = self
                    .docs
                    .get_mut(document)
                    .filter(|d| d.owner == a)
                    .context("Вложение недоступно")?;
                if *allow {
                    d.grants.insert(with.clone());
                } else {
                    d.grants.remove(with);
                }
            }
            Operation::Delegate {
                company,
                dept,
                person,
                allow,
            } => {
                ensure!(
                    w.businesses
                        .get(company)
                        .is_some_and(|b| b.open && b.owner == a)
                        && (!*allow || employee(w, *company, *person)),
                    "Роль недоступна"
                );
                if *allow {
                    self.roles.insert((*company, *dept, *person));
                } else {
                    self.roles.remove(&(*company, *dept, *person));
                }
            }
            Operation::Auto { on } => {
                if *on {
                    self.auto.insert(a);
                } else {
                    self.auto.remove(&a);
                }
            }
        }
        self.seen
            .insert((r.world_id.clone(), a, r.key.clone()), (r.clone(), seq));
        Ok(())
    }
    fn parts(&self, w: &World, a: Id, l: &Letter) -> Vec<Value> {
        l.attachments
            .iter()
            .map(|s| {
                self.docs
                    .get(s)
                    .filter(|d| self.doc_allowed(w, a, d))
                    .map_or(
                        json!({"state":"closed"}),
                        |d| json!({"state":"open","id":s,"name":d.name,"text":d.text}),
                    )
            })
            .collect()
    }
    pub fn view(
        &self,
        w: &World,
        a: Id,
        filter: &str,
        query: &str,
        now: i64,
        before: Option<i64>,
        limit: usize,
    ) -> Result<Value> {
        ensure!(alive(w, a), "Житель недоступен");
        ensure!(
            matches!(
                filter,
                "all" | "unread" | "sent" | "later" | "inbox" | "personal" | "work"
            ) && query.chars().count() <= 120
                && (1..=200).contains(&limit)
                && before.is_none_or(|cursor| cursor > 0),
            "Неверный фильтр"
        );
        let needle = query.to_lowercase();
        let mut rows = Vec::new();
        let mut unread = 0;
        let mut visible = 0;
        let mut next_before = None;
        let mut last = None;
        for (s, m) in self.messages.iter().rev() {
            if !self.visible(w, a, m) {
                continue;
            }
            let received = self.owns(w, a, &m.letter.to);
            let is_unread = received && !self.read.contains(&(a, *s));
            let later = self.later.get(&(a, *s)).filter(|t| **t > now);
            unread += is_unread as usize;
            let sel = match filter {
                "unread" => is_unread && later.is_none(),
                "later" => later.is_some(),
                "sent" => self.owns(w, a, &m.letter.from),
                "inbox" => received && later.is_none(),
                "personal" => {
                    matches!(m.letter.to, Address::Person { .. })
                        && matches!(m.letter.from, Address::Person { .. })
                }
                "work" => {
                    matches!(m.letter.to, Address::Desk { .. })
                        || matches!(m.letter.from, Address::Desk { .. })
                }
                _ => true,
            };
            if !sel
                || !(m.letter.subject.to_lowercase().contains(&needle)
                    || m.letter.text.to_lowercase().contains(&needle))
            {
                continue;
            }
            visible += 1;
            if before.is_some_and(|n| *s >= n) {
                continue;
            }
            if rows.len() == limit {
                next_before = last;
                continue;
            }
            last = Some(*s);
            let forwarded=m.forward.map(|i|self.load(w,a,i).ok().map_or(json!({"state":"closed"}),|o|json!({"state":"open","id":i,"subject":o.letter.subject,"text":o.letter.text,"attachments":self.parts(w,a,&o.letter)})));
            rows.push(json!({"id":s,"thread":if self.load(w,a,m.thread).is_ok(){m.thread}else{*s},"reply_to":m.reply.filter(|i|self.load(w,a,*i).is_ok()),"forward":forwarded,"at":m.at,"from":m.letter.from,"to":m.letter.to,"subject":m.letter.subject,"text":m.letter.text,"unread":is_unread,"later":later,"received":received,"invitation":m.letter.invitation,"answer":self.answers.get(&(m.letter.to.clone(),*s)),"attachments":self.parts(w,a,&m.letter)}));
        }
        let mut boxes = vec![Address::person(a)];
        let mut directory = vec![];
        for (&id, r) in &w.residents {
            if r.alive {
                directory.push(json!({"address":Address::person(id),"label":r.name}));
            }
        }
        for (&id, b) in &w.businesses {
            if b.open {
                for dept in [Desk::Office, Desk::People, Desk::Orders] {
                    let addr = Address::Desk { company: id, dept };
                    if self.owns(w, a, &addr) {
                        boxes.push(addr.clone())
                    }
                    directory.push(json!({"address":addr,"label":b.name}));
                }
            }
        }
        let drafts:Vec<_>=self.drafts.iter().filter(|((id,_),l)|*id==a&&self.owns(w,a,&l.from)).map(|((_,slot),l)|json!({"slot":slot,"subject":l.subject,"text":l.text,"from":l.from,"to":l.to,"invitation":l.invitation,"attachments":self.parts(w,a,l)})).collect();
        let docs: Vec<_> = self
            .docs
            .iter()
            .filter(|(_, d)| d.owner == a)
            .map(|(s, d)| json!({"id":s,"name":d.name,"text":d.text,"grants":d.grants}))
            .collect();
        let offices:Vec<_>=w.businesses.values().filter(|b|b.open&&b.owner==a).map(|b|json!({"company":b.id,"employees":b.employees.keys().collect::<Vec<_>>(),"delegates":self.roles.iter().filter(|(id,_,_)|*id==b.id).collect::<Vec<_>>()})).collect();
        Ok(
            json!({"messages":rows,"next_before":next_before,"matching":visible,"unread":unread,"drafts":drafts,"documents":docs,"boxes":boxes,"directory":directory,"offices":offices,"auto":self.auto.contains(&a)}),
        )
    }
    pub fn next_auto(&self, w: &World, a: Id, t: i64) -> Option<Operation> {
        if !self.auto.contains(&a) {
            return None;
        }
        let resident = w.residents.get(&a)?;
        for (&id, m) in &self.messages {
            if !self.owns(w, a, &m.letter.to)
                || self.read.contains(&(a, id))
                || self.later.get(&(a, id)).is_some_and(|n| *n > t)
            {
                continue;
            }
            // A recipient can defer once. Acceptance is an explicit simulated decision and never enrols in work or spends money.
            if self.later.get(&(a, id)).is_none() && resident.traits.conscientiousness < 0.4 {
                return Some(Operation::Later {
                    message: id,
                    until: t + 1440,
                });
            }
            if m.letter.invitation && !self.answers.contains_key(&(m.letter.to.clone(), id)) {
                let affinity = match &m.letter.from {
                    Address::Person { id } => *resident.relations.get(id).unwrap_or(&0.0),
                    _ => 0.0,
                };
                return Some(Operation::Respond {
                    message: id,
                    accept: resident.traits.openness + affinity > 0.55,
                });
            }
            return Some(Operation::Read { message: id });
        }
        None
    }
}
