//! Wikipedia in the local simulation. A published claim is never a world fact.
//! Playback, decisions and the public catalogue all resolve the same references.
//! All IDs below are local to the enclosing R6 world_id, never titles or hashes.
mod journal;
mod view;

use crate::{time::SimTime, world::World};
pub use journal::*;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
pub use view::*;

const LIMIT: usize = 8192;
const MAX_ID: i64 = (1 << 53) - 1;
const MAX_DEPTH: usize = 6;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Dispatch,
    Post,
    Page,
    Document,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Source {
    pub kind: Kind,
    pub id: i64,
    pub version: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub site_id: Option<i64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub id: i64,
    pub version: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Citation {
    pub source: Source,
    pub against: bool,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Dispatch {
        text: String,
        from: Option<Source>,
    },
    Inspect {
        source: Source,
    },
    Write {
        target: Option<Target>,
        title: String,
        body: String,
        reason: String,
        citations: Vec<Citation>,
    },
    Read {
        target: Target,
    },
    Talk {
        target: Target,
        text: String,
        citation: Citation,
    },
    Revert {
        target: Target,
        restore: u32,
        reason: String,
    },
    Close {
        target: Target,
    },
    Withdraw {
        source: Source,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub actor: u32,
    pub request_id: String,
    pub expected_minute: i64,
    pub expected_revision: i64,
    pub action: Action,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    /// Detect accidental record substitution even when the other link is
    /// valid and readable. This is an integrity check, not authentication.
    fingerprint: u64,
    request: Request,
}

#[derive(Clone, Debug, Serialize)]
struct Dispatch {
    author: u32,
    at: i64,
    text: String,
    from: Option<Source>,
    withdrawn: bool,
}

#[derive(Clone, Debug, Serialize)]
struct Edition {
    target: Target,
    seq: i64,
    author: u32,
    at: i64,
    title: String,
    body: String,
    reason: String,
    citations: Vec<Citation>,
    restored: Option<u32>,
}

#[derive(Clone, Debug, Serialize)]
struct Comment {
    seq: i64,
    target: Target,
    author: u32,
    at: i64,
    text: String,
    citation: Citation,
}

#[derive(Clone, Default, Debug, Serialize)]
struct Article {
    closed: bool,
    versions: Vec<Edition>,
    comments: Vec<Comment>,
}

impl Article {
    fn version(&self, v: u32) -> Option<&Edition> {
        self.versions.get(v.checked_sub(1)? as usize)
    }
    fn head(&self) -> &Edition {
        self.versions.last().expect("an article starts at v1")
    }
}

/// Only an explicit read records an impression. Last seen version and dispute
/// status never advance on publication or an observer's screen refresh.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
struct Impression {
    seq: i64,
    at: i64,
    target: Target,
    disputed: bool,
    prior_version: Option<u32>,
    view_changed: bool,
    discussion_seq: Option<i64>,
}

#[derive(Clone, Debug, Default, Serialize)]
struct Notebook {
    sources: BTreeMap<i64, Source>,
    read: BTreeMap<i64, Impression>,
}

#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Index {
    dispatches: BTreeMap<i64, Dispatch>,
    articles: BTreeMap<i64, Article>,
    // R6 evicts the oldest PostRec when its 400-post presentation window
    // advances. A public post inspected before that can still be cited.
    // Reconstructed on replay, never used as a grant for #102/#105.
    pinned_posts: BTreeMap<i64, crate::world::PostRec>,
    notes: BTreeMap<u32, Notebook>,
    seen: BTreeMap<String, i64>,
    last_minute: i64,
}

impl Index {
    pub(crate) fn is_empty(&self) -> bool {
        self.seen.is_empty()
    }
}

fn token(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}
fn valid(s: &str, max: usize) -> bool {
    !s.trim().is_empty() && s.chars().count() <= max && s.chars().all(|c| {
        c == '\n' || (!c.is_control() && !matches!(c, '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}'))
    })
}
fn eligible(w: &World, id: u32, at: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| r.alive && !r.real && r.age(at) >= 18)
}
fn active(w: &World, id: u32, at: SimTime) -> bool {
    eligible(w, id, at)
        && w.residents
            .get(&id)
            .is_some_and(|r| !r.deployed && r.jail_until.is_none_or(|end| end <= at))
}

