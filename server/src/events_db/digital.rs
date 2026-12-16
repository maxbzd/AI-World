//! The public HTTP/WS stream is not an authenticated receipt reader.
//! A native transfer repeats its parties/amount outside the digital delta,
//! so removing just the delta (or its record) would still leak information.
use serde_json::Value;

pub(super) fn concealed(payload: &Value) -> bool {
    fn tagged(row: &Value) -> bool {
        row.get("effects")
            .and_then(Value::as_array)
            .is_some_and(|effects| {
                effects.iter().any(|pair| {
                    pair.get(1)
                        .and_then(|change| change.get("type"))
                        .and_then(Value::as_str)
                        == Some("digital")
                })
            })
    }
    tagged(payload)
        || payload
            .get("actions")
            .and_then(Value::as_array)
            .is_some_and(|actions| actions.iter().any(tagged))
}

#[cfg(test)]
mod tests {
    use super::super::events_after;
    use aiworld_core::{
        history::digital::{Action, Admission, AppRef, Command, Kind, Payload, TargetKind},
        mind::{Brain, CacheMode},
        mock::MockMind,
        pack::Pack,
        sim::Sim,
    };
    use serde_json::json;
    use std::path::Path;

    #[test]
    fn private_receipts_in_real_rows_cannot_leak_or_stop_a_page() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("world.db");
        let pack =
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
                .unwrap();
        let mut s = Sim::create(
            &path,
            pack,
            93003,
            12,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
        .unwrap();
        let host = Admission {
            active_world: "w93-secret",
            actor: 1,
            app_id: 5,
            version: 1,
            allowed: true,
            free_minutes: 60,
        };
        let start = s.world.journal_revision;
        for (kind, payload) in [
            (Kind::Install, Payload::Install { installed: true }),
            (Kind::Permission, Payload::Permission { allowed: true }),
            (
                Kind::Action,
                Payload::Action {
                    action: Action::Transfer {
                        to: 2,
                        amount_minor: 12345,
                    },
                },
            ),
        ] {
            let c = Command {
                world_id: host.active_world.into(),
                actor: 1,
                request_id: format!("secret-{}", s.world.journal_revision),
                expected_revision: s.world.journal_revision,
                expected_minute: s.world.now.0,
                kind,
                payload,
                target: AppRef {
                    world_id: host.active_world.into(),
                    kind: TargetKind::App,
                    id: 5,
                    version: 1,
                },
            };
            assert!(s.confirm_digital(&host, c).unwrap().accepted);
        }
        let (rows, end) = events_after(&path, start - 1, 2).unwrap();
        assert_eq!(rows[0]["kind"], "born");
        assert_eq!(end, start + 1);
        let (next, last) = events_after(&path, end, 2).unwrap();
        assert_eq!(last, start + 3);
        assert_eq!(next.len(), 2);
        for row in rows[1..].iter().chain(&next) {
            assert_eq!(row["kind"], "private");
            assert!(row["subject"].is_null());
            assert_eq!(row["payload"], json!({"type":"private"}));
            assert!(!row.to_string().contains("secret"));
        }
        let evidence = s
            .digital_evidence(host.active_world, 1, &format!("secret-{}", start + 2))
            .unwrap()
            .unwrap();
        assert_eq!(evidence.seq, last);
        assert_eq!(evidence.result.amount_minor, 12345);
    }
}
