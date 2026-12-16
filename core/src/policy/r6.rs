//! R6 only. An opt-in adapter for the *public* legacy cache. Not an
//! alternate route into a social world. V7 saves must use the #89 adapter.
use super::*;
use crate::sim::Sim;

/// #81 reserves 8 for the R6 history, not an active publishing account.
pub const HISTORY: u64 = 8;

pub struct Archive<'a> {
    pub sim: &'a Sim,
    /// Unique save-session key from the host, not a seed or client field.
    pub world_id: &'a str,
    /// Last event actually applied by this host (from the freshly loaded
    /// save). Discard the adapter on any change, including another writer.
    pub revision: u64,
}

impl Source for Archive<'_> {
    fn head(&self) -> Option<Head<'_>> {
        let at_minute = self.sim.world.now.0;
        self.sim
            .store
            .policy96_current(self.revision, at_minute)
            .then_some(Head {
                world_id: self.world_id,
                revision: self.revision,
                at_minute,
            })
    }
    fn resolve(&self, lookup: Lookup<'_>) -> Option<Entry> {
        let (viewer, target) = (lookup.viewer, lookup.target);
        if target.kind != Kind::Post
            || target.world_id != self.world_id
            || target.app_id != Some(HISTORY)
            || target.version.is_some()
        {
            return None;
        }
        let world = &self.sim.world;
        match viewer {
            Viewer::Observer => (),
            Viewer::Resident(id) if world.residents.get(&id)?.alive => (),
            _ => return None,
        }
        let p = world.posts.iter().find(|p| u64::from(p.id) == target.id)?;
        Some(Entry {
            target: Target::post(self.world_id, HISTORY, p.id),
            created_minute: p.at.0,
            expires_minute: None,
            rights: Rights {
                readable: true,
                indexed: true,
                ..Rights::default()
            },
            text: p.text.clone(),
            count: Some(p.likes.into()),
            origin: None,
        })
    }
}
