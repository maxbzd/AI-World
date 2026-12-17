//! Read-only access to the event table through its own SQLite connection (WAL allows reading
//! while the sim thread writes).

use crate::adapter::format_time;
use rusqlite::{Connection, OpenFlags, params};
use serde_json::{Value, json};
use std::path::Path;

fn open(db: &Path) -> rusqlite::Result<Connection> {
    let c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX)?;
    c.busy_timeout(std::time::Duration::from_secs(5))?;
    Ok(c)
}

pub fn last_seq(db: &Path) -> Result<i64, String> {
    let c = open(db).map_err(|e| e.to_string())?;
    c.query_row("SELECT COALESCE(MAX(seq), 0) FROM events", [], |r| r.get(0)).map_err(|e| e.to_string())
}

/// Events with seq > `after`, oldest first, at most `limit`. Returns (events, last_seq of the page or `after`).
pub fn events_after(db: &Path, after: i64, limit: i64) -> Result<(Vec<Value>, i64), String> {
    let c = open(db).map_err(|e| e.to_string())?;
    let mut st = c
        .prepare("SELECT seq, t, kind, subject, payload FROM events WHERE seq > ?1 ORDER BY seq LIMIT ?2")
        .map_err(|e| e.to_string())?;
    let rows = st
        .query_map(params![after, limit], |r| {
            Ok((r.get::<_, i64>(0)?, r.get::<_, i64>(1)?, r.get::<_, String>(2)?, r.get::<_, Option<i64>>(3)?, r.get::<_, String>(4)?))
        })
        .map_err(|e| e.to_string())?;
    let mut out = Vec::new();
    let mut last = after;
    for row in rows {
        let (seq, t, kind, subject, payload) = row.map_err(|e| e.to_string())?;
        let mut payload: Value = serde_json::from_str(&payload).map_err(|e| format!("corrupt payload at seq {seq}: {e}"))?;
        if kind == "game_v1" || payload["type"] == "game_v1" {
            // No account, request ID, session, wish or removed text in the public feed.
            out.push(json!({"seq": seq, "t": t, "date": format_time(t), "kind": "game_v1",
                "subject": null, "payload": {"type":"game_v1"}}));
            last = seq;
            continue;
        }
        public_effects(&mut payload);
        out.push(json!({"seq": seq, "t": t, "date": format_time(t), "kind": kind, "subject": subject, "payload": payload}));
        last = seq;
    }
    Ok((out, last))
}

// The SQLite log is trusted replay input. The public event feed can show
// an action and its costs, but never the hidden truth or individual verdict.
fn public_effects(payload: &mut Value) {
    fn redact(record: &mut Value) {
        if let Some(effects) = record.get_mut("effects").and_then(Value::as_array_mut) {
            for pair in effects {
                if let Some(change) = pair.get_mut(1).and_then(Value::as_object_mut)
                    && change.get("type").and_then(Value::as_str) == Some("discovery")
                {
                    change.remove("event");
                }
            }
        }
    }
    redact(payload);
    if let Some(actions) = payload.get_mut("actions").and_then(Value::as_array_mut) {
        for action in actions {
            redact(action);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn replay_only_research_values_are_absent_from_public_events() {
        let mut payload = json!({"actions":[{"effects":[
            [1,{"type":"cash","amount":-2000}],
            [1,{"type":"discovery","event":{"change":{"registered":{"sound":true}}}}]
        ]}], "effects":[[2,{"type":"discovery","event":{"change":{"reviewed":{"result":"supports"}}}}]]});
        public_effects(&mut payload);
        assert_eq!(payload["actions"][0]["effects"][0][1]["amount"],-2000);
        assert_eq!(payload["actions"][0]["effects"][1][1],json!({"type":"discovery"}));
        assert_eq!(payload["effects"][0][1],json!({"type":"discovery"}));
    }

    #[test]
    fn game_feed_reveals_neither_player_nor_wish_even_if_one_tag_is_wrong() {
        let dir = std::env::temp_dir().join(format!("feed128-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let db = dir.join("feed.db");
        let c = Connection::open(&db).unwrap();
        c.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY, t, kind, subject, payload)").unwrap();
        for (kind, tag) in [("game_v1", "game_v1"), ("game_v1", "effects"), ("effects", "game_v1")] {
            let payload = json!({"type":tag,"record":{"request":{"actor":9,"command":{"kind":"wish"}}}});
            c.execute("INSERT INTO events(t,kind,subject,payload) VALUES(0,?1,9,?2)",
                      params![kind, payload.to_string()]).unwrap();
        }
        drop(c);
        let (items, last) = events_after(&db, 0, 3).unwrap();
        assert_eq!((items.len(),last), (3,3));
        for item in items {
            assert_eq!(item["subject"], Value::Null);
            assert_eq!(item["kind"], "game_v1");
            assert_eq!(item["payload"], json!({"type":"game_v1"}));
        }
        std::fs::remove_file(db).unwrap();
        std::fs::remove_dir(dir).unwrap();
    }
}
