use crate::model::ResidentId;
use serde::{Deserialize, Serialize};

pub type Id = u64;
pub const MAX_ID: Id = (1 << 53) - 1;
pub const FIRST_LOCAL: Id = 1_000_000;

#[derive(Debug, Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(tag = "owner_kind", content = "owner_id", rename_all = "snake_case")]
pub enum Owner {
    Resident(ResidentId),
    Business(u32),
    System,
}
#[derive(Debug, Clone, Copy, Eq, PartialEq, Serialize, Deserialize)]
pub struct Share {
    #[serde(flatten)]
    pub owner: Owner,
    pub bps: u16,
}

#[derive(Debug, Clone, Copy, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Prototype,
    Live,
    Paused,
    Closed,
}

/// The amount is the full outlay; commission is carved out of it, never added twice.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "model", rename_all = "snake_case", deny_unknown_fields)]
pub enum Price {
    Free,
    Subscription {
        amount_minor: i64,
    },
    Commission {
        amount_minor: i64,
        provider: ResidentId,
        rate_bps: u16,
    },
}

#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Edition {
    pub price: Price,
    pub minutes: u8,
    pub reserve_pct: u8,
    pub horizon_days: u8,
    pub note: String,
}

#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
pub struct Release {
    pub version: u32,
    pub at_minute: i64,
    #[serde(flatten)]
    pub edition: Edition,
}

/// Trusted output of the publishing pipeline, not a player-facing command.
#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Offer {
    pub name: String,
    pub city: String,
    pub founder: ResidentId,
    pub work_id: u32,
    pub team: Vec<Share>,
    pub edition: Edition,
}
#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
#[serde(
    tag = "kind",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Command {
    Showcase,
    List(Offer),
    Release(Edition),
    Transfer { team: Vec<Share> },
    SetStatus { status: Status },
    Support,
    Refund { payment: Id },
    Install,
    Register,
    Decline,
    Subscribe,
    Renew,
    Cancel,
    Visit,
    Uninstall,
    Rate { stars: u8 },
}
#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Target {
    App,
}
#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub expected_revision: Id,
    pub actor_account_id: Option<Id>,
    pub target_kind: Target,
    pub target_id: Id,
    #[serde(flatten)]
    pub command: Command,
}

// Authenticated by the engine, NOT read from pending request payloads.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Principal {
    Publisher,
    Resident(ResidentId),
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Line {
    pub account: Owner,
    pub amount_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Entry {
    pub principal: Principal,
    pub request: Request,
    pub at_minute: i64,
    pub revision: Id,
    pub cost_minutes: u8,
    pub amount_minor: i64,
    pub postings: Vec<Line>,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Response {
    pub accepted: bool,
    pub reason: Option<String>,
    pub event_ids: Vec<Id>,
    pub revision: Id,
    pub cost_minutes: u8,
    pub amount_minor: i64,
}
impl Entry {
    pub fn response(&self, seq: i64) -> Response {
        Response {
            accepted: true,
            reason: None,
            event_ids: vec![seq as u64],
            revision: self.revision,
            cost_minutes: self.cost_minutes,
            amount_minor: self.amount_minor,
        }
    }
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Card {
    pub app_id: Id,
    pub service_key: String,
    pub name: String,
    pub owner_kind: &'static str,
    pub owner_id: Option<u32>,
    pub founder: Option<ResidentId>,
    pub work_id: Option<u32>,
    pub city: Option<String>,
    pub team: Vec<Share>,
    pub version: u32,
    pub status: Status,
    pub capabilities: Vec<&'static str>,
    pub releases: Vec<Release>,
    pub as_of_minute: i64,
    pub installed: usize,
    pub registered: usize,
    pub active_7d: usize,
    pub active_30d: usize,
    pub previous_7d: usize,
    pub churn_30d: usize,
    pub removed_30d: usize,
    pub returned_7d: usize,
    pub returned_30d: usize,
    pub reviews: usize,
    pub stars_tenths: Option<usize>,
}

pub(crate) fn showcase(id: Id) -> Option<(&'static str, &'static str, Vec<&'static str>)> {
    Some(match id {
        1 => ("x", "X (Twitter)", vec!["follow", "short_text", "thread"]),
        2 => ("threads", "Threads", vec!["follow", "short_text", "thread"]),
        3 => (
            "instagram",
            "Instagram",
            vec!["follow", "photo", "story", "short_video"],
        ),
        4 => ("tiktok", "TikTok", vec!["follow", "short_video"]),
        5 => (
            "youtube",
            "YouTube",
            vec!["follow", "short_video", "long_video"],
        ),
        6 => (
            "telegram",
            "Telegram",
            vec!["follow", "short_text", "channel"],
        ),
        7 => ("discord", "Discord", vec!["follow", "short_text"]),
        _ => return None,
    })
}
