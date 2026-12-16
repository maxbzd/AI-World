//! HTTP and WebSocket both page via events_after. Use an actual committed
//! private operation, not just a mock object already stripped of its payload.
use super::*;
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    registry::{Access, Action, Request, Visibility},
    sim::Sim,
};
#[test]
fn registry_record_keeps_cursor_but_no_person_or_command() -> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let file = dir.path().join("feed.db");
    let pack = Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?;
    let mut sim = Sim::create(
        &file,
        pack,
        92001,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let before = sim.world.journal_revision;
    let request = Request {
        request_id: "hidden-id".into(),
        world_id: "example".into(),
        actor: 1,
        expected_revision: before,
        expected_minute: sim.world.now.0,
        target: None,
        action: Action::CreateSite {
            name: "Видит только владелец".into(),
            app: None,
            business_id: None,
            visibility: Visibility::Private,
        },
    };
    let done = sim.registry_command(
        Access::Enabled {
            world_id: "example",
            actor: Some(1),
        },
        request,
    )?;
    assert!(done.accepted);
    let check = || {
        let (page, next) = events_after(&file, before, 1).unwrap();
        assert_eq!(next, done.revision);
        assert_eq!(page.len(), 1);
        assert_eq!(page[0]["subject"], Value::Null);
        assert_eq!(page[0]["payload"], json!({"type":"registry"}));
        assert_eq!(page[0]["kind"], "registry");
        assert!(events_after(&file, next, 1).unwrap().0.is_empty());
    };
    check();
    let c = Connection::open(&file)?;
    // Either marker alone must prevent falling through to unredacted JSON.
    assert_eq!(
        c.execute(
            "UPDATE events SET kind='effects',subject=1 WHERE seq=?1",
            [done.revision]
        )?,
        1
    );
    check();
    assert_eq!(c.execute("UPDATE events SET kind='registry', payload=json_set(payload,'$.type','effects') WHERE seq=?1",[done.revision])?,1);
    check();
    Ok(())
}
