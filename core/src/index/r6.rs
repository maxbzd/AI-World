//! R6 has a single public post history (#81 reserves 8). No titles or
//! snippets from account tables, thoughts, DMs, works in progress or V7.
//! R6 does not declare a post language; never guess it from a resident.
use super::*;
use crate::{sim::Sim, world::PostRec};

pub const HISTORY: u64 = 8;

/// Build on a freshly validated idle Sim. The host supplies a unique save
/// identity and the applied revision, never a seed or a client parameter.
/// Borrowing Sim forbids simulation steps for the duration of this view.
pub struct Archive<'a> {
    sim: &'a Sim,
    world_id: &'a str,
    revision: u64,
    posts: BTreeMap<Key, (&'a PostRec, u64)>,
}

impl<'a> Archive<'a> {
    pub fn new(sim: &'a Sim, world_id: &'a str, revision: u64) -> Option<Self> {
        // Never project a mixed save containing a user-supplied real profile.
        if sim.world.residents.values().any(|resident| resident.real) {
            return None;
        }
        let mut view = Self {
            sim,
            world_id,
            revision,
            posts: BTreeMap::new(),
        };
        let head = view.head()?;
        let seq = sim
            .store
            .index108_sources(&sim.world.posts, head.at_minute)
            .ok()?;
        for p in sim.world.posts.iter().filter(|p| p.at <= sim.world.now) {
            sim.world.residents.get(&p.author)?;
            let key = Key {
                kind: Kind::Post,
                id: p.id.into(),
                app_id: Some(HISTORY),
            };
            if view.posts.insert(key, (p, *seq.get(&p.id)?)).is_some() {
                return None;
            }
        }
        view.head()?;
        Some(view)
    }
}

impl Source for Archive<'_> {
    fn head(&self) -> Option<Head<'_>> {
        let at_minute = self.sim.world.now.0;
        self.sim
            .store
            .index108_current(self.revision, at_minute)
            .then_some(Head {
                world_id: self.world_id,
                revision: self.revision,
                at_minute,
            })
    }
    fn keys(&self) -> Vec<Key> {
        self.posts.keys().copied().collect()
    }
    fn find(&self, viewer: Viewer, key: Key) -> Option<Metadata> {
        match viewer {
            Viewer::Observer => (),
            Viewer::Resident(id) if self.sim.world.residents.get(&id)?.alive => (),
            _ => return None,
        }
        let (p, source_seq) = *self.posts.get(&key)?;
        Some(Metadata {
            target: Target {
                world_id: self.world_id.into(),
                kind: key.kind,
                id: key.id,
                app_id: key.app_id,
                version: 1,
            },
            source_seq,
            published_minute: p.at.0,
            expires_minute: None,
            language: None,
            status: Status::Live,
            visibility: Visibility::Public,
            public_context: true,
            listed: true,
        })
    }
    fn open(&self, viewer: Viewer, target: &Target) -> Option<Content<'_>> {
        let meta = self.find(viewer, target.key())?;
        if &meta.target != target {
            return None;
        }
        let (p, _) = *self.posts.get(&target.key())?;
        Some(Content {
            target: meta.target,
            title: &p.topic,
            text: &p.text,
        })
    }
}
