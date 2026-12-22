//! Optional save provenance. Ordinary and older saves have no key; do not infer it from a name.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use aiworld_core::sim::Sim;
pub const KEY: &str = "firstday.v1";
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all="snake_case")]
pub enum Start { Worker, Service, FromZero }
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct Origin {
    pub version: u8,
    pub kind: Start,
    pub seed: u64,
    pub focus: u32,
    pub demonstration_ids: Vec<u32>,
    pub natural_sample: bool,
    pub initial_catalog: String,
}

pub fn from_sim(sim: &Sim) -> Result<Option<Origin>> {
    let Some(raw) = sim.store.meta_get(KEY)? else { return Ok(None); };
    let o: Origin = serde_json::from_str(&raw)?;
    ensure!(o.version == 1 && !o.natural_sample && o.focus != 0, "Unsupported demonstration provenance");
    Ok(Some(o))
}
