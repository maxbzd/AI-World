//! Register with `pub mod boundaries;` in policy/mod.rs only in a build
//! that already includes #81 + #83 + #89. Never a fallback to raw events.
use super::*;
use crate::{
    sim::Sim,
    social::{accounts as a, boundaries::Link},
};

pub struct Social<'a> {
    pub sim: &'a Sim,
    /// From the same host binding as Sim::configure_social.
    pub world_id: &'a str,
}

impl Source for Social<'_> {
    fn head(&self) -> Option<Head<'_>> {
        if !self.sim.boundaries89 || !self.sim.reactions83 {
            return None;
        }
        let view = self.sim.checked_social_view(a::Viewer::Observer).ok()??;
        Some(Head {
            world_id: self.world_id,
            revision: view.revision(),
            at_minute: self.sim.world.now.0,
        })
    }

    fn resolve(&self, lookup: Lookup<'_>) -> Option<Entry> {
        let (viewer, key) = (lookup.viewer, lookup.target);
        let app = key.app_id?;
        if key.version.is_some() || key.world_id != self.world_id {
            return None;
        }
        if key.kind == Kind::Account {
            let Viewer::Account { resident, account } = viewer else {
                return None;
            };
            if account != key.id {
                return None;
            }
            let role = self
                .sim
                .social_role(self.world_id, resident, app, account)
                .ok()??;
            // Only the owner may edit the account. An editor can submit a
            // publication, but cannot assume the owner's identity on reads.
            return Some(Entry {
                target: key.clone(),
                created_minute: 0,
                expires_minute: None,
                rights: Rights {
                    edit: role == a::Role::Owner,
                    publish: true,
                    ..Rights::default()
                },
                text: String::new(),
                count: None,
                origin: None,
            });
        }
        if key.kind != Kind::Post {
            return None;
        }
        let who = match viewer {
            Viewer::Observer => a::Viewer::Observer,
            Viewer::Account { resident, account } => a::Viewer::As { resident, account },
            Viewer::Resident(_) => return None,
        };
        let link = Link {
            world_id: key.world_id.clone(),
            app_id: app,
            post_id: key.id.try_into().ok()?,
        };
        let p = self.sim.boundary_link(who, &link).ok()??;
        // "Public" text on a restricted account isn't necessarily public.
        let indexed = p.visibility == "public"
            && self
                .sim
                .boundary_link(a::Viewer::Observer, &link)
                .ok()?
                .is_some();
        let count = self
            .sim
            .discussion(who, p.post_id, 0, 1)
            .ok()?
            .and_then(|thread| {
                if app == a::HISTORY {
                    // R6's estimate is not a zero-length list of #83 actors.
                    thread.post.estimated_likes.map(u64::from)
                } else {
                    Some(thread.counts.likes as u64)
                }
            });
        Some(Entry {
            target: Target::post(self.world_id, p.app_id, p.post_id),
            created_minute: p.created_minute,
            expires_minute: p.expires_minute,
            rights: Rights {
                readable: true,
                indexed,
                public_reference: indexed && app != a::HISTORY,
                protected_pointer: matches!(app, 6 | 7) && p.visibility != "group",
                ..Rights::default()
            },
            text: p.text,
            count,
            origin: p
                .origin_post_id
                .map(|id| Target::post(self.world_id, app, id)),
        })
    }
}
