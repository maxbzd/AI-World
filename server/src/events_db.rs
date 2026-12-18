//! Read-only access to the event table through its own SQLite connection (WAL allows reading
//! while the sim thread writes).

use crate::adapter::format_time;
use rusqlite::{Connection, OpenFlags};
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
    if limit <= 0 { return Ok((Vec::new(),after)); }
    let c = open(db).map_err(|e| e.to_string())?;
    let mut st = c
        .prepare("SELECT seq, t, kind, subject, payload FROM events WHERE seq > ?1 ORDER BY seq")
        .map_err(|e| e.to_string())?;
    let rows = st
        .query_map([after], |r| {
            Ok((r.get::<_, i64>(0)?, r.get::<_, i64>(1)?, r.get::<_, String>(2)?, r.get::<_, Option<i64>>(3)?, r.get::<_, String>(4)?))
        })
        .map_err(|e| e.to_string())?;
    let mut out = Vec::new();
    let mut last = after;
    for row in rows {
        let (seq, t, kind, subject, payload) = row.map_err(|e| e.to_string())?;
        let mut payload: Value = serde_json::from_str(&payload).map_err(|e| format!("corrupt payload at seq {seq}: {e}"))?;
        // Filter the entire envelope before counting a public page; never disclose the actor or time of private practice.
        if !public_effects(&mut payload) { continue; }
        out.push(json!({"seq": seq, "t": t, "date": format_time(t), "kind": kind, "subject": subject, "payload": payload}));
        last = seq;
        if out.len() as i64 >= limit { break; }
    }
    Ok((out, last))
}

// The SQLite log is trusted replay input. The public event feed can show
// an action and its costs, but never the hidden truth or individual verdict.
fn public_effects(payload: &mut Value) -> bool {
    if payload.get("intent").and_then(Value::as_str)==Some("Практикум №173") ||
       payload.get("cause").and_then(Value::as_str).is_some_and(|v|v.starts_with("learning173/v1:")) {
        *payload=json!({"private":true});
        return false;
    }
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
    true
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn learning173_redacts_both_native_action_and_bound_receipt() {
        for mut payload in [json!({"intent":"Практикум №173","actions":[{"note":"private draft"}]}),
            json!({"cause":"learning173/v1:{private course receipt}","effects":[]})] {
            public_effects(&mut payload);
            assert_eq!(payload,json!({"private":true}));
        }
        let mut ordinary=json!({"intent":"Иной практикум","actions":[]});let original=ordinary.clone();
        public_effects(&mut ordinary);assert_eq!(ordinary,original);
    }

    #[test]
    fn private_minutes_and_actors_never_fill_or_starve_the_public_page() {
        let db=std::env::temp_dir().join(format!("learning173-private-feed-{}.db",std::process::id()));
        assert!(!db.exists());let mut c=Connection::open(&db).unwrap();
        c.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY, t INTEGER, kind TEXT, subject INTEGER, payload TEXT)").unwrap();
        let tx=c.transaction().unwrap();
        let add=|seq:i64,id:i64,payload:Value|{tx.execute("INSERT INTO events VALUES(?1,?2,'effects',?3,?4)",rusqlite::params![seq,seq*17,id,payload.to_string()]).unwrap();};
        add(1,1,json!({"cause":"visible-1"}));
        for i in 2..=1218 {add(i,75,if i%2==0 {json!({"cause":"learning173/v1:private"})} else {json!({"intent":"Практикум №173"})})}
        add(1219,3,json!({"cause":"visible-2"}));tx.commit().unwrap();drop(c);
        let (one,last)=events_after(&db,0,1).unwrap();assert_eq!((one.len(),last),(1,1));
        let (two,last)=events_after(&db,last,1).unwrap();assert_eq!((two.len(),last),(1,1219));
        assert_eq!(two[0]["subject"],3);let (both,_)=events_after(&db,0,2).unwrap();assert_eq!(both.len(),2);
        assert_eq!(events_after(&db,last,10).unwrap(),(Vec::new(),1219));assert_eq!(events_after(&db,1,0).unwrap(),(Vec::new(),1));std::fs::remove_file(db).unwrap();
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
