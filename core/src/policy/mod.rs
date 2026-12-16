//! Current visibility for the fictional world. This module never grants a
//! durable capability, mutates a save, or calls an external service.
//! A host chooses one live Source for the whole request. Keep only Targets
//! between frames, not decisions, counts, excerpts, or query results.
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub mod r6;

const MAX_ID: u64 = (1 << 53) - 1;
const MAX_DEPTH: usize = 16;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    App,
    Site,
    Domain,
    Page,
    Account,
    Resident,
    Post,
    Comment,
    Document,
}

/// Same stable key as #92; app_id scopes service-specific material. Version
/// None follows the same object, never a new holder of the same title.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub world_id: String,
    pub kind: Kind,
    pub id: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub version: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub app_id: Option<u64>,
}

fn id(n: u64) -> bool {
    (1..=MAX_ID).contains(&n)
}

impl Target {
    pub fn post(world: &str, app: u64, post: u32) -> Self {
        Self {
            world_id: world.into(),
            kind: Kind::Post,
            app_id: Some(app),
            id: post.into(),
            version: None,
        }
    }
    fn valid(&self, head: Head<'_>) -> bool {
        self.world_id == head.world_id
            && id(self.id)
            && self.version.is_none_or(id)
            && self.app_id.is_none_or(id)
            && (!matches!(self.kind, Kind::Account | Kind::Post | Kind::Comment)
                || self.app_id.is_some())
    }
    fn matches(&self, actual: &Self) -> bool {
        self.world_id == actual.world_id
            && self.kind == actual.kind
            && self.id == actual.id
            && self.app_id == actual.app_id
            && (self.version.is_none() || self.version == actual.version)
    }
}

/// Not a wire type. The host, not a link, supplies the active identity.
/// A source must verify control and liveness for the requested scope.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Viewer {
    Observer,
    Resident(u32),
    Account { resident: u32, account: u64 },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    Find,
    Open,
    /// Public citation, not a copy.
    Reference,
    /// Origin pointer only. The destination must separately accept the
    /// writer; #89 rechecks both sender and each recipient on every open.
    Forward,
    Edit,
    Publish,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Reason {
    Allowed,
    Unavailable,
    NoCurrentSnapshot,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Head<'a> {
    pub world_id: &'a str,
    pub revision: u64,
    pub at_minute: i64,
}

/// Host-only audit of this call, not a bearer token or a public response.
/// No unknown/hidden distinction, no identity lookup in the answer.
#[derive(Debug)]
pub struct Decision<'a> {
    pub viewer: Viewer,
    pub action: Action,
    pub target: &'a Target,
    pub revision: Option<u64>,
    pub at_minute: Option<i64>,
    pub allowed: bool,
    pub reason: Reason,
}

/// Facts supplied by the trusted adapter from *current* roles, membership,
/// flags, blocks and author state. Nothing is implicitly permitted.
#[derive(Default, Clone, Copy, Debug)]
pub struct Rights {
    pub readable: bool,
    pub indexed: bool,
    pub public_reference: bool,
    pub protected_pointer: bool,
    pub edit: bool,
    pub publish: bool,
}

/// Internal resolution. No serializer. Only include already filtered counts;
/// unknown is None, not zero. A derived object must name its source.
pub struct Entry {
    pub target: Target,
    pub created_minute: i64,
    pub expires_minute: Option<i64>,
    pub rights: Rights,
    pub text: String,
    pub count: Option<u64>,
    pub origin: Option<Target>,
}

/// Only Policy constructs a lookup, after checking the active snapshot.
/// A UI receives a Card or Opened instead, never the underlying Entry.
#[non_exhaustive]
pub struct Lookup<'a> {
    pub viewer: Viewer,
    pub target: &'a Target,
}

