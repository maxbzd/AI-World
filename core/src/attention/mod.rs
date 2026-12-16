//! Optional, host-authorized occupation of R6 residents and devices (#95).
//!
//! The caller must authorize the actor, product and target first. A reservation
//! is *not* a read, publication, payment or vote. No viewer calls this API.
//! Times are absolute R6 minutes. Every interval is half-open.
use crate::{model::ResidentId, time::SimTime};
use serde::{Deserialize, Serialize};

mod admission;
mod projection;
pub use projection::Timeline;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Device {
    Phone,
    Computer,
}

/// The old inventory has no serial numbers. Conservatively pool identical
/// devices per owner; borrowing must address the same key as personal use.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Endpoint {
    pub owner: ResidentId,
    pub device: Device,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Use {
    Open,
    Browse,
    Call,
    Video,
    Delivery,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Signal {
    Offline,
    Weak,
    Good,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    Passenger,
    Driver,
}

/// Preference and share are explicit choices. Journey and Link carry trusted
/// observations from the host, not claims by applications or language models.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Command {
    Preference {
        willing: bool,
        daily_minutes: u16,
    },
    Share {
        device: Device,
        guest: ResidentId,
        allow: bool,
    },
    Journey {
        start_minute: i64,
        duration_minutes: u16,
        mode: Mode,
    },
    Link {
        device: Device,
        signal: Signal,
        duration_minutes: u32,
    },
    Use {
        app_id: u64,
        endpoint: Endpoint,
        activity: Use,
        duration_minutes: u16,
    },
    Cancel {
        task_ref: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Intent {
    pub world_id: String,
    pub request_id: String,
    pub actor: ResidentId,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub command: Command,
}

/// Only accepted changes are journaled; task_ref is their real SQLite seq.
/// Derived costs and expiry are never separately writable.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub(super) payload_version: u8,
    pub intent: Intent,
}

impl Record {
    pub(crate) fn new(intent: Intent) -> Self {
        Self {
            payload_version: 1,
            intent,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Reserved,
    Updated,
    Delivered,
    Released,
    Replayed,
    WrongWorld,
    Invalid,
    Stale,
    RequestConflict,
    Unavailable,
    Declined,
    NoAccess,
    NoDevice,
    Offline,
    WeakSignal,
    Asleep,
    Shift,
    Study,
    Meeting,
    Travel,
    Busy,
    DeviceBusy,
    DailyLimit,
    NotActive,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Reply {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: u16,
    pub released_minutes: u16,
    pub amount_minor: i64,
}

impl Reply {
    pub(crate) fn zero(revision: i64, reason: Reason) -> Self {
        Self {
            accepted: false,
            reason,
            event_refs: vec![],
            revision,
            cost_minutes: 0,
            released_minutes: 0,
            amount_minor: 0,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum State {
    Active,
    Finished,
    Cancelled,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct Slot {
    pub resident_id: ResidentId,
    pub start_minute: i64,
    pub duration_minutes: u16,
    pub task_ref: i64,
    pub app_id: u64,
    pub endpoint: Endpoint,
    pub activity: Use,
    pub state: State,
}

impl Slot {
    fn end(self) -> i64 {
        self.start_minute + i64::from(self.duration_minutes)
    }

    fn active(self, t: SimTime) -> bool {
        self.state == State::Active && self.start_minute <= t.0 && t.0 < self.end()
    }
}
