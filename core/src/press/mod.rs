//! Manual, opt-in local newsroom. Facts are references into the existing log,
//! never authored payloads. Only publication consumes a resident's leisure slot.
mod journal;
mod read;
use crate::{
    events::Event,
    life,
    model::{Delta, Primitive},
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
pub use journal::{Access, Receipt};
pub use read::{Article, Edition, FactGroup, Link, Snapshot};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const MAX_ID: i64 = (1 << 53) - 1;
pub const EDIT_MINUTES: i64 = 25;

#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize, PartialOrd, Ord)]
#[serde(deny_unknown_fields)]
pub struct Source {
    pub seq: i64,
    pub firm: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Open {
        name: String,
        reviewer: u32,
    },
    Gather {
        outlet: i64,
        source: Source,
        notes: String,
    },
    Ask {
        article: i64,
        question: String,
    },
    /// A response is either an explicit refusal or a public, attributable-to-role quote.
    Respond {
        article: i64,
        #[serde(deserialize_with = "explicit_response")]
        public_quote: Option<String>,
    },
    Edit {
        article: i64,
        title: String,
        copy: String,
        correction: Option<String>,
    },
    Review {
        article: i64,
        draft_seq: i64,
        approve: bool,
    },
    Publish {
        article: i64,
        draft_seq: i64,
    },
    Discard {
        article: i64,
    },
    Withdraw {
        article: i64,
    },
    Close {
        outlet: i64,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub actor: u32,
    pub action: Action,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
}

#[derive(Debug, Clone)]
struct Opening {
    at: SimTime,
    founder: u32,
}
#[derive(Debug, Clone)]
struct Outlet {
    owner: u32,
    reviewer: u32,
    name: String,
    closed: bool,
}
#[derive(Debug, Clone)]
struct Draft {
    seq: i64,
    title: String,
    copy: String,
    correction: Option<String>,
    approval: Option<bool>,
}
#[derive(Debug, Clone)]
struct Release {
    seq: i64,
    at: SimTime,
    version: u32,
    previous: Option<i64>,
    edited: Draft,
}
#[derive(Debug, Clone)]
struct File {
    outlet: i64,
    source: Source,
    notes: String,
    question: Option<String>,
    // None: no answer. Some(None): explicit refusal. Some(Some): consent for this article.
    answer: Option<Option<String>>,
    draft: Option<Draft>,
    release: Option<Release>,
    withdrawn: bool,
}

#[derive(Default, Debug, Clone)]
pub(crate) struct State {
    revision: i64,
    last_minute: i64,
    record_hash: u64,
    sources: BTreeMap<Source, Opening>,
    outlets: BTreeMap<i64, Outlet>,
    files: BTreeMap<i64, File>,
    receipts: BTreeMap<String, i64>,
}

// An absent field is not a refusal. Require JSON null or a deliberate quote.
fn explicit_response<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<String>, D::Error> {
    Option::<String>::deserialize(d)
}

fn participant(w: &World, id: u32, at: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(at) >= 18 && life::available(r, at))
}
fn text(s: &str, max: usize) -> bool {
    !s.trim().is_empty()
        && s.chars().count() <= max
        && s.chars().all(|c| {
            !c.is_control() && !matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}')
        })
}
fn key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b':' | b'.'))
}
fn free(w: &World, id: u32, t: SimTime) -> bool {
    w.paths.get(&id).is_none_or(|p| {
        p.last_session
            .is_none_or(|s| t.0.saturating_sub(s.0) >= MIN_PER_DAY)
            && p.booking.as_ref().is_none_or(|b| {
                b.when.0.saturating_add(90) <= t.0 || b.when.0 >= t.0.saturating_add(EDIT_MINUTES)
            })
    })
}

