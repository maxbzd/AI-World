//! Integration check for the single HTTP and WebSocket event-page builder.
use super::*;
use aiworld_core::{
    attention::{Command, Intent},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};

#[test]
fn private_slots_advance_the_public_cursor_without_leaking_or_erasing_recall() -> anyhow::Result<()>
{
    let dir = tempfile::tempdir()?;
    let db = dir.path().join("attention.db");
    let pack = Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?;
    let mut s = Sim::create(
        &db,
        pack,
        95003,
        3,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let id = 1;
    let before = s.store.events_of(id, true, 1)?;
    assert_eq!(before.len(), 1);
    let mark = s.world.attention.revision();
    let world = "world-private-95";
    for i in 0..6 {
        let req = Intent {
            actor: id,
            world_id: world.into(),
            request_id: format!("never-export-{i}"),
            expected_revision: s.world.attention.revision(),
            expected_minute: s.world.now.0,
            command: Command::Preference {
                willing: i % 2 == 0,
                daily_minutes: 47,
            },
        };
        assert!(s.attend(world, req)?.accepted);
    }
    let conn = Connection::open(&db)?;
    let rows = events_after(&db, mark, 5).unwrap();
    assert_eq!(rows.1, mark + 5);
    assert_eq!(rows.0.len(), 5);
    for (i, value) in rows.0.iter().enumerate() {
        assert_eq!(
            value,
            &json!({"seq":mark+i as i64+1, "kind":"private", "subject":null,
            "payload":{"type":"private"},"t":null,"date":null})
        );
    }
    assert_eq!(s.store.events_of(id, true, 1)?, before);
    assert_eq!(s.store.events_of(id, false, 1)?, before);
    // Damage only the synthetic fixture. The payload discriminator must still
    // protect the public channel if the separate SQLite kind is wrong.
    conn.execute("UPDATE events SET kind='effects' WHERE seq=?1", [mark + 6])?;
    let (page, last) = events_after(&db, rows.1, 5).unwrap();
    assert_eq!(last, mark + 6);
    assert_eq!(page.len(), 1);
    assert_eq!(page[0]["payload"], json!({"type":"private"}));
    assert!(page[0]["subject"].is_null());
    assert!(events_after(&db, last, 1).unwrap().0.is_empty());
    Ok(())
}
