//! Read-only adapter for №100, in the temporary joint build only.
use aiworld_core::{
    addresses::{Access, Link, ObjectRef},
    sim::Sim,
};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
enum Query {
    Lookup {
        address: String,
        source: Option<ObjectRef>,
    },
    Follow {
        link: Link,
    },
}

pub(super) fn resolve(sim: &Sim, scope: &str, raw: Value) -> Value {
    let Ok(request) = serde_json::from_value::<Query>(raw) else {
        return json!({"state":"invalid"});
    };
    let access = Access::Enabled {
        world_id: scope,
        actor: None,
    };
    match sim.read_addresses(access, |dir| match request {
        Query::Lookup { address, source } => dir.lookup(&address, source),
        Query::Follow { link } => dir.follow(&link),
    }) {
        Ok(resolution) => json!(resolution),
        Err(_) => json!({"state":"unavailable"}),
    }
}
