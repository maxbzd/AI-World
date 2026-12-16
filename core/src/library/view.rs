//! References are data, not permissions. This API never exposes the raw
//! index, a request receipt of another actor, or a file ID.
use super::*;
use serde_json::{Value, json};

pub struct Shelf<'a> {
    pub(super) world_id: &'a str,
    pub(super) actor: Option<u32>,
    pub(super) w: &'a World,
}

#[derive(Clone, Debug, Serialize)]
pub struct Card {
    pub target: Target,
    pub author: u32,
    pub title: String,
    pub note: String,
    pub work_id: Option<u32>,
    pub permit: Permit,
    pub mime: Option<String>,
    pub bytes: usize,
    pub source_seq: i64,
    pub created_minute: i64,
    pub editable: bool,
    pub revisable: bool,
}

impl Shelf<'_> {
    pub fn revision(&self) -> i64 {
        self.w.journal_revision
    }
    pub fn minute(&self) -> i64 {
        self.w.now.0
    }
    fn get(&self, k: Key) -> Option<(&Document, &Edition)> {
        let (d, e) = self.w.library.entry(k)?;
        if !eligible(self.w, d.author, self.w.now)
            || (self.actor != Some(d.author) && e.permit == Permit::Private)
        {
            return None;
        }
        Some((d, e))
    }

    fn card(&self, k: Key) -> Option<Card> {
        let (d, e) = self.get(k)?;
        let editable = self.actor == Some(d.author);
        let file = e.file.and_then(|id| self.w.library.files.get(&id));
        Some(Card {
            target: k.target(self.world_id),
            author: d.author,
            title: e.title.clone(),
            note: e.note.clone(),
            work_id: e.work_id,
            permit: e.permit,
            mime: file.map(|f| f.mime.clone()),
            bytes: file.map_or(0, |f| f.bytes.len()),
            source_seq: e.seq,
            created_minute: e.minute,
            editable,
            revisable: editable && k.version as usize == d.versions.len(),
        })
    }

    pub fn open(&self, t: &Target) -> Option<Card> {
        if self.world_id != t.world_id {
            return None;
        }
        self.card(Key {
            id: t.id,
            version: t.version,
        })
    }

    /// Each attempt to display/play the media resolves the current ACL.
    /// The caller must not cache these bytes or embed them in another object.
    pub fn media(&self, t: &Target) -> Option<&File> {
        if self.world_id != t.world_id {
            return None;
        }
        let (_, e) = self.get(Key {
            id: t.id,
            version: t.version,
        })?;
        self.w.library.files.get(&e.file?)
    }

    /// Embed in a third-party article by reference only. View-only works
    /// are not redistributable, even though their own page is readable.
    pub fn article(&self, t: &Target) -> Option<Card> {
        self.open(t).filter(|c| c.permit == Permit::Reuse)
    }

    fn album_item(&self, album: &Album, k: Key) -> Option<Target> {
        let (d, e) = self.get(k)?;
        if e.permit != Permit::Reuse && !(self.actor == Some(d.author) && album.owner == d.author) {
            return None;
        }
        Some(k.target(self.world_id))
    }

    pub fn snapshot(&self) -> Value {
        let l = &self.w.library;
        let people = self
            .w
            .residents
            .values()
            .filter(|r| eligible(self.w, r.id, self.w.now))
            .map(|r| json!({"id":r.id,"name":r.name}))
            .collect::<Vec<_>>();
        let mut docs = Vec::new();
        for (&id, d) in &l.documents {
            for ver in 1..=d.versions.len() {
                if let Some(card) = self.card(Key {
                    id,
                    version: ver as u32,
                }) {
                    docs.push(card);
                }
            }
        }
        let mut v = json!({"world_id":self.world_id,"revision":self.revision(),"now_minute":self.minute(),
            "actor":self.actor,"people":people,"documents":docs});
        if let Some(actor) = self.actor {
            let (used, count) = l.used(actor);
            v["quota"] = json!({"used":used,"free":CAPACITY-used,"capacity":CAPACITY,"versions_left":MAX_EDITIONS-count});
            let works = self.w.residents[&actor]
                .works
                .iter()
                .filter(|x| {
                    x.published.is_some_and(|d| d <= self.w.now) && valid_label(&x.title, 72)
                })
                .map(|x| json!({"id":x.id,"title":x.title,"kind":x.kind}))
                .collect::<Vec<_>>();
            v["works"] = json!(works);
            let mut albums = Vec::new();
            for (&id, a) in &l.albums {
                if !a.includes(actor) || !eligible(self.w, a.owner, self.w.now) {
                    continue;
                }
                let items = a
                    .pins
                    .iter()
                    .filter_map(|p| {
                        let t = self.album_item(a, p.key)?;
                        Some(json!({"target":t,"movable":p.added_by==actor||a.owner==actor}))
                    })
                    .collect::<Vec<_>>();
                albums.push(
                    json!({"id":id,"title":a.title,"owner":a.owner,"editor":a.editor,
                    "items":items,"cover":a.cover.and_then(|k|self.album_item(a,k))}),
                );
            }
            v["albums"] = json!(albums);
        }
        v
    }
}
