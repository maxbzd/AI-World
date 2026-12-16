//! Replace ONLY server/src/search/source.rs in a disposable joint build.
use aiworld_core::{
    index::{
        Index, Kind, Viewer,
        r6::{Archive, HISTORY},
    },
    sim::Sim,
    world::PostRec,
};
use std::collections::BTreeMap;

pub(super) const NAME: &str = "index108";

pub(super) fn confirm(
    sim: &Sim,
    world: &str,
    revision: i64,
    posts: &[&PostRec],
) -> Option<BTreeMap<u32, i64>> {
    let snapshot = Archive::new(sim, world, revision.try_into().ok()?)?;
    let mut idx = Index::enabled(world);
    idx.sync(&snapshot).ok()?;
    let viewer = Viewer::Observer;
    let hits = idx.page(&snapshot, viewer, None, None, 512).ok()?;
    if hits.len() > 400 {
        return None;
    }
    let mut seqs = BTreeMap::new();
    for p in posts {
        let hit = hits.iter().find(|h| h.target.id == u64::from(p.id))?;
        let t = &hit.target;
        if t.kind != Kind::Post
            || t.world_id != world
            || t.app_id != Some(HISTORY)
            || HISTORY != 8
            || t.version != 1
            || hit.published_minute != p.at.0
            || hit.title != p.topic
            || hit.text != p.text
            || idx.resolve(&snapshot, viewer, t).as_ref() != Some(hit)
            || seqs
                .insert(p.id, i64::try_from(hit.source_seq).ok()?)
                .is_some()
        {
            return None;
        }
    }
    Some(seqs)
}