impl State {
    pub(crate) fn fold_digest(&self, base: u64) -> u64 {
        if self.receipts.is_empty() {
            base
        } else {
            crate::rng::mix(base, self.record_hash)
        }
    }
    fn visible(&self, w: &World, s: Source, now: SimTime) -> bool {
        self.sources.get(&s).is_some_and(|origin| {
            origin.at <= now
                && w.businesses
                    .get(&s.firm)
                    .is_some_and(|b| b.id == s.firm && b.founded == origin.at)
                && w.residents.get(&origin.founder).is_some_and(|r| !r.real)
        })
    }
    fn open(&self, id: i64) -> Result<&Outlet> {
        self.outlets
            .get(&id)
            .filter(|o| !o.closed)
            .ok_or_else(|| anyhow::anyhow!("unavailable"))
    }
    fn file(&self, id: i64) -> Result<(&File, &Outlet)> {
        let f = self
            .files
            .get(&id)
            .filter(|f| !f.withdrawn)
            .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
        Ok((f, self.open(f.outlet)?))
    }
    // Count every original event, including receipts unrelated to this module.
    // The full reference includes the firm: one resolved turn may open two.
    pub(crate) fn observe(&mut self, t: SimTime, ev: &Event) {
        self.revision += 1;
        if let Event::ActionResolved { id, actions, .. } = ev {
            for a in actions
                .iter()
                .filter(|a| a.ok && matches!(a.primitive, Primitive::StartBusiness { .. }))
            {
                for (who, d) in &a.effects {
                    if let Delta::FoundBusiness {
                        id: firm,
                        capital_minor,
                        ..
                    } = d
                        && who == id
                        && *capital_minor > 0
                        && a.effects.contains(&(
                            *who,
                            Delta::Cash {
                                amount: -capital_minor,
                            },
                        ))
                    {
                        self.sources.insert(
                            Source {
                                seq: self.revision,
                                firm: *firm,
                            },
                            Opening {
                                at: t,
                                founder: *who,
                            },
                        );
                    }
                }
            }
        }
    }
    pub(crate) fn after_roster(&mut self, revision: i64) {
        *self = Self {
            revision,
            ..Self::default()
        };
    }
}

