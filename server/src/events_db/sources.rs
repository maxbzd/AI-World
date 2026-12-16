//! Hide the entire event, not just the marker: even the subject can
//! otherwise disclose which resident read or acted on a particular story.
use serde_json::Value;

pub(super) fn private(payload: &Value) -> bool {
    fn has_marker(row: &Value) -> bool {
        row["effects"]
            .as_array()
            .is_some_and(|deltas| deltas.iter().any(|d| d[1]["type"] == "source_receipt"))
    }
    has_marker(payload)
        || payload["actions"]
            .as_array()
            .is_some_and(|a| a.iter().any(has_marker))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn only_receipts_are_concealed() {
        let receipt = json!([7,{"type":"source_receipt","record":{"claim":888}}]);
        assert!(private(&json!({"effects":[receipt]})));
        assert!(private(
            &json!({"actions":[{"effects":[[7,{"type":"follow","target":1}],receipt]}]})
        ));
        assert!(!private(
            &json!({"actions":[{"effects":[[7,{"type":"post","text":"source_receipt"}]]}]})
        ));
    }
}

#[cfg(test)]
mod live {
    use super::super::events_after;
    use aiworld_core::{
        mind::{Brain, CacheMode},
        mock::MockMind,
        model::Primitive,
        pack::Pack,
        sim::Sim,
        sources::{Access, Admission, Command, Operation, Origin},
    };
    use serde_json::json;
    use std::path::Path;

    #[test]
    fn readers_do_not_escape_in_public_http_ws_rows() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("world.db");
        let pack =
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
                .unwrap();
        let mut s = Sim::create(
            &path,
            pack,
            112202,
            32,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
        .unwrap();
        let rev = s.world.sources.revision();
        let world = "sim-112-secret";
        let a = s
            .act_now(
                1,
                "Игра",
                vec![Primitive::Post {
                    text: "Симуляция: попробуйте эту мастерскую.".into(),
                    topic: "кружок".into(),
                }],
                s.world.now,
            )
            .unwrap();
        assert!(a[0].ok);
        s.run_until(s.world.now.plus_minutes(a[0].minutes)).unwrap();
        let target = s.own_publication(world, 1, s.world.post_count).unwrap();
        for (actor, payload) in [
            (
                1,
                Operation::Attribute {
                    origin: Origin::Primary {
                        subject: 20,
                        supports: true,
                    },
                },
            ),
            (2, Operation::Read),
            (2, Operation::Decide),
        ] {
            let seq = s.world.sources.revision();
            let c = Command {
                actor,
                payload,
                target: target.clone(),
                world_id: world.into(),
                expected_minute: s.world.now.0,
                expected_revision: seq,
                request_id: format!("r:{seq}"),
            };
            let host = Admission {
                viewer: Access {
                    active_world: world,
                    actor,
                    public: &|_| true,
                },
                approves: &|_| true,
                free_minutes: 10,
            };
            let a = s.confirm_source(&host, c).unwrap();
            assert!(a.accepted);
            s.run_until(s.world.now.plus_minutes(a.cost_minutes))
                .unwrap();
        }
        assert!(s.world.residents[&2].following.contains(&20));
        let (one, last) = events_after(&path, rev, 2).unwrap();
        assert_eq!(one[0]["kind"], "action_resolved");
        assert_eq!(last, rev + 2);
        let (two, end) = events_after(&path, last, 2).unwrap();
        assert_eq!(end, rev + 4);
        assert_eq!(two.len(), 2);
        for row in one.iter().skip(1).chain(&two) {
            assert_eq!(row["kind"], "private");
            assert!(row["subject"].is_null());
            assert_eq!(row["payload"], json!({"type":"private"}));
            assert!(!row.to_string().contains(world));
        }
    }
}
