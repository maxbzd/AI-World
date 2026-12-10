//! The event log is the source of truth. World state is a fold over these events.

use crate::model::*;
use crate::time::SimTime;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Event {
    WorldCreated { seed: u64, residents: u32, pack: String, pack_hash: u64, start: SimTime },
    Born {
        id: ResidentId,
        name: String,
        sex: Sex,
        born: SimTime,
        traits: Traits,
        body: Body,
        skill: f32,
        district: String,
        profession: Option<String>,
        /// Gross monthly wage in base-year (2019) kopiykas.
        wage_minor: i64,
        cash_minor: i64,
        owns_home: bool,
        lifestyle: Tier,
    },
    Reflected { id: ResidentId, reason: WakeReason, thought: String, intents: Vec<String> },
    ActionResolved { id: ResidentId, intent: String, actions: Vec<ResolvedAction> },
    Payday { id: ResidentId, amount_minor: i64 },
    LivingCosts { id: ResidentId, amount_minor: i64, housing_minor: i64, food_minor: i64, provenance: Provenance },
    Effects { id: ResidentId, cause: String, effects: Vec<(ResidentId, Delta)> },
    Distress { id: ResidentId },
    Died { id: ResidentId, cause: String },
    Reseeded { seed: u64 },
}

impl Event {
    pub fn kind(&self) -> &'static str {
        match self {
            Event::WorldCreated { .. } => "world_created",
            Event::Born { .. } => "born",
            Event::Reflected { .. } => "reflected",
            Event::ActionResolved { .. } => "action_resolved",
            Event::Payday { .. } => "payday",
            Event::LivingCosts { .. } => "living_costs",
            Event::Effects { .. } => "effects",
            Event::Distress { .. } => "distress",
            Event::Died { .. } => "died",
            Event::Reseeded { .. } => "reseeded",
        }
    }

    pub fn subject(&self) -> Option<ResidentId> {
        match self {
            Event::Born { id, .. }
            | Event::Reflected { id, .. }
            | Event::ActionResolved { id, .. }
            | Event::Payday { id, .. }
            | Event::LivingCosts { id, .. }
            | Event::Effects { id, .. }
            | Event::Distress { id }
            | Event::Died { id, .. } => Some(*id),
            Event::WorldCreated { .. } | Event::Reseeded { .. } => None,
        }
    }
}
