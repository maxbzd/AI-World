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
        // A commitment is not a public post. Suppress both private input
        // and the associated native action, including the subject.
        // The marker alone is user-controllable. Check the preceding row
        // even when the page starts between the two records of a transaction.
        let paired = kind == "action_resolved"
            && payload["intent"] == "AI World · личный шаг сервиса №148"
            && c.query_row(
                "SELECT EXISTS(SELECT 1 FROM events WHERE seq=?1-1 AND t=?2
                 AND kind='composer_v1'
                 AND json_extract(payload,'$.record.request.intent.kind')='run')",
                params![seq, t],
                |r| r.get::<_, bool>(0),
            ).map_err(|e| e.to_string())?;
        let private = kind == "composer_v1" || payload["type"] == "composer_v1" || paired;
        let subject = if private {
            payload = json!({"type":"composer_v1"});
            None
        } else { subject };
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
}

#[cfg(test)]
#[test]
fn composer_receipts_and_the_native_result_are_not_public() {
    let f = tempfile::NamedTempFile::new().unwrap();
    let db = rusqlite::Connection::open(f.path()).unwrap();
    db.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT);").unwrap();
    let page = [
        ("composer_v1", json!({"type":"composer_v1","record":{"request":{"intent":{"kind":"run"}},"private":1}})),
        ("action_resolved", json!({"type":"action_resolved","intent":"AI World · личный шаг сервиса №148","actions":[{"private":2}]})),
        ("action_resolved", json!({"type":"action_resolved","intent":"ordinary"})),
        ("action_resolved", json!({"type":"action_resolved","intent":"AI World · личный шаг сервиса №148"})),
    ];
    for (kind, payload) in page {
        db.execute("INSERT INTO events(t,kind,subject,payload) VALUES (100,?1,12,?2)", params![kind, payload.to_string()]).unwrap();
    }
    let (rows, last) = events_after(f.path(), 0, 12).unwrap();
    assert_eq!(last, 4);
    let (split, _) = events_after(f.path(), 1, 1).unwrap();
    assert_eq!(split[0], rows[1]);
    assert_eq!(rows[3]["subject"], 12);
    assert_eq!(rows[3]["payload"]["type"], "action_resolved");
    for r in &rows[..2] {
        assert!(r["subject"].is_null());
        assert_eq!(r["payload"], json!({"type":"composer_v1"}));
    }
    assert_eq!(rows[2]["subject"], 12);
    assert_eq!(rows[2]["payload"]["intent"], "ordinary");
}
