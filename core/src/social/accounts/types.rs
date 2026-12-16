//! Stable wire fields. A handle, localized label or vector position is never an ID.
use crate::model::{PostId, ResidentId};
use serde::{Deserialize, Serialize};

pub type Id = u64;
pub const MAX_ID: Id = (1 << 53) - 1;
pub const HISTORY: Id = 8;
pub const ARCHIVE_OFFSET: Id = 1 << 52;
pub const MAX_PAGE: usize = 50;

pub fn historical_id(id: ResidentId) -> Id {
    ARCHIVE_OFFSET + Id::from(id)
}

macro_rules! names {
    ($name:ident, $($value:ident),+) => {
        #[derive(Copy, Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
        #[serde(rename_all = "snake_case")]
        pub enum $name { $($value),+ }
    };
}
names!(Owner, Resident, Business, System);
names!(Status, Live, Closed);
names!(Visibility, Public, Followers, Private, Group);
names!(
    Format, ShortText, Thread, Photo, Story, ShortVideo, LongVideo, Channel
);
names!(Target, Account, Resident, Post);
names!(Tab, Posts, Followers, Following, Requests);

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct App {
    pub app_id: Id,
    pub service_key: &'static str,
    pub name: String,
    pub owner_kind: Owner,
    pub owner_id: Option<u32>,
    pub version: u32,
    pub status: Status,
    /// Formats accepted by the registry, not a promise of a working player/editor.
    pub capabilities: Vec<&'static str>,
}

impl App {
    pub fn matches(&self, query: &str) -> bool {
        let q = query.trim().to_lowercase();
        self.service_key == q
            || self.name.to_lowercase() == q
            || self.service_key == "x" && matches!(q.as_str(), "twitter" | "x (twitter)")
            || self.service_key == "youtube" && q == "youtube shorts"
    }
}

pub(super) fn service(id: Id) -> Option<App> {
    let (key, label, caps): (_, _, &[&str]) = match id {
        1 => ("x", "X (Twitter)", &["follow", "short_text", "thread"]),
        2 => ("threads", "Threads", &["follow", "short_text", "thread"]),
        3 => (
            "instagram",
            "Instagram",
            &["follow", "photo", "story", "short_video"],
        ),
        4 => ("tiktok", "TikTok", &["follow", "short_video"]),
        5 => (
            "youtube",
            "YouTube",
            &["follow", "short_video", "long_video"],
        ),
        6 => ("telegram", "Telegram", &["follow", "short_text", "channel"]),
        7 => ("discord", "Discord", &["follow", "short_text"]),
        HISTORY => ("r6_history", "Архив R6", &["read_only"]),
        _ => return None,
    };
    Some(App {
        app_id: id,
        service_key: key,
        name: label.into(),
        owner_kind: Owner::System,
        owner_id: None,
        version: 1,
        status: Status::Live,
        capabilities: caps.to_vec(),
    })
}

