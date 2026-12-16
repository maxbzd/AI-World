use super::*;
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
};
use std::path::Path;

fn scenario() -> anyhow::Result<(tempfile::TempDir, Sim)> {
    let dir = tempfile::tempdir()?;
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let mut sim = Sim::create(
        &dir.path().join("source.sqlite"),
        Pack::load(&root)?,
        109001,
        60,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    sim.run_until(sim.world.now.plus_days(7))?;
    assert!(!sim.world.posts.is_empty());
    Ok((dir, sim))
}
#[test]
fn post_needs_own_committed_source() -> anyhow::Result<()> {
    let (_dir, mut sim) = scenario()?;
    let clean = project(&sim, "S1").unwrap();
    let first = sim.world.posts[0].clone();
    sim.world.posts[0].text.push_str(" — нет в журнале");
    assert!(project(&sim, "S1").is_none());
    sim.world.posts[0] = first.clone();
    sim.world.posts.push(first.clone());
    assert!(project(&sim, "S1").is_none());
    sim.world.posts.pop();
    sim.world.posts[0].at = sim.world.now.plus_minutes(2);
    let after = project(&sim, "S1").unwrap();
    assert_eq!(
        after["documents"].as_array().unwrap().len() + 1,
        clean["documents"].as_array().unwrap().len()
    );
    assert!(
        after["documents"]
            .as_array()
            .unwrap()
            .iter()
            .all(|d| d["target"]["id"] != first.id)
    );
    sim.world.posts[0] = first;
    assert_eq!(project(&sim, "S1"), Some(clean));
    Ok(())
}

#[test]
fn refuse_real_pending_and_inconsistent_clocks() -> anyhow::Result<()> {
    let (_dir, mut sim) = scenario()?;
    let first = sim.world.posts[0].author;
    let before = sim.store.load_events()?;
    sim.world.residents.get_mut(&first).unwrap().real = true;
    assert!(project(&sim, "S1").is_none());
    sim.world.residents.get_mut(&first).unwrap().real = false;
    sim.store.meta_set("studio", "pending")?;
    assert!(project(&sim, "S1").is_none());
    sim.store.meta_set("studio", "done")?;
    assert!(project(&sim, "S1").is_some());
    sim.store.meta_set("now", "-1")?;
    assert!(project(&sim, "S1").is_none());
    assert_eq!(sim.store.load_events()?, before);
    Ok(())
}
