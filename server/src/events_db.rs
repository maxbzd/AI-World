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
    // Even a once-public question can be closed. No original text, voter,
    // invitation or verdict in the observer feed. Resolve under current ACL.
    if payload.get("type").and_then(Value::as_str) == Some("forum") {
        *payload = json!({"type":"forum"});
        return;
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
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn forum_feed_never_embeds_private_records() {
        let mut payload = json!({"type":"forum","record":{"text":"закрыто","actor":5}});
        public_effects(&mut payload);
        assert_eq!(payload, json!({"type":"forum"}));
    }

    #[test]
    fn forum_journal_provenance_remains_private_over_real_event_pages() {
        use aiworld_core::{
            forums::{Action, Request, Rules, Service, Session},
            mind::{Brain, CacheMode},
            mock::MockMind,
            pack::Pack,
            sim::Sim,
        };
        let dir = tempfile::tempdir().unwrap();
        let db = dir.path().join("private.db");
        let load = || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
        let sim = Sim::create(&db, load(), 11901, 32, Brain::new(Box::new(MockMind), CacheMode::Record)).unwrap();
        let actor = sim.world.residents.values().find(|r| r.age(sim.world.now) >= 18).unwrap().id;
        drop(sim);
        let mut forum = Session::open(&db, load(), "server119", true).unwrap();
        let prior = forum.revision();
        let receipt = forum.execute(actor, Request {
            world_id: "server119".into(),
            request_id: "private".into(),
            expected_revision: prior,
            expected_minute: forum.now().0,
            actor,
            payload: Action::Create {
                service: Service::Reddit,
                title: "Не показывать".into(),
                rules: Rules { text: "Только участники".into(), members_only: true, voting: true },
            },
        }).unwrap();
        assert!(receipt.accepted);
        let (page, last) = events_after(&db, prior as i64, 20).unwrap();
        assert_eq!(last as u64, receipt.event_ids[0]);
        assert_eq!(page.len(), 1);
        assert!(page[0]["subject"].is_null());
        assert_eq!(page[0]["payload"], json!({"type":"forum"}));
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
