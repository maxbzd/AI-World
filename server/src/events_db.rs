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
            if let Some(fields) = action.as_object_mut() {
                fields.remove("trend"); // Viewer-scoped lineage only through Sim::trend_view.
            }
            redact(action);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn trend_receipt_is_not_public_event_metadata() {
        let mut p = json!({"actions":[{"minutes":19,"trend":{"request":{"request_id":"secret"}}}]});
        public_effects(&mut p);
        assert_eq!(p, json!({"actions":[{"minutes":19}]}));
    }

    #[test]
    fn trend_page_keeps_the_post_and_minutes_but_not_the_receipt() {
        use aiworld_core::{
            mind::{Brain, CacheMode}, mock::MockMind, pack::Pack, sim::Sim, social::trends::*,
        };
        let data = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        let folder = tempfile::tempdir().unwrap();
        let path = folder.path().join("world.db");
        let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
        let mut sim = Sim::create(&path, Pack::load(&data).unwrap(), 130201, 3, brain).unwrap();
        let host = Admission {
            view: Access { active_world: "public-case", can_show: &|_| true },
            actor: 1, free_minutes: 75, read_minutes: 0, approves: &|_| true,
        };
        let c = Command {
            request: Request {
                request_id: "receipt-130".into(), read_event: None, actor: 1,
                world_id: host.view.active_world.into(), expected_minute: sim.world.now.0,
                expected_revision: sim.world.trends.revision(), origin: Origin::Independent,
                channel: Channel { app_id: 1, account_id: 101, service_key: "choir".into() },
            },
            title: "Партия хора".into(), text: "Поём втроём".into(),
        };
        let receipt = sim.publish_trend(&host, c).unwrap();
        assert!(receipt.accepted);
        let seq = receipt.revision;
        let (page, last) = events_after(&path, seq - 1, 1).unwrap();
        assert_eq!((page.len(), last), (1, seq));
        let raw: String = open(&path).unwrap().query_row(
            "SELECT payload FROM events WHERE seq=?1", [seq], |row| row.get(0)
        ).unwrap();
        let mut expected: Value = serde_json::from_str(&raw).unwrap();
        let action = expected["actions"][0].as_object_mut().unwrap();
        let private = action.remove("trend").unwrap();
        assert_eq!(private["request"]["request_id"], "receipt-130");
        assert_eq!(action["minutes"], receipt.cost_minutes);
        assert_eq!(action["primitive"]["text"], "Поём втроём");
        assert_eq!(page[0]["payload"], expected);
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
