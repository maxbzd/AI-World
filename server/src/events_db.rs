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
        let payload: Value = serde_json::from_str(&payload).map_err(|e| format!("corrupt payload at seq {seq}: {e}"))?;
        out.push(json!({"seq": seq, "t": t, "date": format_time(t), "kind": kind, "subject": subject, "payload": payload}));
        last = seq;
    }
    Ok((out, last))
}
