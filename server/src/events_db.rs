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
    let mut c = open(db).map_err(|e| e.to_string())?;
    let tx = c.transaction().map_err(|e| e.to_string())?;
    let head: i64 = tx.query_row("SELECT COALESCE(MAX(seq),0) FROM events",[],|r|r.get(0)).map_err(|e| e.to_string())?;
    let mut st = tx
        .prepare("SELECT seq, t, kind, subject, payload FROM events WHERE seq > ?1 AND kind != 'appstores_v1'
            AND CASE WHEN json_valid(payload) THEN COALESCE(json_extract(payload,'$.type'),'') != 'appstores_v1' ELSE 1 END
            ORDER BY seq LIMIT ?2")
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
    // LIMIT counts visible entries. If fewer existed in this read snapshot,
    // skip its hidden tail, otherwise preserve the cursor of the last visible row.
    if (out.len() as i64) < limit { last=last.max(head); }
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
    fn catalog_commands_skip_even_disguised_payloads_and_advance_cursor() {
        let f=std::env::temp_dir().join(format!("r6-appstores-feed-{}.sqlite",std::process::id()));
        let c=Connection::open(&f).unwrap();
        c.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT);").unwrap();
        for (seq,kind,body) in [(1,"appstores_v1",r#"{"type":"appstores_v1","secret":"private"}"#),(2,"god",r#"{"type":"appstores_v1","device":"private"}"#),(3,"appstores_v1",r#"{"type":"god","secret":"private"}"#),(4,"quotes",r#"{"type":"quotes"}"#)] {
            c.execute("INSERT INTO events VALUES (?1,0,?2,9,?3)",params![seq,kind,body]).unwrap();
        }
        drop(c);
        let (rows,next)=events_after(&f,0,1).unwrap();assert_eq!((rows.len(),next),(1,4));
        assert!(!rows[0].to_string().contains("private"));
        let c=Connection::open(&f).unwrap();
        for seq in 5..=155 { c.execute("INSERT INTO events VALUES (?1,0,'appstores_v1',NULL,?2)",params![seq,r#"{"type":"appstores_v1"}"#]).unwrap(); }
        c.execute("INSERT INTO events VALUES (156,0,'quotes',NULL,?1)",[r#"{"type":"quotes"}"#]).unwrap();
        c.execute("INSERT INTO events VALUES (157,0,'appstores_v1',NULL,?1)",[r#"{"type":"appstores_v1"}"#]).unwrap();
        drop(c);
        let (rows,next)=events_after(&f,4,10).unwrap();assert_eq!(rows.len(),1);assert_eq!(rows[0]["seq"],156);assert_eq!(next,157);
        let (rows,next)=events_after(&f,next,10).unwrap();assert!(rows.is_empty());assert_eq!(next,157);
        std::fs::remove_file(f).unwrap();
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
