//! #105. One bounded projection of the R6 journal. Never turn an album
//! membership or a saved article pointer into a permanent grant.
mod journal;
mod media;
mod view;

use crate::{time::SimTime, world::World};
pub use journal::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
pub use view::*;

pub const CAPACITY: usize = 16 * 1024;
const MAX_EDITIONS: usize = 128;
const MAX_ALBUMS: usize = 24;
const MAX_PINS: usize = 64;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Document,
}

/// Wire-compatible subset of #96: no app-specific accounts. A pinned
/// edition cannot silently upgrade. IDs in a fork use the fork's namespace.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub world_id: String,
    pub kind: Kind,
    pub id: i64,
    pub version: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Permit {
    Private,
    View,
    Reuse,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "format", rename_all = "snake_case", deny_unknown_fields)]
pub enum Item {
    Description { work_id: Option<u32> },
    Drawing { pixels: String },
    Melody { notes: String },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Save {
        previous: Option<Target>,
        title: String,
        note: String,
        permit: Permit,
        item: Item,
    },
    Access {
        target: Target,
        permit: Permit,
    },
    /// Unpublishes *all* revisions. Files survive in the author's own archive.
    Withdraw {
        target: Target,
    },
    Album {
        title: String,
    },
    Editor {
        album: i64,
        resident: Option<u32>,
    },
    Pin {
        album: i64,
        target: Target,
    },
    Remove {
        album: i64,
        target: Target,
    },
    Transfer {
        album: i64,
        to: i64,
        target: Target,
    },
    Cover {
        album: i64,
        target: Option<Target>,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub action: Action,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct File {
    pub mime: String,
    pub bytes: Vec<u8>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
    // Only the first use of a file by this author stores the actual bytes.
    file: Option<File>,
}

#[derive(Clone, Debug, Serialize)]
struct Edition {
    title: String,
    note: String,
    work_id: Option<u32>,
    file: Option<i64>,
    permit: Permit,
    seq: i64,
    minute: i64,
}

#[derive(Clone, Debug, Serialize)]
struct Document {
    author: u32,
    versions: Vec<Edition>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
struct Key {
    id: i64,
    version: u32,
}
impl Key {
    fn target(self, world: &str) -> Target {
        Target {
            world_id: world.into(),
            kind: Kind::Document,
            id: self.id,
            version: self.version,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
struct Pin {
    key: Key,
    added_by: u32,
}

#[derive(Clone, Debug, Serialize)]
struct Album {
    title: String,
    owner: u32,
    editor: Option<u32>,
    pins: Vec<Pin>,
    cover: Option<Key>,
}

impl Album {
    fn visible_to(&self, actor: u32, doc: &Document, edition: &Edition) -> bool {
        edition.permit == Permit::Reuse || (actor == doc.author && self.owner == actor)
    }
    fn includes(&self, actor: u32) -> bool {
        self.owner == actor || self.editor == Some(actor)
    }
    fn remove(&mut self, key: Key, actor: u32) -> Result<Pin, Reason> {
        let i = self
            .pins
            .iter()
            .position(|p| p.key == key && (self.owner == actor || p.added_by == actor))
            .ok_or(Reason::Unavailable)?;
        if self.cover == Some(key) {
            self.cover = None;
        }
        Ok(self.pins.remove(i))
    }
    fn add(&mut self, pin: Pin) -> Result<(), Reason> {
        if self.pins.len() >= MAX_PINS || self.pins.iter().any(|p| p.key == pin.key) {
            return Err(Reason::Conflict);
        }
        self.pins.push(pin);
        Ok(())
    }
}

#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Library {
    documents: BTreeMap<i64, Document>,
    albums: BTreeMap<i64, Album>,
    files: BTreeMap<i64, File>,
    // World -> request -> original journal position, never a second log.
    receipts: BTreeMap<String, BTreeMap<String, i64>>,
}

impl Library {
    pub(crate) fn is_empty(&self) -> bool {
        self.receipts.is_empty()
    }
    fn used(&self, actor: u32) -> (usize, usize) {
        let mut bytes = 0usize;
        let mut count = 0usize;
        for d in self.documents.values().filter(|d| d.author == actor) {
            for e in &d.versions {
                bytes += e.title.len() + e.note.len();
                if e.file == Some(e.seq) {
                    bytes += self.files[&e.seq].bytes.len();
                }
                count += 1;
            }
        }
        (bytes, count)
    }
    fn existing(&self, actor: u32, file: &File) -> Option<i64> {
        // No global content fingerprint or equality oracle between authors.
        self.documents
            .values()
            .filter(|d| d.author == actor)
            .flat_map(|d| &d.versions)
            .filter_map(|e| e.file)
            .find(|seq| self.files.get(seq) == Some(file))
    }
    fn repeated(&self, r: &Request) -> Option<i64> {
        self.receipts.get(&r.world_id)?.get(&r.request_id).copied()
    }
    fn entry(&self, key: Key) -> Option<(&Document, &Edition)> {
        let d = self.documents.get(&key.id)?;
        Some((d, d.versions.get(key.version.checked_sub(1)? as usize)?))
    }
}

fn valid_token(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}
fn valid_label(s: &str, max: usize) -> bool {
    !s.trim().is_empty()
        && s.chars().count() <= max
        && !s.chars().any(|c| {
            c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
}
fn eligible(w: &World, id: u32, t: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| r.alive && !r.real && r.age(t) >= 18)
}

// Zero-duration God-mode edits never displace an agenda entry. Do not
// offer them for residents outside the active community.
fn active(w: &World, id: u32, t: SimTime) -> bool {
    eligible(w, id, t)
        && w.residents
            .get(&id)
            .is_some_and(|r| !r.deployed && r.jail_until.is_none_or(|end| end <= t))
}

enum Change {
    Saved {
        id: i64,
        edition: Edition,
        file: Option<File>,
    },
    Permit {
        key: Key,
        permit: Option<Permit>,
    },
    Board {
        id: i64,
        board: Album,
        other: Option<(i64, Album)>,
    },
}

impl Request {
    fn plan(&self, w: &World, at: SimTime) -> Result<Change, Reason> {
        use Reason::*;
        let actor = self.actor;
        let l = &w.library;
        if !valid_token(&self.world_id)
            || !valid_token(&self.request_id)
            || !(1..(1i64 << 52) - 1).contains(&self.expected_revision)
            || l.repeated(self).is_some()
        {
            return Err(Invalid);
        }
        if self.expected_revision != w.journal_revision || self.expected_minute != at.0 {
            return Err(Stale);
        }
        if !active(w, actor, at) {
            return Err(Unavailable);
        }
        let seq = self.expected_revision + 1;
        let lookup = |t: &Target| {
            let key = Key {
                id: t.id,
                version: t.version,
            };
            let (d, e) = l.entry(key).ok_or(Unavailable)?;
            if t.world_id != self.world_id || !eligible(w, d.author, at) {
                return Err(Unavailable);
            }
            Ok((key, d, e))
        };
        let own = |t: &Target| {
            let (key, d, _) = lookup(t)?;
            if d.author != actor {
                return Err(Unavailable);
            }
            Ok(key)
        };
        let board = |id: &i64| {
            l.albums
                .get(id)
                .filter(|a| a.includes(actor) && eligible(w, a.owner, at))
                .cloned()
                .ok_or(Unavailable)
        };
        let pin = |t: &Target, a: &Album| {
            let (k, d, e) = lookup(t)?;
            if e.permit == Permit::Reuse
                || (d.author == actor && a.owner == actor && a.editor.is_none())
            {
                Ok(k)
            } else {
                Err(Unavailable)
            }
        };
        match &self.action {
            Action::Save {
                previous,
                title,
                note,
                permit,
                item,
            } => {
                if !valid_label(title, 72) || (!note.is_empty() && !valid_label(note, 360)) {
                    return Err(Invalid);
                }
                let id = if let Some(t) = previous {
                    let k = own(t)?;
                    if l.documents[&k.id].versions.len() != k.version as usize {
                        return Err(Stale);
                    }
                    k.id
                } else {
                    seq
                };
                let work_id = if let Item::Description { work_id } = item {
                    if let Some(id) = work_id {
                        let mut works = w.residents[&actor].works.iter().filter(|x| x.id == *id);
                        if works.next().is_none_or(|x| {
                            x.title != *title || x.published.is_none_or(|date| date > at)
                        }) || works.next().is_some()
                        {
                            return Err(Unavailable);
                        }
                    } else if note.trim().is_empty() {
                        return Err(Invalid);
                    }
                    *work_id
                } else {
                    None
                };
                let mut file = media::encode(item)?;
                let file_id = match file.as_ref() {
                    None => None,
                    Some(bytes) => match l.existing(actor, bytes) {
                        Some(id) => {
                            file = None;
                            Some(id)
                        }
                        None => Some(seq),
                    },
                };
                let (used, count) = l.used(actor);
                if count >= MAX_EDITIONS
                    || used + title.len() + note.len() + file.as_ref().map_or(0, |f| f.bytes.len())
                        > CAPACITY
                {
                    return Err(Full);
                }
                Ok(Change::Saved {
                    id,
                    edition: Edition {
                        title: title.clone(),
                        note: note.clone(),
                        work_id,
                        file: file_id,
                        permit: *permit,
                        seq,
                        minute: at.0,
                    },
                    file,
                })
            }
            Action::Access { target, permit } => Ok(Change::Permit {
                key: own(target)?,
                permit: Some(*permit),
            }),
            Action::Withdraw { target } => Ok(Change::Permit {
                key: own(target)?,
                permit: None,
            }),
            Action::Album { title } => {
                if !valid_label(title, 72) {
                    return Err(Invalid);
                }
                if l.albums.values().filter(|b| b.owner == actor).count() >= MAX_ALBUMS {
                    return Err(Full);
                }
                Ok(Change::Board {
                    id: seq,
                    board: Album {
                        title: title.clone(),
                        owner: actor,
                        editor: None,
                        pins: vec![],
                        cover: None,
                    },
                    other: None,
                })
            }
            Action::Editor { album, resident } => {
                let mut a = board(album)?;
                if a.owner != actor || resident.is_some_and(|id| id == actor || !active(w, id, at))
                {
                    return Err(Unavailable);
                }
                a.editor = *resident;
                Ok(Change::Board {
                    id: *album,
                    board: a,
                    other: None,
                })
            }
            Action::Pin { album, target } => {
                let mut a = board(album)?;
                let key = pin(target, &a)?;
                a.add(Pin {
                    key,
                    added_by: actor,
                })?;
                Ok(Change::Board {
                    id: *album,
                    board: a,
                    other: None,
                })
            }
            Action::Remove { album, target } => {
                let mut a = board(album)?;
                let (k, d, e) = lookup(target)?;
                // Removing a guessed version cannot reveal its presence
                // after the author has withdrawn the original.
                if !a.visible_to(actor, d, e) {
                    return Err(Unavailable);
                }
                a.remove(k, actor)?;
                Ok(Change::Board {
                    id: *album,
                    board: a,
                    other: None,
                })
            }
            Action::Transfer { album, to, target } => {
                if album == to {
                    return Err(Invalid);
                }
                let (mut a, mut b) = (board(album)?, board(to)?);
                let key = pin(target, &b)?;
                let (_, d, e) = lookup(target)?;
                if !a.visible_to(actor, d, e) {
                    return Err(Unavailable);
                }
                let p = a.remove(key, actor)?;
                b.add(p)?;
                Ok(Change::Board {
                    id: *album,
                    board: a,
                    other: Some((*to, b)),
                })
            }
            Action::Cover { album, target } => {
                let mut a = board(album)?;
                a.cover = if let Some(t) = target {
                    let k = pin(t, &a)?;
                    let (_, _, e) = lookup(t)?;
                    if !a.pins.iter().any(|p| p.key == k)
                        || e.file
                            .and_then(|id| l.files.get(&id))
                            .is_none_or(|f| f.mime != "image/bmp")
                    {
                        return Err(Unavailable);
                    }
                    Some(k)
                } else {
                    None
                };
                Ok(Change::Board {
                    id: *album,
                    board: a,
                    other: None,
                })
            }
        }
    }
}

impl Record {
    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            self.payload_version == 1 && seq == w.journal_revision + 1,
            "library: wrong version or sequence"
        );
        let effect = self
            .request
            .plan(w, at)
            .map_err(|e| anyhow::anyhow!("library #{seq}: {e:?}"))?;
        let expected = match effect {
            Change::Saved { file, .. } => file,
            _ => None,
        };
        anyhow::ensure!(expected == self.file, "library #{seq}: broken attachment");
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, at: SimTime) {
        let r = &self.request;
        let Ok(effect) = r.plan(w, at) else {
            return;
        }; // replay checks before apply
        let l = &mut w.library;
        let seq = r.expected_revision + 1;
        match effect {
            Change::Saved { id, edition, file } => {
                if let Some(file) = file {
                    l.files.insert(seq, file);
                }
                l.documents
                    .entry(id)
                    .or_insert_with(|| Document {
                        author: r.actor,
                        versions: vec![],
                    })
                    .versions
                    .push(edition);
            }
            Change::Permit { key, permit } => {
                if let Some(d) = l.documents.get_mut(&key.id) {
                    if let Some(p) = permit {
                        d.versions[key.version as usize - 1].permit = p;
                    } else {
                        for e in &mut d.versions {
                            e.permit = Permit::Private;
                        }
                    }
                }
            }
            Change::Board { id, board, other } => {
                l.albums.insert(id, board);
                if let Some((id, b)) = other {
                    l.albums.insert(id, b);
                }
            }
        }
        l.receipts
            .entry(r.world_id.clone())
            .or_default()
            .insert(r.request_id.clone(), seq);
    }
}