impl Record {
    pub(crate) fn seq(&self) -> i64 {
        self.request.expected_revision.saturating_add(1)
    }
    pub(crate) fn validate(&self, w: &World, seq: i64, t: SimTime) -> Result<()> {
        let r = &self.request;
        let s = &w.press;
        ensure!(
            self.payload_version == 1 && key(&r.request_id) && key(&r.world_id),
            "invalid request"
        );
        ensure!(
            r.expected_revision == s.revision
                && (1..=MAX_ID).contains(&seq)
                && s.revision.checked_add(1) == Some(seq)
                && r.expected_minute == t.0
                && t.0 >= s.last_minute,
            "stale"
        );
        ensure!(!s.receipts.contains_key(&r.request_id), "duplicate");
        ensure!(participant(w, r.actor, t), "unavailable");
        use Action::*;
        match &r.action {
            Open { name, reviewer } => {
                ensure!(
                    text(name, 72) && r.actor != *reviewer && participant(w, *reviewer, t),
                    "invalid desk"
                );
                ensure!(
                    s.outlets.values().filter(|o| o.owner == r.actor).count() < 12,
                    "outlet limit"
                );
            }
            Gather {
                outlet,
                source,
                notes,
            } => {
                let o = s.open(*outlet)?;
                ensure!(
                    r.actor == o.owner && s.visible(w, *source, t) && text(notes, 1200),
                    "unavailable"
                );
                let person = s.sources[source].founder;
                ensure!(
                    o.owner != person && o.reviewer != person,
                    "conflict of interest"
                );
                ensure!(
                    !s.files
                        .values()
                        .any(|f| f.outlet == *outlet && f.source == *source),
                    "story already assigned"
                );
                ensure!(
                    s.files.values().filter(|f| f.outlet == *outlet).count() < 128,
                    "article limit"
                );
            }
            Close { outlet } => ensure!(s.open(*outlet)?.owner == r.actor, "unavailable"),
            Ask { article, question } => {
                let (f, o) = s.file(*article)?;
                ensure!(
                    o.owner == r.actor
                        && f.question.is_none()
                        && f.draft.is_none()
                        && f.release.is_none()
                        && text(question, 400)
                        && participant(w, s.sources[&f.source].founder, t),
                    "unavailable"
                );
            }
            Respond {
                article,
                public_quote,
            } => {
                let (f, _) = s.file(*article)?;
                ensure!(
                    s.sources[&f.source].founder == r.actor
                        && f.question.is_some()
                        && f.answer.is_none()
                        && public_quote.as_ref().is_none_or(|q| text(q, 600)),
                    "unavailable"
                );
            }
            Edit {
                article,
                title,
                copy,
                correction,
            } => {
                let (f, o) = s.file(*article)?;
                ensure!(
                    o.owner == r.actor && f.answer.is_some() && text(title, 96) && text(copy, 1800),
                    "invalid copy"
                );
                match &f.release {
                    None => ensure!(correction.is_none(), "not a correction"),
                    Some(old) => ensure!(
                        old.version < 64
                            && correction.as_ref().is_some_and(|s| text(s, 320))
                            && (old.edited.title != *title || old.edited.copy != *copy),
                        "explain substantive correction"
                    ),
                }
            }
            Review {
                article, draft_seq, ..
            } => {
                let (f, o) = s.file(*article)?;
                ensure!(
                    o.reviewer == r.actor
                        && f.draft
                            .as_ref()
                            .is_some_and(|d| d.seq == *draft_seq && d.approval.is_none()),
                    "unavailable"
                );
            }
            Publish { article, draft_seq } => {
                let (f, o) = s.file(*article)?;
                ensure!(
                    o.owner == r.actor
                        && s.visible(w, f.source, t)
                        && f.draft
                            .as_ref()
                            .is_some_and(|d| d.seq == *draft_seq && d.approval == Some(true)),
                    "not approved"
                );
                ensure!(free(w, r.actor, t), "busy");
            }
            Discard { article } => {
                let (f, o) = s.file(*article)?;
                ensure!(o.owner == r.actor && f.draft.is_some(), "unavailable");
            }
            Withdraw { article } => {
                let (f, o) = s.file(*article)?;
                ensure!(
                    o.owner == r.actor
                        || (s.sources[&f.source].founder == r.actor
                            && f.answer.as_ref().is_some_and(Option::is_some)),
                    "unavailable"
                );
            }
        }
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, t: SimTime) {
        let r = &self.request;
        let s = &mut w.press;
        let seq = s.revision;
        s.receipts.insert(r.request_id.clone(), seq);
        s.last_minute = t.0;
        s.record_hash = crate::rng::mix(
            s.record_hash,
            crate::rng::fnv1a(&serde_json::to_vec(self).expect("press command serializes")),
        );
        use Action::*;
        match &r.action {
            Open { name, reviewer } => {
                s.outlets.insert(
                    seq,
                    Outlet {
                        owner: r.actor,
                        reviewer: *reviewer,
                        name: name.clone(),
                        closed: false,
                    },
                );
            }
            Gather {
                outlet,
                source,
                notes,
            } => {
                s.files.insert(
                    seq,
                    File {
                        outlet: *outlet,
                        source: *source,
                        notes: notes.clone(),
                        question: None,
                        answer: None,
                        draft: None,
                        release: None,
                        withdrawn: false,
                    },
                );
            }
            Ask { article, question } => {
                s.files.get_mut(article).unwrap().question = Some(question.clone())
            }
            Respond {
                article,
                public_quote,
            } => s.files.get_mut(article).unwrap().answer = Some(public_quote.clone()),
            Edit {
                article,
                title,
                copy,
                correction,
            } => {
                s.files.get_mut(article).unwrap().draft = Some(Draft {
                    seq,
                    title: title.clone(),
                    copy: copy.clone(),
                    correction: correction.clone(),
                    approval: None,
                })
            }
            Review {
                article, approve, ..
            } => {
                s.files
                    .get_mut(article)
                    .unwrap()
                    .draft
                    .as_mut()
                    .unwrap()
                    .approval = Some(*approve)
            }
            Publish { article, .. } => {
                let f = s.files.get_mut(article).unwrap();
                f.release = Some(Release {
                    seq,
                    at: t,
                    version: f.release.as_ref().map_or(1, |v| v.version + 1),
                    previous: f.release.as_ref().map(|v| v.seq),
                    edited: f.draft.take().unwrap(),
                });
                w.paths.entry(r.actor).or_default().apply(
                    t,
                    &life::Change::Session {
                        entry: life::Entry {
                            at: t,
                            activity: "press".into(),
                            subject: "editing".into(),
                            minutes: EDIT_MINUTES,
                            note: "Редакционная работа".into(),
                            change: 0.,
                        },
                        skill: None,
                        strain: 0.,
                        social: 0.,
                    },
                );
            }
            Discard { article } => s.files.get_mut(article).unwrap().draft = None,
            Withdraw { article } => s.files.get_mut(article).unwrap().withdrawn = true,
            Close { outlet } => s.outlets.get_mut(outlet).unwrap().closed = true,
        }
    }
}
