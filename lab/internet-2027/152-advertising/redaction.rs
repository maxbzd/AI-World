#[cfg(test)]
mod advertising_privacy {
    use super::*;
    #[test]
    fn exposure_and_orders_never_escape_the_event_feed() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("synthetic.db");
        let db = Connection::open(&path).unwrap();
        db.execute_batch(
            "CREATE TABLE events(seq INTEGER,t INTEGER,kind TEXT,subject INTEGER,payload TEXT)",
        )
        .unwrap();
        for (seq, kind, payload_kind) in [
            (1, "advertising", "advertising"),
            (2, "unknown", "advertising"),
            (3, "advertising", "unknown"),
        ] {
            let payload = json!({"type":payload_kind,"record":{"actor":8,"campaign":23,"request_id":"private-key"}});
            db.execute(
                "INSERT INTO events VALUES (?1,7,?2,8,?3)",
                params![seq, kind, payload.to_string()],
            )
            .unwrap();
        }
        let (events, last) = events_after(&path, 0, 3).unwrap();
        assert_eq!((events.len(), last), (3, 3));
        for (i, event) in events.iter().enumerate() {
            assert_eq!(event["seq"], i + 1);
            assert_eq!(event["subject"], Value::Null);
            assert_eq!(event["kind"], "private");
            assert_eq!(event["payload"], json!({"type":"private"}));
        }
    }
}
