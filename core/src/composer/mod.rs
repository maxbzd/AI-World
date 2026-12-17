//! Resident-authored rules, not scripts. All durable facts live in the R6
//! event stream. A use is committed together with its ordinary Judge action.
mod journal;
mod rules;
pub use journal::{Card, Desk, Owner, Reply, SelfView, Step};
pub(crate) use rules::Book;

use crate::{model::Primitive, time::SimTime, world::World};
use serde::{Deserialize, Serialize};

/// Source identity is supplied by an installed host. A standalone rule has
/// a workflow number, not a second platform account or fake #85 application.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Pin {
    pub app_id: u64,
    pub app_version: u32,
    pub site_id: u64,
    pub page_id: u64,
    pub page_version: u64,
    pub published_seq: i64,
    pub form_id: u64,
    pub form_version: u64,
}

/// Unlike JSON, this is trusted host code. A checked view on the current
/// snapshot is required on every read and write, including for contributors.
pub trait Host {
    /// When counting a pledge, current admission must already have covered
    /// that event. A new application never revives a cancelled pledge.
    fn permits(
        &self,
        world: &World,
        at: SimTime,
        source: &Pin,
        owner: u32,
        viewer: u32,
        pledge_seq: Option<i64>,
    ) -> bool;
}

pub struct Standalone;
impl Host for Standalone {
    fn permits(&self, _: &World, _: SimTime, _: &Pin, _: u32, _: u32, _: Option<i64>) -> bool {
        false
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Slot {
    pub role: String,
    pub limit: u16,
    pub founder_only: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Need {
    pub role: String,
    pub people: u16,
    pub units: u16,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Window {
    /// Monday = 0. Half-open intervals; the action must fit entirely.
    pub weekdays: Vec<u8>,
    pub from: u16,
    pub until: u16,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum Output {
    Language {
        code: String,
    },
    Exercise {},
    Rest {},
    Plan {
        goal: String,
        next: String,
        days: u32,
    },
}

impl Output {
    pub fn minutes(&self) -> i64 {
        match self {
            Self::Language { .. } => 30,
            Self::Exercise {} => 15,
            Self::Rest {} => 20,
            Self::Plan { .. } => 5,
        }
    }
    fn primitive(&self) -> Primitive {
        use crate::model::Activity;
        match self {
            Self::Language { code } => Primitive::StudyLanguage {
                language: code.clone(),
                minutes: self.minutes(),
            },
            Self::Exercise {} | Self::Rest {} => Primitive::SpendTime {
                activity: if matches!(self, Self::Exercise {}) {
                    Activity::Exercise
                } else {
                    Activity::Relax
                },
                minutes: self.minutes(),
            },
            Self::Plan { goal, next, days } => Primitive::Plan {
                goal: goal.clone(),
                next: next.clone(),
                days: *days,
                to: None,
            },
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Route {
    pub key: String,
    pub for_role: String,
    pub needs: Vec<Need>,
    pub window: Window,
    pub output: Output,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Spec {
    pub name: String,
    pub local_city: bool,
    pub slots: Vec<Slot>,
    pub routes: Vec<Route>,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub workflow_id: i64,
    pub version: u32,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Intent {
    Publish {
        spec: Spec,
        source: Option<Pin>,
    },
    Revise {
        target: Target,
        spec: Spec,
    },
    Pledge {
        target: Target,
        role: String,
        units: u16,
    },
    Withdraw {
        target: Target,
    },
    Run {
        target: Target,
        route: String,
    },
    Close {
        target: Target,
    },
}

impl Intent {
    fn target(&self) -> Option<Target> {
        match self {
            Self::Publish { .. } => None,
            Self::Revise { target, .. }
            | Self::Pledge { target, .. }
            | Self::Withdraw { target }
            | Self::Run { target, .. }
            | Self::Close { target } => Some(*target),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub actor: u32,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub intent: Intent,
}

/// Request text and commitments are not public feed data. The optional
/// checksum binds the *next* native action in the same SQLite transaction.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub(super) request: Request,
    pub(super) action_checksum: Option<u64>,
    pub(super) sources: Vec<i64>,
    checksum: u64,
}

impl Record {
    /// Corruption guard for the exact configuration and witnesses. As with
    /// the save file itself, this is not a signature against its local owner.
    fn checksum(&self) -> serde_json::Result<u64> {
        Ok(crate::rng::fnv1a(&serde_json::to_vec(&(
            &self.request,
            self.action_checksum,
            &self.sources,
        ))?))
    }
}

const MARKER: &str = "AI World · личный шаг сервиса №148";
const MAX: i64 = (1_i64 << 53) - 1;
