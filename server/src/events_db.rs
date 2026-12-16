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
        // The same feed backs HTTP and WS. Never publish addresses, actors,
        // checkout keys or terms, even if only one of the type tags matches.
        let (kind, subject) = if kind == "checkout" || payload.get("type").and_then(Value::as_str) == Some("checkout") {
            payload = json!({"type":"checkout"});
            ("checkout".to_owned(), None)
        } else {
            public_effects(&mut payload);
            (kind, subject)
        };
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
    fn checkout_order_is_not_a_public_event_payload() {
        let path = std::env::temp_dir().join(format!("checkout-feed-{}", std::process::id()));
        std::fs::create_dir(&path).unwrap();
        let file = path.join("world.db");
        let db = Connection::open(&file).unwrap();
        db.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT)").unwrap();
        for (kind, tag) in [("checkout", "checkout"), ("checkout", "god"), ("god", "checkout")] {
            let data = json!({"type":tag,"record":{"request_id":"private","address":"fictional","buyer":42}});
            db.execute("INSERT INTO events(t,kind,subject,payload) VALUES (5,?,42,?)", params![kind, data.to_string()]).unwrap();
        }
        drop(db);
        let (events, tail) = events_after(&file, 0, 8).unwrap();
        assert_eq!((events.len(), tail), (3, 3));
        for e in events {
            assert_eq!(e["kind"], "checkout");
            assert_eq!(e["subject"], Value::Null);
            assert_eq!(e["payload"], json!({"type":"checkout"}));
        }
        std::fs::remove_file(file).unwrap();
        std::fs::remove_dir(path).unwrap();
    }
}