/// Bounded in-world link resolution. No external service, text classifier or
/// guessed root: a second telling of the same record keeps the first root.
struct Lookup<'a> {
    world_id: &'a str,
    w: &'a World,
    at: SimTime,
}

#[derive(Debug, Serialize)]
struct Open {
    source: Source,
    author: u32,
    at: i64,
    text: String,
    root: Source,
    chain: Vec<Source>,
}

impl Source {
    fn local(kind: Kind, id: i64) -> Self {
        Self {
            kind,
            id,
            version: 1,
            site_id: None,
        }
    }
}

// The two optional providers live in separate PRs, not in this branch.
// lab/.../joint.py installs their real read-only resolvers in a disposable tree.
fn upstream(_w: &World, _id: &str, _at: SimTime, _s: Source) -> Option<(u32, i64, String)> {
    None
}

impl Lookup<'_> {
    fn resolve(&self, source: Source) -> Option<Open> {
        let mut chain = Vec::new();
        let mut s = source;
        let mut entry = None;
        loop {
            if !(1..=MAX_ID).contains(&s.id) || s.version == 0 || chain.len() > MAX_DEPTH {
                return None;
            }
            let (author, at, text, parent) = match s.kind {
                Kind::Dispatch | Kind::Post if s.version != 1 || s.site_id.is_some() => {
                    return None;
                }
                Kind::Dispatch => {
                    let d = self.w.wiki.dispatches.get(&s.id)?;
                    if d.withdrawn {
                        return None;
                    }
                    (d.author, d.at, d.text.clone(), d.from)
                }
                Kind::Post => {
                    let mut matching = self.w.posts.iter().filter(|p| i64::from(p.id) == s.id);
                    let pin = self.w.wiki.pinned_posts.get(&s.id);
                    let post = matching.next().or(pin)?;
                    if matching.next().is_some()
                        || pin.is_some_and(|old| {
                            old.author != post.author || old.at != post.at || old.text != post.text
                        })
                    {
                        return None;
                    }
                    (post.author, post.at.0, post.text.clone(), None)
                }
                Kind::Page | Kind::Document => {
                    if (s.kind == Kind::Page) != s.site_id.is_some()
                        || s.site_id.is_some_and(|n| !(1..=MAX_ID).contains(&n))
                    {
                        return None;
                    }
                    let (a, t, body) = upstream(self.w, self.world_id, self.at, s)?;
                    (a, t, body, None)
                }
            };
            if at > self.at.0 || !eligible(self.w, author, self.at) || !valid(&text, 8192) {
                return None;
            }
            let (author, at, text) = entry.get_or_insert((author, at, text));
            match parent {
                Some(p) => {
                    chain.push(p);
                    s = p;
                }
                None => {
                    return Some(Open {
                        source,
                        author: *author,
                        at: *at,
                        text: text.clone(),
                        root: s,
                        chain,
                    });
                }
            }
        }
    }
    fn visible(&self, v: &Edition) -> bool {
        v.at <= self.at.0 && v.citations.iter().all(|c| self.resolve(c.source).is_some())
    }
    fn article(&self, id: i64) -> Option<&Article> {
        self.w
            .wiki
            .articles
            .get(&id)
            .filter(|p| !p.closed && self.visible(p.head()))
    }
    fn known(&self, actor: u32, s: Source) -> bool {
        self.w
            .wiki
            .notes
            .get(&actor)
            .is_some_and(|n| n.sources.values().any(|k| k == &s))
    }
    fn opinion(&self, actor: u32, t: Target, seq: i64) -> Impression {
        let p = &self.w.wiki.articles[&t.id];
        let mut disputed = p.head().citations.iter().any(|c| c.against);
        let mut discussion_seq = None;
        for note in &p.comments {
            if note.target == t && self.resolve(note.citation.source).is_some() {
                disputed |= note.citation.against;
                discussion_seq = Some(note.seq);
            }
        }
        let prior = self
            .w
            .wiki
            .notes
            .get(&actor)
            .and_then(|n| n.read.get(&t.id));
        let changed = prior.is_some_and(|i| {
            i.disputed != disputed
                || p.version(i.target.version)
                    .is_some_and(|v| v.body != p.head().body)
        });
        Impression {
            target: t,
            seq,
            at: self.at.0,
            disputed,
            prior_version: prior.map(|i| i.target.version),
            view_changed: changed,
            discussion_seq,
        }
    }
}
