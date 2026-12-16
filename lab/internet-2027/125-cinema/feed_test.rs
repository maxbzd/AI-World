// Included by server/src/events_db.rs. No live network listener.
#[test]
fn cinema_projection_hides_tickets_even_if_a_tag_was_damaged() {
    let path =
        std::env::temp_dir().join(format!("aiworld-cinema-feed-{}.sqlite", std::process::id()));
    let c = Connection::open(&path).unwrap();
    c.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY, t INTEGER, kind TEXT, subject INTEGER, payload TEXT)").unwrap();
    for (seq, tag, body_type) in [
        (1, "cinema_v1", "cinema_v1"),
        (2, "cinema_v1", "other"),
        (3, "other", "cinema_v1"),
    ] {
        let payload =
            json!({"type":body_type,"record":{"viewer":791,"private":"hidden"}}).to_string();
        c.execute(
            "INSERT INTO events VALUES(?1,0,?2,791,?3)",
            params![seq, tag, payload],
        )
        .unwrap();
    }
    let (page, last) = events_after(&path, 0, 10).unwrap();
    assert_eq!((page.len(), last), (3, 3));
    for row in page {
        assert_eq!(row["kind"], "cinema_v1");
        assert_eq!(row["subject"], Value::Null);
        assert_eq!(row["payload"], json!({"type":"cinema_v1"}));
    }
    drop(c);
    std::fs::remove_file(path).unwrap();
}
