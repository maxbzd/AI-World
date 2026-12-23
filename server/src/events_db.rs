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
            // Provenance minute pointers and recipe-user attribution are internal
            // replay evidence. Leave the ordinary action and its real costs.
            if let Some(obj)=action.as_object_mut() {
                let receipt = obj.remove("innovation");
                let mut used = receipt.as_ref().and_then(|r| r.get("op"))
                    .and_then(Value::as_str) == Some("use");
                if let Some(primitive) = obj.get("primitive")
                    && primitive.get("kind").and_then(Value::as_str) == Some("local_method")
                {
                    let operation = &primitive["action"];
                    let projected = match operation["op"].as_str() {
                        Some("use") => {
                            used = true;
                            let choice = &operation["choice"];
                            json!({"kind":"leisure", "activity":choice["activity"],
                                "subject":choice["subject"], "who":choice["who"], "text":choice["text"]})
                        }
                        Some("build" | "steward") =>
                            json!({"kind":"improvise", "wish":obj.get("note")}),
                        _ => json!({"kind":"noop"}),
                    };
                    obj.insert("primitive".into(), projected);
                }
                if used {
                    obj.insert("note".into(), json!("Местная учебная методика"));
                }
            }
            redact(action);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn local_method_evidence_is_private_to_replay() {
        let mut data=json!({"actions":[{"innovation":{"op":"build","proof":[3,4,5]}},
            {"innovation":{"op":"use","owner":17},"note":"Местная методика №17","minutes":45}]});
        public_effects(&mut data);
        assert!(data["actions"][0].get("innovation").is_none());
        assert!(data["actions"][1].get("innovation").is_none());
        assert!(!data["actions"][1]["note"].as_str().unwrap().contains("17"));
        assert_eq!(data["actions"][1]["minutes"],45);
    }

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
