//! No directory in the base build. №107 may replace this seam with the
//! tested adapter from lab/internet-2027/101-browser/resolver100.rs only
//! together with the versioned №100 API. Never guess a public destination.
use aiworld_core::sim::Sim;
use serde_json::{Value, json};

pub(super) fn resolve(_: &Sim, _: &str, _: Value) -> Value {
    json!({"state":"unsupported"})
}
