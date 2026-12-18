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
        if kind == "licensing170" || payload.get("type").and_then(Value::as_str) == Some("licensing170") {
            // Keep the cursor advancing; never forward an owner-only receipt, even if its SQL header is inconsistent.
            out.push(json!({"seq":seq,"t":t,"date":format_time(t),"kind":"private_record","subject":null,"payload":{"type":"private_record"}}));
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
        if kind == "licensing170" || payload.get("type").and_then(Value::as_str) == Some("licensing170") {
            // Keep the cursor advancing; never forward an owner-only receipt, even if its SQL header is inconsistent.
            out.push(json!({"seq":seq,"t":t,"date":format_time(t),"kind":"private_record","subject":null,"payload":{"type":"private_record"}}));
            last = seq;
            continue;
        }
        public_effects(&mut payload);
        assert_eq!(payload["actions"][0]["effects"][0][1]["amount"],-2000);
        assert_eq!(payload["actions"][0]["effects"][1][1],json!({"type":"discovery"}));
        assert_eq!(payload["effects"][0][1],json!({"type":"discovery"}));
    }
}

#[cfg(test)]
mod licensing_privacy {
    use super::*;
    #[test]
    fn private_terms_are_absent_even_with_mismatched_header_and_cursor_advances() {
        let filename=format!("r6-private-170-{}-{}.db",std::process::id(),std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos());
        let path=std::env::temp_dir().join(filename);
        let db=Connection::open(&path).unwrap();
        db.execute_batch("create table events(seq integer primary key,t integer,kind text,subject integer,payload text)").unwrap();
        for (seq,k,ty) in [(1,"licensing170","licensing170"),(2,"licensing170","effects"),(3,"effects","licensing170")]{
            db.execute("insert into events values(?1,0,?2,99,?3)",params![seq,k,json!({"type":ty,"key":"PRIVATE170","share":12345}).to_string()]).unwrap();
        }
        drop(db);
        for n in 0..3{
            let (page,cursor)=events_after(&path,n,1).unwrap();assert_eq!(cursor,n+1);assert_eq!(page.len(),1);
            assert_eq!(page[0]["payload"],json!({"type":"private_record"}));assert_eq!(page[0]["subject"],Value::Null);
            assert!(!page[0].to_string().contains("PRIVATE170"));
        }
        let (empty,cursor)=events_after(&path,3,10).unwrap();assert!(empty.is_empty());assert_eq!(cursor,3);
        std::fs::remove_file(path).unwrap();
    }
}
