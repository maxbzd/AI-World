//! Opt-in index of the current, public, fictional Internet. Never a journal,
//! account, cache of rendered answers or authority over later reads.
//!
//! The host binds an index to ONE save identity (not a seed), refreshes it
//! against one authoritative Source, and supplies the current viewer. On
//! reopen construct a fresh index. The real, public R6 adapter is in [r6].
pub mod r6;

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const MAX: u64 = (1 << 53) - 1;
fn valid(n: u64) -> bool {
    (1..=MAX).contains(&n)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Site,
    Page,
    Post,
    Comment,
    Document,
    App,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct Key {
    pub kind: Kind,
    pub id: u64,
    pub app_id: Option<u64>,
}

/// Compatible with #96's wire Target, except we require a pinned version.
/// Unversioned immutable R6 posts have version 1 here and in #100.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub world_id: String,
    pub kind: Kind,
    pub id: u64,
    pub version: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub app_id: Option<u64>,
}

impl Target {
    pub fn key(&self) -> Key {
        Key {
            kind: self.kind,
            id: self.id,
            app_id: self.app_id,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Viewer {
    Observer,
    Resident(u32),
    Account { resident: u32, account: u64 },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Head<'a> {
    pub world_id: &'a str,
    pub revision: u64,
    pub at_minute: i64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Status {
    Draft,
    Live,
    Paused,
    Closed,
    Deleted,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Visibility {
    Public,
    Followers,
    Group,
    Private,
}

/// Internal, not a client-supplied proof of access. A public child of a
/// hidden group is NOT public_context, even for a member or administrator.
/// source_seq identifies the committed edition, not the last sync.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Metadata {
    pub target: Target,
    pub source_seq: u64,
    pub published_minute: i64,
    pub expires_minute: Option<i64>,
    /// Declared by the publisher. None means unknown, not the UI locale.
    pub language: Option<String>,
    pub status: Status,
    pub visibility: Visibility,
    pub public_context: bool,
    pub listed: bool,
}

impl Metadata {
    fn eligible(&self, h: Head<'_>, key: Key) -> bool {
        self.target.world_id == h.world_id
            && self.target.key() == key
            && valid(key.id)
            && valid(self.target.version)
            && key.app_id.is_none_or(valid)
            && (!matches!(key.kind, Kind::Post | Kind::Comment) || key.app_id.is_some())
            && (1..=h.revision).contains(&self.source_seq)
            && (0..=h.at_minute).contains(&self.published_minute)
            && self
                .expires_minute
                .is_none_or(|end| h.at_minute < end && end <= MAX as i64)
            && self.status == Status::Live
            && self.visibility == Visibility::Public
            && self.public_context
            && self.listed
    }
}

/// Returned only by a trusted current source after a successful Open.
/// Do not put forms, roles, mail, private fields or raw event JSON here.
pub struct Content<'a> {
    pub target: Target,
    pub title: &'a str,
    pub text: &'a str,
}

/// Bind all four operations to the same current save, not a stale snapshot.
/// Change head on any change in data, time or rights. Change version and
/// source_seq on edits. For composed objects enforce all parents and origins.
/// No observer fallback for denied residents. On incomplete state return
/// None from head(), not a partial inventory. See the joint #96 / #100 test.
pub trait Source {
    fn head(&self) -> Option<Head<'_>>;
    fn keys(&self) -> Vec<Key>;
    /// Current Find permission; must not load private bodies for indexing.
    fn find(&self, viewer: Viewer, key: Key) -> Option<Metadata>;
    /// Current Open permission for exactly this key AND edition.
    fn open(&self, viewer: Viewer, target: &Target) -> Option<Content<'_>>;
}

/// Host-only result for #109. Keep only target across frames; never expose a
/// collection iterator or internal postings to a client.
#[derive(Debug, PartialEq, Eq)]
pub struct Hit<'a> {
    pub target: Target,
    pub source_seq: u64,
    pub published_minute: i64,
    pub language: Option<String>,
    pub title: &'a str,
    pub text: &'a str,
}

/// For internal measurements, never a count in a viewer response.
#[derive(Default, Debug, PartialEq, Eq)]
pub struct Work {
    pub retokenized: usize,
    pub removed: usize,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Unavailable;

impl std::fmt::Display for Unavailable {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("public index or current snapshot unavailable")
    }
}
impl std::error::Error for Unavailable {}

#[derive(PartialEq, Eq)]
struct Row {
    meta: Metadata,
    terms: BTreeSet<String>,
}

/// Default is OFF. No persistence: cancellation or restart cannot require
/// replaying a second history, moving a save clock or writing a migration.
#[derive(Default, PartialEq, Eq)]
pub struct Index {
    world: Option<String>,
    clock: Option<(u64, i64)>,
    rows: BTreeMap<Key, Row>,
    terms: BTreeMap<String, BTreeSet<Key>>,
}

fn words(s: &str) -> impl Iterator<Item = String> + '_ {
    s.split(|c: char| !c.is_alphanumeric())
        .filter(|t| !t.is_empty())
        .map(str::to_lowercase)
}

impl Index {
    pub fn enabled(world_id: &str) -> Self {
        Self {
            world: Some(world_id.to_owned()),
            ..Self::default()
        }
    }
    pub fn disable(&mut self) {
        *self = Self::default();
    }

