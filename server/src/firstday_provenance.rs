//! Optional save provenance. Ordinary and older saves have no key; do not infer it from a name.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use aiworld_core::sim::Sim;

pub const KEY: &str = "firstday.v1";
/// Version 1 creates exactly this many founders, with initial IDs 1..=START_RESIDENTS.
pub const START_RESIDENTS: u32 = 12;
pub const MAX_SEED: u64 = 9_007_199_254_740_991;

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

impl Origin {
    /// Validate the immutable starting contract, not a resident's current job, age,
    /// hobbies or the world's current catalog. Those are free to evolve normally.
    pub fn parse(raw: &str) -> Result<Self> {
        let o: Self = serde_json::from_str(raw)?;
        ensure!(o.version == 1 && !o.natural_sample && o.seed <= MAX_SEED
            && (1..=START_RESIDENTS).contains(&o.focus), "Unsupported demonstration provenance");
        match o.kind {
            Start::Worker | Start::Service => ensure!(
                o.initial_catalog == "base" && o.demonstration_ids.as_slice() == [o.focus],
                "Inconsistent demonstration founder or catalog"
            ),
            Start::FromZero => ensure!(
                o.initial_catalog == "empty" && o.demonstration_ids.is_empty(),
                "Inconsistent from-zero provenance"
            ),
        }
        Ok(o)
    }
}

pub fn from_sim(sim: &Sim) -> Result<Option<Origin>> {
    let Some(raw) = sim.store.meta_get(KEY)? else { return Ok(None); };
    let o = Origin::parse(&raw)?;
    // The original seed is intentionally not compared with the active seed:
    // reseeded copies preserve provenance. Death also preserves the original resident.
    ensure!(sim.world.residents.contains_key(&o.focus), "Missing demonstration focus");
    Ok(Some(o))
}
