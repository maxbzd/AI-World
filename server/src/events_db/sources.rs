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