    fn head<'a>(&self, source: &'a dyn Source) -> Result<Head<'a>, Unavailable> {
        let world = self.world.as_deref().ok_or(Unavailable)?;
        let h = source.head().ok_or(Unavailable)?;
        if world != h.world_id
            || !(1..=128).contains(&h.world_id.len())
            || !h
                .world_id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"._-:".contains(&b))
            || !valid(h.revision)
            || !(0..=MAX as i64).contains(&h.at_minute)
        {
            return Err(Unavailable);
        }
        Ok(h)
    }

    fn remove(&mut self, key: Key) {
        if let Some(old) = self.rows.remove(&key) {
            for word in old.terms {
                let group = self.terms.get_mut(&word).expect("paired postings");
                group.remove(&key);
                if group.is_empty() {
                    self.terms.remove(&word);
                }
            }
        }
    }

    /// Sweep metadata, not the corpus. This also catches omitted keys,
    /// inherited revocations and time boundaries without a journal event.
    /// An error discards the candidate index; never serve old hits instead.
    pub fn sync(&mut self, source: &dyn Source) -> Result<Work, Unavailable> {
        self.clock = None;
        let result = self.reconcile(source);
        if result.is_err() {
            self.terms.clear();
            self.rows.clear();
        }
        result
    }

    fn reconcile(&mut self, source: &dyn Source) -> Result<Work, Unavailable> {
        let head = self.head(source)?;
        // Reject ambiguous identity before opening even the first copy.
        let keys = source.keys();
        let seen: BTreeSet<_> = keys.iter().copied().collect();
        if seen.len() != keys.len() {
            return Err(Unavailable);
        }
        let mut work = Work::default();
        for key in keys {
            let meta = source
                .find(Viewer::Observer, key)
                .filter(|m| m.eligible(head, key));
            let Some(meta) = meta else {
                if self.rows.contains_key(&key) {
                    self.remove(key);
                    work.removed += 1;
                }
                continue;
            };
            if self.rows.get(&key).is_some_and(|row| row.meta == meta) {
                continue;
            }
            let content = source
                .open(Viewer::Observer, &meta.target)
                .filter(|c| c.target == meta.target)
                .ok_or(Unavailable)?;
            let terms: BTreeSet<_> = words(content.title).chain(words(content.text)).collect();
            self.remove(key);
            for term in &terms {
                self.terms.entry(term.clone()).or_default().insert(key);
            }
            self.rows.insert(key, Row { meta, terms });
            work.retokenized += 1;
        }
        let deleted: Vec<_> = self
            .rows
            .keys()
            .filter(|key| !seen.contains(key))
            .copied()
            .collect();
        work.removed += deleted.len();
        for key in deleted {
            self.remove(key);
        }
        if self.head(source)? != head {
            return Err(Unavailable);
        }
        self.clock = Some((head.revision, head.at_minute));
        Ok(work)
    }

    fn current<'a>(&self, source: &'a dyn Source, viewer: Viewer) -> Result<Head<'a>, Unavailable> {
        let h = self.head(source)?;
        if self.clock != Some((h.revision, h.at_minute))
            || matches!(
                viewer,
                Viewer::Resident(0) | Viewer::Account { resident: 0, .. }
            )
            || matches!(viewer, Viewer::Account {account,..} if !valid(account))
        {
            return Err(Unavailable);
        }
        Ok(h)
    }

    fn hit<'a>(&self, source: &'a dyn Source, viewer: Viewer, key: Key) -> Option<Hit<'a>> {
        let meta = &self.rows.get(&key)?.meta;
        if source.find(Viewer::Observer, key)?.ne(meta)
            || (viewer != Viewer::Observer && source.find(viewer, key)?.ne(meta))
        {
            return None;
        }
        // An owner may be able to open extra fields. Only return the public
        // rendering, and only when this viewer has that exact same edition.
        let c = source.open(Viewer::Observer, &meta.target)?;
        if viewer != Viewer::Observer {
            let personal = source.open(viewer, &meta.target)?;
            if personal.target != c.target || personal.title != c.title || personal.text != c.text {
                return None;
            }
        }
        (c.target == meta.target).then(|| Hit {
            target: c.target,
            title: c.title,
            text: c.text,
            source_seq: meta.source_seq,
            published_minute: meta.published_minute,
            language: meta.language.clone(),
        })
    }

    /// Repaint or open a previously found item. Never substitute a newer
    /// edition, an object in a different save, or a new holder of a name.
    pub fn resolve<'a>(
        &self,
        source: &'a dyn Source,
        viewer: Viewer,
        target: &Target,
    ) -> Option<Hit<'a>> {
        let before = self.current(source, viewer).ok()?;
        let key = target.key();
        if self.rows.get(&key)?.meta.target != *target {
            return None;
        }
        let hit = self.hit(source, viewer, key)?;
        (self.current(source, viewer).ok()? == before).then_some(hit)
    }

    /// Bounded ID-ordered batches for an authorized ranker. None requests
    /// browse (e.g. spelling correction), Some requires every query term.
    /// No hidden count; the next cursor is the last returned target.key().
    pub fn page<'a>(
        &self,
        source: &'a dyn Source,
        viewer: Viewer,
        query: Option<&str>,
        after: Option<Key>,
        limit: usize,
    ) -> Result<Vec<Hit<'a>>, Unavailable> {
        use std::ops::Bound::{Excluded, Unbounded};
        let before = self.current(source, viewer)?;
        if !(1..=512).contains(&limit) || query.is_some_and(|q| q.len() > 512) {
            return Err(Unavailable);
        }
        let terms: BTreeSet<_> = query.into_iter().flat_map(words).collect();
        if query.is_some() && terms.is_empty() {
            return Ok(Vec::new());
        }
        let mut lists = Vec::new();
        for term in terms {
            let Some(list) = self.terms.get(&term) else {
                return Ok(Vec::new());
            };
            lists.push(list);
        }
        let range = (after.map_or(Unbounded, Excluded), Unbounded);
        let mut hits = Vec::new();
        let mut take = |key: Key| {
            if let Some(hit) = self.hit(source, viewer, key) {
                hits.push(hit);
            }
            hits.len() == limit
        };
        if let Some(small) = lists.iter().min_by_key(|l| l.len()) {
            for &key in small.range(range) {
                if lists.iter().all(|l| l.contains(&key)) && take(key) {
                    break;
                }
            }
        } else {
            for (&key, _) in self.rows.range(range) {
                if take(key) {
                    break;
                }
            }
        }
        if self.current(source, viewer)? != before {
            return Err(Unavailable);
        }
        Ok(hits)
    }
}

#[cfg(test)]
#[path = "../../../lab/internet-2027/108-index/checks.rs"]
mod tests;
