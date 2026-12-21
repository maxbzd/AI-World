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
        let subject = public_subject(subject, &mut payload);
        public_effects(&mut payload);
        out.push(json!({"seq": seq, "t": t, "date": format_time(t), "kind": kind, "subject": subject, "payload": payload}));
        last = seq;
    }
    Ok((out, last))
}

// An observer sees no actor, group, ballot choice, member discussion or supplied intent.
fn public_subject(subject: Option<i64>, payload: &mut Value) -> Option<i64> {
    let charter = payload["actions"].as_array().is_some_and(|actions| actions.iter().any(|a|
        a["primitive"]["op"] == "charter" && a["primitive"]["kind"] == "society"));
    if payload["type"] == "reflected" && payload["internal_club"] == true {
        *payload = json!({"type":"reflected"});
        return None;
    }
    if charter {
        *payload = json!({"type":"action_resolved","intent":"Внутреннее дело игрового клуба","actions":[]});
        None
    } else { subject }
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
    fn club_ballot_hides_member_and_free_text_from_public_feed() {
        let mut payload = json!({"id":42,"intent":"private1","actions":[{"primitive":{"kind":"society","op":"charter","group":17,"change":{"step":"cast","choice":"no"}},"note":"private2"}]});
        assert_eq!(public_subject(Some(42),&mut payload),None);
        assert!(payload["actions"].as_array().unwrap().is_empty());
        for secret in ["private1","private2","42","17","cast"] { assert!(!payload.to_string().contains(secret)); }
    }

    #[test]
    fn only_structurally_private_reflections_hide_the_identity_and_thought() {
        let mut private=json!({"type":"reflected","id":2,"thought":"same words","internal_club":true});
        assert_eq!(public_subject(Some(2),&mut private),None);
        assert_eq!(private,json!({"type":"reflected"}));
        let mut ordinary=json!({"type":"reflected","id":2,"thought":"same words"});
        assert_eq!(public_subject(Some(2),&mut ordinary),Some(2));
        assert_eq!(ordinary["thought"],"same words");
    }

    #[test]
    fn public_page_redacts_private_sqlite_rows_but_preserves_cursor_and_unrelated_subject() {
        let dir = tempfile::tempdir().unwrap();
        let db = dir.path().join("synthetic-world.db");
        let c = Connection::open(&db).unwrap();
        c.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT)").unwrap();
        for (seq, change) in [(1,json!({"step":"discuss","proposal":5,"text":"private-discussion"})),
                              (2,json!({"step":"cast","proposal":5,"choice":"no"}))] {
            let data=json!({"type":"action_resolved","id":42,"intent":"private-intent","actions":[{"primitive":{"kind":"society","op":"charter","group":17,"change":change},"note":"private-note"}]});
            c.execute("INSERT INTO events VALUES(?,0,'action_resolved',42,?)",params![seq,data.to_string()]).unwrap();
        }
        let ordinary=json!({"type":"effects","id":7,"effects":[]});
        c.execute("INSERT INTO events VALUES(3,0,'effects',7,?)",[ordinary.to_string()]).unwrap();
        drop(c);
        let (page,cursor)=events_after(&db,0,2).unwrap();
        assert_eq!((page.len(),cursor),(2,2));
        for event in page {
            assert!(event["subject"].is_null());
            assert_eq!(event["payload"],json!({"type":"action_resolved","intent":"Внутреннее дело игрового клуба","actions":[]}));
        }
        let (remaining,end)=events_after(&db,cursor,2).unwrap();
        assert_eq!((remaining.len(),end),(1,3));
        assert_eq!(remaining[0]["subject"],7);
        assert_eq!(remaining[0]["payload"],ordinary);
    }

    #[test]
    fn replay_only_research_values_are_absent_from_public_events() {
        let mut payload = json!({"actions":[{"effects":[
            [1,{"type":"cash","amount":-2000}],
            [1,{"type":"discovery","event":{"change":{"registered":{"sound":true}}}}]
        ]}], "effects":[[2,{"type":"discovery","event":{"change":{"reviewed":{"result":"supports"}}}}]]});
        assert_eq!(public_subject(Some(7), &mut payload), Some(7));
        public_effects(&mut payload);
        assert_eq!(payload["actions"][0]["effects"][0][1]["amount"],-2000);
        assert_eq!(payload["actions"][0]["effects"][1][1],json!({"type":"discovery"}));
        assert_eq!(payload["effects"][0][1],json!({"type":"discovery"}));
    }
}