pub trait Source {
    /// Must return None on disabled, incomplete, or stale saves. Must change
    /// revision on every change to the grant, its basis or the material.
    fn head(&self) -> Option<Head<'_>>;
    /// Use the host session and the exact ID. Not an unfiltered journal row.
    fn resolve(&self, lookup: Lookup<'_>) -> Option<Entry>;
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Card {
    pub target: Target,
    pub preview: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub count: Option<u64>,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Opened {
    pub card: Card,
    pub text: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub origin: Option<Target>,
}

impl Entry {
    fn card(&self) -> Card {
        Card {
            target: self.target.clone(),
            preview: self.text.chars().take(160).collect(),
            count: self.count.filter(|n| *n <= MAX_ID),
        }
    }
}

/// No automatic installation. None turns this path off, never falls back
/// from a missing or denied grant to a public archive.
pub struct Policy<'a> {
    source: Option<&'a dyn Source>,
    viewer: Viewer,
}

impl<'a> Policy<'a> {
    pub fn new(source: Option<&'a dyn Source>, viewer: Viewer) -> Self {
        Self { source, viewer }
    }
    fn head(&self) -> Option<Head<'_>> {
        self.source?.head().filter(|h| {
            id(h.revision)
                && (0..=MAX_ID as i64).contains(&h.at_minute)
                && (1..=128).contains(&h.world_id.len())
                && h.world_id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._-:".contains(&b))
        })
    }
    fn checked(&self, head: Head<'_>, action: Action, target: &Target) -> Option<Entry> {
        let source = self.source?;
        let acting = match self.viewer {
            Viewer::Observer => false,
            Viewer::Resident(0) | Viewer::Account { resident: 0, .. } => return None,
            Viewer::Account { account, .. } if !id(account) => return None,
            _ => true,
        };
        let mut key = target.clone();
        let mut seen = BTreeSet::new();
        let mut root = None;
        for depth in 0..=MAX_DEPTH {
            if !key.valid(head) || !seen.insert(key.clone()) {
                return None;
            }
            let item = source.resolve(Lookup {
                viewer: self.viewer,
                target: &key,
            })?;
            if !item.target.valid(head)
                || !key.matches(&item.target)
                || !(0..=head.at_minute).contains(&item.created_minute)
                || item
                    .expires_minute
                    .is_some_and(|t| t <= head.at_minute || t > MAX_ID as i64)
            {
                return None;
            }
            let r = item.rights;
            let allowed = match action {
                Action::Find => r.readable && r.indexed,
                Action::Reference => acting && r.readable && r.public_reference,
                Action::Forward if depth == 0 => acting && r.readable && r.protected_pointer,
                // E.g. an editor may publish *to* an account, but that is
                // not the right to read private material *of* that account.
                Action::Edit if depth == 0 => acting && r.edit,
                Action::Publish if depth == 0 => acting && r.publish,
                // Publishing an embedded reference must not expand its
                // audience; a protected pointer uses Forward instead.
                Action::Publish => r.readable && r.public_reference,
                _ => r.readable,
            };
            if !allowed {
                return None;
            }
            let next = item.origin.clone();
            if depth == 0 {
                root = Some(item);
            }
            match next {
                None => return root,
                Some(k) => key = k,
            }
        }
        None // incomplete, cyclic or too deep
    }

    fn evaluate(&self, action: Action, target: &Target) -> (Option<Head<'_>>, Option<Entry>) {
        let Some(head) = self.head() else {
            return (None, None);
        };
        let row = self.checked(head, action, target);
        if self.head() != Some(head) {
            return (None, None);
        }
        (Some(head), row)
    }

    /// Write actions are preflight only. Pass the actual command with this
    /// revision to the authoritative engine; only its receipt confirms it.
    pub fn decide<'b>(&self, action: Action, target: &'b Target) -> Decision<'b> {
        let (head, row) = self.evaluate(action, target);
        Decision {
            viewer: self.viewer,
            action,
            target,
            revision: head.map(|h| h.revision),
            at_minute: head.map(|h| h.at_minute),
            allowed: row.is_some(),
            reason: match (head, row) {
                (_, Some(_)) => Reason::Allowed,
                (None, _) => Reason::NoCurrentSnapshot,
                _ => Reason::Unavailable,
            },
        }
    }

    pub fn open(&self, target: &Target) -> Option<Opened> {
        let item = self.evaluate(Action::Open, target).1?;
        Some(Opened {
            card: item.card(),
            text: item.text,
            origin: item.origin,
        })
    }
    /// Search results can be repainted from addresses only. Recheck Find,
    /// not just Open: even an owner can read unlisted material.
    pub fn refresh_hit(&self, target: &Target) -> Option<Card> {
        self.evaluate(Action::Find, target).1.map(|x| x.card())
    }
    /// Candidates, not a global index. Match only authorized text. No
    /// hidden-hit total, count of exclusions, or payload before filtering.
    pub fn search(&self, candidates: &[Target], query: &str) -> Vec<Card> {
        let Some(head) = self.head() else {
            return vec![];
        };
        if query.len() > 512 || query.trim().is_empty() {
            return vec![];
        }
        let query = query.trim().to_lowercase();
        let mut seen = BTreeSet::new();
        let hits = candidates
            .iter()
            .take(512)
            .filter_map(|key| self.checked(head, Action::Find, key))
            .filter(|item| {
                seen.insert(item.target.clone()) && item.text.to_lowercase().contains(&query)
            })
            .take(50)
            .map(|item| item.card())
            .collect();
        if self.head() == Some(head) {
            hits
        } else {
            vec![]
        }
    }
}