impl Format {
    pub(super) fn key(self) -> &'static str {
        match self {
            Self::ShortText => "short_text",
            Self::Thread => "thread",
            Self::Photo => "photo",
            Self::Story => "story",
            Self::ShortVideo => "short_video",
            Self::LongVideo => "long_video",
            Self::Channel => "channel",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Details {
    pub handle: String,
    pub display_name: String,
    pub bio: String,
    pub visibility: Visibility,
    /// Opt in to being found from a resident/business dossier.
    #[serde(default)]
    pub disclose_owner: bool,
}

impl Details {
    pub(super) fn normalized(&self) -> Option<String> {
        let handle = self.handle.trim();
        let handle = handle
            .strip_prefix('@')
            .unwrap_or(handle)
            .to_ascii_lowercase();
        let allowed = |c: u8| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'.' | b'-');
        if !(1..=32).contains(&handle.len())
            || !handle.bytes().all(allowed)
            || !handle.bytes().any(|c| c.is_ascii_alphanumeric())
            || self.display_name.trim().is_empty()
            || self.display_name.chars().any(char::is_control)
            || self.display_name.chars().count() > 100
            || self.bio.chars().count() > 512
            || self.visibility == Visibility::Group
        {
            return None;
        }
        Some(handle)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(
    tag = "kind",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Command {
    CreateAccount {
        app_id: Id,
        owner_kind: Owner,
        owner_id: u32,
        details: Details,
    },
    EditAccount {
        details: Details,
    },
    GrantEditor {},
    RevokeEditor {},
    Follow {},
    Unfollow {},
    FollowRequest {},
    Approve {},
    Reject {},
    Revoke {},
    Block {},
    Unblock {},
    Close {},
    Publish {
        format: Format,
        visibility: Visibility,
        text: String,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub expected_revision: Id,
    /// None only during registration. Not proof of authority.
    pub actor_account_id: Option<Id>,
    pub target_kind: Target,
    pub target_id: Id,
    #[serde(flatten)]
    pub command: Command,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: Option<&'static str>,
    pub event_ids: Vec<Id>,
    pub revision: Id,
    pub cost_minutes: u32,
    pub amount_minor: i64,
}
impl Receipt {
    pub(super) fn new(revision: Id, reason: Option<&'static str>) -> Self {
        Self {
            accepted: reason.is_none(),
            reason,
            event_ids: if reason.is_none() {
                vec![revision]
            } else {
                vec![]
            },
            revision,
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
}

/// Internal journal envelope. Never pass this to an unauthenticated feed.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Confirmed {
    pub(super) event_id: Id,
    pub(super) at_minute: i64,
    pub(super) app_id: Id,
    pub(super) principal: ResidentId,
    pub(super) request: Request,
}

/// The host authenticates both the person and the active account; never deserialize a Viewer.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Viewer {
    Observer,
    As { resident: ResidentId, account: Id },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Account {
    pub account_id: Id,
    pub app_id: Id,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub owner_kind: Option<Owner>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub owner_id: Option<u32>,
    pub handle: String,
    pub display_name: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub bio: Option<String>,
    pub visibility: Visibility,
    pub status: Status,
    pub created_minute: Option<i64>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Material {
    pub post_id: PostId,
    pub app_id: Id,
    pub account_id: Id,
    pub format: Format,
    pub created_minute: i64,
    pub visibility: Visibility,
    pub text: String,
    pub origin_post_id: Option<PostId>,
    pub expires_minute: Option<i64>,
    /// R6 arithmetic, never converted into individual reactions.
    pub estimated_likes: Option<u32>,
    pub estimated_comments: Option<u32>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Counters {
    pub account_id: Id,
    pub followers_known: usize,
    pub followers_external_estimate: Option<u32>,
    pub estimate_source: Option<&'static str>,
    pub following_known: usize,
    // Outer None means no permission, inner None means no observations.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub active_7d: Option<Option<usize>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub active_30d: Option<Option<usize>>,
    pub as_of_minute: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Page {
    pub account: Account,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub counters: Option<Counters>,
    pub tab: Tab,
    pub posts: Vec<Material>,
    pub accounts: Vec<Account>,
    pub next_cursor: Option<String>,
    pub revision: Id,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Audience {
    pub links: usize,
    pub unique_known: usize,
    pub organization_links: usize,
    pub unique_total: Option<usize>,
}

/// A typed envelope for trusted internal consumers of the existing event log.
/// This representation is not a public view or a standing permission to read.
#[derive(Clone, Debug, Serialize)]
pub struct Action<'a> {
    pub event_id: Id,
    pub at_minute: i64,
    pub app_id: Id,
    pub actor_account_id: Option<Id>,
    pub kind: &'static str,
    pub target_kind: Target,
    pub target_id: Id,
    pub parent_id: Option<Id>,
    pub origin_post_id: Option<PostId>,
    pub text: Option<&'a str>,
    pub visibility: Visibility,
}
impl Confirmed {
    pub fn action(&self) -> Action<'_> {
        use Command::*;
        let r = &self.request;
        let kind = match r.command {
            CreateAccount { .. } => "create_account",
            EditAccount { .. } => "edit_account",
            GrantEditor {} => "grant_editor",
            RevokeEditor {} => "revoke_editor",
            Follow {} => "follow",
            Unfollow {} => "unfollow",
            FollowRequest {} => "follow_request",
            Approve {} => "approve",
            Reject {} => "reject",
            Revoke {} => "revoke",
            Block {} => "block",
            Unblock {} => "unblock",
            Close {} => "close",
            Publish { .. } => "publish",
        };
        let (text, visibility) = match &r.command {
            Publish {
                text, visibility, ..
            } => (Some(text.as_str()), *visibility),
            _ => (None, Visibility::Private),
        };
        Action {
            event_id: self.event_id,
            at_minute: self.at_minute,
            app_id: self.app_id,
            actor_account_id: r.actor_account_id,
            kind,
            target_kind: r.target_kind,
            target_id: r.target_id,
            parent_id: None,
            origin_post_id: None,
            text,
            visibility,
        }
    }
}
