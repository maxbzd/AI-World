use super::*;
use aiworld_core::{
    hosting::{Access, Action, Grant, Principal, Request, Tariff},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
};

#[test]
fn private_hosting_requests_are_only_cursor_markers() -> anyhow::Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = tmp.path().join("test.db");
    let pack = Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?;
    let mut s = Sim::create(
        &db,
        pack,
        106011,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    s.god(
        vec![1, 2],
        vec![GodOp::SetAge { years: 30 }, GodOp::SetCash { uah: 1500.0 }],
        "control",
    )?;
    let initial = s.world.journal_revision;
    for (actor, action) in [
        (
            1,
            Action::Rent {
                tariff: Tariff::Start,
                quoted_minor: 1200,
            },
        ),
        (2, Action::StartOrder),
    ] {
        let rev = s.world.journal_revision;
        let gate = Access::Authorized(Grant {
            world_id: "profile",
            principal: Principal::Resident(actor),
            site_id: 415,
            version: 1,
            owner_id: 1,
            revision: rev,
            minute: 0,
        });
        let r = Request {
            world_id: "profile".into(),
            actor: Some(actor),
            request_id: format!("private:{actor}"),
            site_id: 415,
            version: 1,
            expected_minute: 0,
            expected_revision: rev,
            action,
        };
        assert!(s.host_site(gate, r)?.accepted);
        assert!(
            s.store
                .events_of(actor, true, 100)?
                .iter()
                .all(|(_, e)| e.kind() != "hosting")
        );
    }
    let mut last = initial;
    for step in 1..=2 {
        let (page, cursor) = events_after(&db, last, 1).unwrap();
        assert_eq!(cursor, initial + step);
        assert_eq!(
            page,
            vec![
                json!({"seq":cursor,"kind":"private","subject":null,"payload":{"type":"private"},"date":null,"t":null})
            ]
        );
        last = cursor;
    }
    assert!(events_after(&db, last, 1).unwrap().0.is_empty());
    Ok(())
}
