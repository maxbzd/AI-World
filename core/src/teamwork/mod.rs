//! Local, opt-in workspaces. The ordinary R6 event log stays unchanged. A separate,
//! transactional domain journal lives in the same world file and follows its fork.
//! This is a player-operated view of fictitious people, not external authentication.
use crate::{projects::Status, world::World};
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
mod journal;
pub use journal::{Request, call};
type Id = i64;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Enable,
    Disable,
    Create {
        title: String,
        #[serde(default)]
        firm: Option<u32>,
        #[serde(default)]
        project: Option<u32>,
    },
    Invite {
        space: Id,
        who: u32,
    },
    Respond {
        space: Id,
        accept: bool,
    },
    Leave {
        space: Id,
    },
    Remove {
        space: Id,
        who: u32,
    },
    Document {
        space: Id,
        title: String,
        text: String,
    },
    Edit {
        space: Id,
        doc: Id,
        base: Id,
        text: String,
    },
    Comment {
        space: Id,
        doc: Id,
        version: Id,
        text: String,
    },
    Share {
        space: Id,
        doc: Id,
        version: Id,
    },
    Unshare {
        space: Id,
        link: Id,
    },
    Propose {
        space: Id,
        doc: Id,
        version: Id,
        text: String,
        assignee: u32,
    },
    Vote {
        space: Id,
        motion: Id,
        agree: bool,
    },
    Decide {
        space: Id,
        motion: Id,
    },
    Task {
        space: Id,
        motion: Id,
        action: TaskAction,
    },
}
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum TaskAction {
    Accept,
    Decline,
    Finish,
}
impl Op {
    fn space(&self) -> Option<Id> {
        use Op::*;
        match self {
            Enable | Disable | Create { .. } => None,
            Invite { space, .. }
            | Respond { space, .. }
            | Leave { space }
            | Remove { space, .. }
            | Document { space, .. }
            | Edit { space, .. }
            | Comment { space, .. }
            | Share { space, .. }
            | Unshare { space, .. }
            | Propose { space, .. }
            | Vote { space, .. }
            | Decide { space, .. }
            | Task { space, .. } => Some(*space),
        }
    }
}
fn field(s: &str, n: usize) -> Result<()> {
    ensure!(
        !s.trim().is_empty()
            && s.chars().count() <= n
            && !s
                .chars()
                .any(|c| c.is_control() && !matches!(c, '\n' | '\t')),
        "Недопустимый текст"
    );
    Ok(())
}
#[derive(Debug, Serialize)]
struct Version {
    id: Id,
    author: u32,
    minute: i64,
    text: String,
}
#[derive(Debug, Serialize)]
struct Comment {
    id: Id,
    version: Id,
    author: u32,
    minute: i64,
    text: String,
}
#[derive(Debug, Serialize)]
struct Doc {
    title: String,
    versions: Vec<Version>,
    comments: Vec<Comment>,
}
impl Doc {
    fn version(&self, id: Id) -> Result<&Version> {
        self.versions
            .iter()
            .find(|v| v.id == id)
            .context("Нет такой версии")
    }
}
#[derive(Debug, Serialize)]
struct Motion {
    doc: Id,
    version: Id,
    author: u32,
    assignee: u32,
    text: String,
    votes: BTreeMap<u32, bool>,
    decision: Option<bool>,
    task: &'static str,
}
#[derive(Debug, Serialize)]
struct Link {
    doc: Id,
    version: Id,
    issuer: u32,
    open: bool,
}
#[derive(Debug, Serialize)]
struct Change {
    source: &'static str,
    seq: Id,
    actor: u32,
    minute: i64,
    kind: &'static str,
}
#[derive(Debug, Serialize)]
struct Space {
    title: String,
    owner: u32,
    firm: Option<u32>,
    project: Option<u32>,
    members: BTreeSet<u32>,
    invites: BTreeSet<u32>,
    docs: BTreeMap<Id, Doc>,
    motions: BTreeMap<Id, Motion>,
    links: BTreeMap<Id, Link>,
    audit: Vec<Change>,
}
fn eligible(w: &World, id: u32, firm: Option<u32>, project: Option<u32>) -> bool {
    w.residents.get(&id).is_some_and(|r| r.alive && !r.real)
        && firm.is_none_or(|f| {
            w.businesses.get(&f).is_some_and(|b| {
                b.open
                    && (b.owner == id
                        || (b.employees.contains_key(&id) && w.residents[&id].employer == Some(f)))
            })
        })
        && project.is_none_or(|p| {
            w.projects.for_member(id).any(|q| {
                q.id == p
                    && q.status == Status::Active
                    && q.team
                        .iter()
                        .all(|id| w.residents.get(id).is_some_and(|r| !r.real))
            })
        })
}
#[derive(Default)]
struct Board {
    on: bool,
    spaces: BTreeMap<Id, Space>,
}
impl Board {
    // Run after every native event: a dismissal/rehire cannot silently regain a
    // workspace. Project closure and the death of an issuer also revoke old links.
    fn reconcile(&mut self, w: &World, native: Option<(Id, i64)>) {
        for s in self.spaces.values_mut() {
            let member_count = s.members.len();
            s.members.retain(|id| {
                let keep = eligible(w, *id, s.firm, s.project);
                if !keep && let Some((seq, minute)) = native {
                    s.audit.push(Change {
                        source: "native",
                        seq,
                        minute,
                        actor: *id,
                        kind: "native_access_ended",
                    });
                }
                keep
            });
            s.invites.retain(|id| eligible(w, *id, s.firm, s.project));
            // No membership loss: this native event cannot invalidate a vote, assignment,
            // owner or issuer. In particular, do not scan every historical motion per tick.
            if native.is_some() && s.members.len() == member_count {
                continue;
            }

            for l in s.links.values_mut() {
                if !s.members.contains(&l.issuer) {
                    l.open = false
                }
            }
            if !s.members.contains(&s.owner) {
                s.owner = s.members.first().copied().unwrap_or(0);
            }
            if s.members.is_empty() {
                s.invites.clear();
            }
            for m in s.motions.values_mut() {
                if m.decision.is_none() {
                    m.votes.retain(|id, _| s.members.contains(id));
                }
                if !s.members.contains(&m.assignee) && matches!(m.task, "accepted" | "offered") {
                    m.task = "cancelled";
                }
            }
        }
    }
    fn apply(&mut self, w: &World, who: u32, n: Id, t: i64, op: &Op) -> Result<()> {
        use Op::*;
        if matches!(op, Enable | Disable) {
            ensure!(
                who == 0 && self.on != matches!(op, Enable),
                "Режим уже задан или нет прав владельца мира"
            );
            self.on = matches!(op, Enable);
            if !self.on {
                for room in self.spaces.values_mut() {
                    for l in room.links.values_mut() {
                        l.open = false;
                    }
                }
            }
            return Ok(());
        }
        ensure!(
            self.on && who != 0 && eligible(w, who, None, None),
            "Действие недоступно"
        );
        if let Create {
            title,
            firm,
            project,
        } = op
        {
            field(title, 96)?;
            ensure!(
                eligible(w, who, *firm, *project),
                "Нет доступа к организации или проекту"
            );
            self.spaces.insert(
                n,
                Space {
                    title: title.clone(),
                    owner: who,
                    firm: *firm,
                    project: *project,
                    members: BTreeSet::from([who]),
                    invites: Default::default(),
                    docs: Default::default(),
                    motions: Default::default(),
                    links: Default::default(),
                    audit: vec![Change {
                        source: "teamwork",
                        seq: n,
                        actor: who,
                        minute: t,
                        kind: "create",
                    }],
                },
            );
            return Ok(());
        }
        let s = self
            .spaces
            .get_mut(&op.space().context("Нет области")?)
            .context("Недоступная область")?;
        if let Respond { accept, .. } = op {
            ensure!(
                s.invites.contains(&who) && eligible(w, who, s.firm, s.project),
                "Нет действующего приглашения"
            );
            s.invites.remove(&who);
            if *accept {
                s.members.insert(who);
            }
            s.audit.push(Change {
                source: "teamwork",
                seq: n,
                actor: who,
                minute: t,
                kind: if *accept { "join" } else { "decline" },
            });
            return Ok(());
        }
        ensure!(s.members.contains(&who), "Недоступная область");
        let kind = match op {
            Invite { who: id, .. } => {
                ensure!(
                    s.owner == who
                        && *id != who
                        && eligible(w, *id, s.firm, s.project)
                        && !s.members.contains(id)
                        && !s.invites.contains(id),
                    "Нельзя пригласить"
                );
                s.invites.insert(*id);
                "invite"
            }
            Leave { .. } => {
                s.members.remove(&who);
                "leave"
            }
            Remove { who: id, .. } => {
                ensure!(
                    s.owner == who
                        && *id != who
                        && (s.members.contains(id) || s.invites.contains(id)),
                    "Нельзя исключить"
                );
                s.members.remove(id);
                s.invites.remove(id);
                "remove"
            }
            Document { title, text, .. } => {
                field(title, 96)?;
                field(text, 8192)?;
                s.docs.insert(
                    n,
                    Doc {
                        title: title.clone(),
                        versions: vec![Version {
                            id: n,
                            author: who,
                            minute: t,
                            text: text.clone(),
                        }],
                        comments: vec![],
                    },
                );
                "document"
            }
            Edit {
                doc, base, text, ..
            } => {
                field(text, 8192)?;
                let d = s.docs.get_mut(doc).context("Нет документа")?;
                ensure!(
                    d.versions.last().is_some_and(|v| v.id == *base),
                    "Конфликт версий; перечитайте документ"
                );
                d.versions.push(Version {
                    id: n,
                    author: who,
                    minute: t,
                    text: text.clone(),
                });
                "edit"
            }
            Comment {
                doc, version, text, ..
            } => {
                field(text, 1200)?;
                let d = s.docs.get_mut(doc).context("Нет документа")?;
                d.version(*version)?;
                d.comments.push(self::Comment {
                    id: n,
                    version: *version,
                    author: who,
                    minute: t,
                    text: text.clone(),
                });
                "comment"
            }
            Share { doc, version, .. } => {
                ensure!(who == s.owner, "Только руководитель открывает редакцию");
                s.docs
                    .get(doc)
                    .context("Нет документа")?
                    .version(*version)?;
                s.links.insert(
                    n,
                    Link {
                        doc: *doc,
                        version: *version,
                        issuer: who,
                        open: true,
                    },
                );
                "share"
            }
            Unshare { link, .. } => {
                ensure!(who == s.owner, "Только руководитель отзывает ссылку");
                let l = s
                    .links
                    .get_mut(link)
                    .filter(|l| l.open)
                    .context("Нет открытой ссылки")?;
                l.open = false;
                "unshare"
            }
            Propose {
                doc,
                version,
                text,
                assignee,
                ..
            } => {
                field(text, 1000)?;
                ensure!(s.members.contains(assignee), "Исполнитель вне проекта");
                s.docs
                    .get(doc)
                    .context("Нет документа")?
                    .version(*version)?;
                s.motions.insert(
                    n,
                    Motion {
                        doc: *doc,
                        version: *version,
                        author: who,
                        assignee: *assignee,
                        text: text.clone(),
                        votes: BTreeMap::new(),
                        decision: None,
                        task: "none",
                    },
                );
                "propose"
            }
            Vote { motion, agree, .. } => {
                let m = s
                    .motions
                    .get_mut(motion)
                    .filter(|m| m.decision.is_none())
                    .context("Нет открытого решения")?;
                m.votes.insert(who, *agree);
                "vote"
            }
            Decide { motion, .. } => {
                ensure!(who == s.owner, "Только руководитель фиксирует решение");
                let m = s
                    .motions
                    .get_mut(motion)
                    .filter(|m| m.decision.is_none())
                    .context("Нет открытого решения")?;
                ensure!(
                    s.members.iter().all(|id| m.votes.contains_key(id)),
                    "Не все участники высказались"
                );
                let yes = s.members.iter().all(|id| m.votes[id]) && s.members.contains(&m.assignee);
                m.decision = Some(yes);
                m.task = if yes { "offered" } else { "none" };
                "decide"
            }
            Task { motion, action, .. } => {
                let m = s.motions.get_mut(motion).context("Задача недоступна")?;
                ensure!(
                    m.decision == Some(true) && who == m.assignee,
                    "Нет согласованного предложения"
                );
                m.task = match (m.task, action) {
                    ("offered", TaskAction::Accept) => "accepted",
                    ("offered", TaskAction::Decline) => "declined",
                    ("accepted", TaskAction::Finish) => "finished",
                    _ => bail!("Недопустимый переход задачи"),
                };
                "task"
            }
            _ => unreachable!(),
        };
        s.audit.push(Change {
            source: "teamwork",
            seq: n,
            actor: who,
            minute: t,
            kind,
        });
        if matches!(op, Leave { .. } | Remove { .. }) {
            self.reconcile(w, None);
        }
        Ok(())
    }
    fn view(&self, w: &World, who: u32) -> Value {
        let mut spaces = vec![];
        let mut invitations = vec![];
        if self.on && eligible(w, who, None, None) {
            for (id, s) in &self.spaces {
                if s.members.contains(&who) {
                    let mut v = json!(s);
                    v["id"] = json!(id);
                    v["native_entries"] = json!(
                        s.project
                            .and_then(|pid| w.projects.for_member(who).find(|p| p.id == pid))
                            .map(|p| &p.entries)
                    );
                    spaces.push(v)
                } else if s.invites.contains(&who) {
                    invitations.push(json!({"id":id,"title":s.title,"by":s.owner}))
                }
            }
        }
        json!({"enabled":self.on,"spaces":spaces,"invitations":invitations,
          "residents":w.residents.iter().filter(|(_,r)|r.alive&&!r.real).map(|(id,r)|json!({"id":id,"name":r.name})).collect::<Vec<_>>()})
    }
    fn public(&self, link: Id) -> Result<Value> {
        ensure!(self.on, "Ссылка недоступна");
        for s in self.spaces.values() {
            if let Some(l) = s
                .links
                .get(&link)
                .filter(|l| l.open && s.members.contains(&l.issuer))
            {
                let d = &s.docs[&l.doc];
                let v = d.version(l.version)?;
                return Ok(json!({"title":d.title,"version":v.id,"text":v.text}));
            }
        }
        bail!("Ссылка недоступна")
    }
}
