use crate::model::{BusinessId, ResidentId};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub type Id = u64;
pub const FIRST: Id = 1_000_000;
pub(super) const MAX: Id = (1 << 53) - 1;
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(rename_all = "snake_case")]
pub enum Feature {
    ShortText,
    Booking,
    Budget,
}
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Audience {
    Public,
    City,
    Invite,
}
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Prototype,
    Live,
    Paused,
    Closed,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Rules {
    pub audience: Audience,
    pub capabilities: BTreeSet<Feature>,
    /// No expiry when null. Only for text.
    pub lifetime_minutes: Option<u32>,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Spec {
    pub name: String,
    pub purpose: String,
    pub rules: Rules,
    pub business_id: Option<BusinessId>,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(
    deny_unknown_fields,
    tag = "kind",
    content = "payload",
    rename_all = "snake_case"
)]
pub enum Command {
    /// Record a decision to defer a repeated need, not a failed user action.
    Defer {
        need: Feature,
    },
    Found(Spec),
    Invite {
        resident: ResidentId,
        team: bool,
    },
    Join,
    Decline,
    Leave,
    Revoke {
        resident: ResidentId,
    },
    Contribute,
    Release,
    Update(Rules),
    Pause,
    Resume,
    Close,
    Transfer {
        resident: ResidentId,
    },
    AcceptOwnership,
    Write {
        text: String,
        parent_id: Option<Id>,
    },
    Read {
        entry: Id,
    },
    Offer {
        at_minute: i64,
    },
    Book {
        slot: Id,
    },
    /// A private safe-to-spend calculator. No money is moved.
    Reserve {
        reserve_minor: i64,
    },
}
impl Command {
    pub fn feature(&self) -> Option<Feature> {
        use Command::*;
        match self {
            Write { .. } | Read { .. } => Some(Feature::ShortText),
            Offer { .. } | Book { .. } => Some(Feature::Booking),
            Reserve { .. } => Some(Feature::Budget),
            _ => None,
        }
    }
    pub fn usage(&self) -> bool {
        self.feature().is_some()
    }
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub expected_revision: Id,
    /// A resident uses the product as themself. No implicit social account.
    pub actor_account_id: Option<Id>,
    pub target_kind: String,
    pub target_id: Id,
    #[serde(flatten)]
    pub command: Command,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: Option<String>,
    pub event_ids: Vec<Id>,
    pub revision: Id,
    pub cost_minutes: u32,
    pub amount_minor: i64,
}
/// Confidential event; only the projection is an API response.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub(super) actor: ResidentId,
    pub(super) request: Request,
    pub(super) cost_minutes: u32,
    pub(super) amount_minor: i64,
    /// References to prior facts used to consider starting a project. No inference of causation.
    pub(super) observations: Vec<Id>,
    pub(super) alternatives: Vec<Id>,
}
impl Record {
    pub fn actor(&self) -> ResidentId {
        self.actor
    }
    pub fn request(&self) -> &Request {
        &self.request
    }
    pub fn receipt(&self) -> Receipt {
        let rev = self.request.expected_revision + 1;
        Receipt {
            accepted: true,
            reason: None,
            event_ids: vec![rev],
            revision: rev,
            cost_minutes: self.cost_minutes,
            amount_minor: self.amount_minor,
        }
    }
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Edition {
    pub version: u32,
    pub at_minute: i64,
    pub rules: Rules,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Card {
    pub app_id: Id,
    pub service_key: String,
    pub name: String,
    pub purpose: String,
    pub city: String,
    pub owner_kind: &'static str,
    pub owner_id: u32,
    pub founder: ResidentId,
    pub work_id: u32,
    pub status: Status,
    pub version: u32,
    pub capabilities: BTreeSet<Feature>,
    pub rules: Rules,
    pub releases: Vec<Edition>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub active_7d: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub active_30d: Option<usize>,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Note {
    pub entry: Id,
    pub author: ResidentId,
    pub created_minute: i64,
    pub text: String,
    pub parent_id: Option<Id>,
    pub expires_minute: Option<i64>,
    pub visibility: &'static str,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Slot {
    pub slot: Id,
    pub host: ResidentId,
    pub at_minute: i64,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Balance {
    pub reserve_minor: i64,
    pub free_minor: i64,
    pub at_minute: i64,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct View {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub access: Option<Access>,
    pub card: Card,
    pub notes: Vec<Note>,
    pub slots: Vec<Slot>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub balance: Option<Balance>,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Access {
    pub member: bool,
    pub partner: bool,
    pub invited: bool,
    pub invited_to_team: bool,
    pub successor: bool,
    pub ready_for_testing: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub last_read: Option<Id>,
}
/// Manual: only trusted commands. Parallel: may build beside an incumbent.
/// Reuse: try a compatible alternative first. All three are explicitly opt-in.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Policy {
    Manual,
    Parallel,
    Reuse,
}
