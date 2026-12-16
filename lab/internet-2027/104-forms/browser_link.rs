//! Joint mount after #101's resolver, not a public endpoint or a write token.
use aiworld_core::{
    addresses::{Kind, Link},
    builder::{Access, PageRef},
    forms::EditionPin,
    sim::Sim,
};
use serde_json::{Value, json};

pub(crate) fn from_resolved(sim: &Sim, world: &str, result: &Value) -> Option<Value> {
    if !super::builder::enabled() || !super::forms::enabled() || result["state"] != "open" {
        return None;
    }
    let link: Link = serde_json::from_value(result.get("link")?.clone()).ok()?;
    let d = link.destination;
    if link.world_id != world || d.world_id != world || d.kind != Kind::Page {
        return None;
    }
    let site = d.site_id?;
    let key = PageRef {
        world_id: world.to_owned(),
        site_id: site,
        page_id: d.id,
        version: Some(d.version),
    };
    let page = sim
        .read_builder(
            Access::Enabled {
                world_id: world,
                actor: None,
            },
            |dir| dir.open(&key),
        )
        .ok()??;
    // Forms carry an owner on their public card/confirmation. A readable
    // but anonymous edition does not consent to that disclosure.
    page.page.owner_id?;
    let pin = EditionPin {
        world_id: world,
        site_id: site,
        page_id: d.id,
        version: d.version,
        published_seq: page.published_seq,
    };
    let forms = sim.forms_linked_to(&pin).ok()?;
    (!forms.is_empty()).then(|| json!({"source":pin,"forms":forms}))
}
