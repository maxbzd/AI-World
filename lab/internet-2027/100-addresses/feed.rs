//! Exercise the same read projection as /events and WS.
use super::*;

#[test]
fn hide_address_payload_and_actor_even_on_kind_mismatch() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("viewer.db");
    let db = Connection::open(&path).unwrap();
    db.execute_batch("CREATE TABLE events (seq INTEGER PRIMARY KEY, t INTEGER, kind TEXT, subject INTEGER, payload TEXT);").unwrap();
    for (i, (kind, tag)) in [
        ("address", "address"),
        ("address", "born"),
        ("born", "address"),
    ]
    .iter()
    .enumerate()
    {
        let body = json!({"type":tag,"record":{"request":{"actor":7,"target":"private.sim","request_id":"secret"}}});
        db.execute(
            "INSERT INTO events VALUES (?1,0,?2,7,?3)",
            params![(i + 1) as i64, kind, body.to_string()],
        )
        .unwrap();
    }
    let (rows, last) = events_after(&path, 0, 10).unwrap();
    assert_eq!((rows.len(), last), (3, 3));
    for row in rows {
        assert_eq!(row["payload"], json!({"type":"address"}));
        assert_eq!(row["kind"], "address");
        assert!(row["subject"].is_null());
    }
}
