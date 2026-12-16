// Compiled as a child of the real #92 registry in an isolated directory.
use super::*;
use crate::addresses as addr;

pub(crate) fn reserved(world: &World, host: &str) -> bool {
    world.registry.names.contains_key(host)
}

fn issued(w: &World, scope: &str, id: u64) -> bool {
    w.registry
        .requests
        .get(scope)
        .is_some_and(|m| m.values().any(|seq| *seq as u64 == id))
}

/// A site-backed page in this joint test is an existing R6 publication
/// attached to this site's current version by its author/controller.
/// #102 editor pages require their own authority, not a guessed ID.
pub(crate) fn published(
    w: &World,
    target: &addr::ObjectRef,
    controller: Option<u32>,
    at: SimTime,
) -> bool {
    let site_id = target.site_id.unwrap_or(target.id);
    let Some(a) = w.registry.assets.get(&site_id) else {
        return false;
    };
    let Some(owner) = a.controller(w) else {
        return false;
    };
    if !a.is_public()
        || a.version != target.version
        || a.kind() != Kind::Site
        || !issued(w, &target.world_id, site_id)
        || controller.is_some_and(|id| id != owner)
    {
        return false;
    }
    match target.kind {
        addr::Kind::Site => true,
        addr::Kind::Page => {
            let mut matches = w.posts.iter().filter(|p| p.id as u64 == target.id);
            matches
                .next()
                .is_some_and(|p| p.author == owner && p.at <= at)
                && matches.next().is_none()
        }
        addr::Kind::Post => false,
    }
}

pub(crate) fn permanent(
    w: &World,
    scope: &str,
    host: &str,
) -> Option<(addr::Hop, addr::ObjectRef)> {
    let id = *w.registry.names.get(host)?;
    if !issued(w, scope, id) {
        return None;
    }
    let site = *w.registry.domain_sites.get(&id)?;
    let a = w.registry.assets.get(&site)?;
    let seq = i64::try_from(id).ok()?;
    Some((
        addr::Hop {
            domain_id: seq,
            tenure_seq: seq,
            binding_seq: seq,
        },
        addr::ObjectRef {
            world_id: scope.into(),
            kind: addr::Kind::Site,
            id: site,
            site_id: None,
            version: a.version,
        },
    ))
}
