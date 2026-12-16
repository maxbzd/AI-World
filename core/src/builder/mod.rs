//! A resident's simulated, local publication. The only source of truth is
//! Event::Builder in R6. The directory and draft ACL are replay projections.
mod journal;
mod view;
use crate::{time::SimTime, world::World};
pub use journal::*;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
pub use view::*;

const JSON_MAX: u64 = (1 << 53) - 1;
const MAX_PAGES: usize = 64;
const MAX_VERSIONS: usize = 128;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Image {
    /// A packaged local game plate, never a supplied URL.
    pub city: String,
    pub alt: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Block {
    Text {
        text: String,
    },
    Photo {
        image: Image,
    },
    Gallery {
        images: Vec<Image>,
    },
    Portfolio {
        title: String,
        description: String,
    },
    Product {
        title: String,
        amount_minor: i64,
    },
    Schedule {
        title: String,
        start_minute: i64,
        duration_minutes: u16,
    },
    Document {
        title: String,
        text: String,
    },
    Contacts {
        resident_id: u32,
    },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Content {
    pub title: String,
    pub blocks: Vec<Block>,
}

fn text(s: &str, max: usize) -> bool {
    !s.trim().is_empty()
        && s.chars().count() <= max
        && s.chars().all(|c| {
            c == '\n'
                || (!c.is_control() && !matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
        })
}
fn image(i: &Image) -> bool {
    matches!(
        i.city.as_str(),
        "kyiv" | "london" | "tokyo" | "warsaw" | "lisbon" | "newyork" | "sanfrancisco" | "berlin"
    ) && text(&i.alt, 140)
}
impl Content {
    pub fn valid(&self, owner: u32) -> bool {
        text(&self.title, 100)
            && (1..=24).contains(&self.blocks.len())
            && self.blocks.iter().all(|b| match b {
                Block::Text { text: s } => text(s, 2000),
                Block::Photo { image: i } => image(i),
                Block::Gallery { images } => {
                    (2..=6).contains(&images.len()) && images.iter().all(image)
                }
                Block::Portfolio { title, description } => {
                    text(title, 100) && text(description, 1000)
                }
                Block::Product {
                    title,
                    amount_minor,
                } => text(title, 100) && (1..=9999999999).contains(amount_minor),
                Block::Schedule {
                    title,
                    start_minute,
                    duration_minutes,
                } => {
                    text(title, 100)
                        && (1..=1440).contains(duration_minutes)
                        && (0..=SimTime::from_ymd(9999, 12, 31).0 - i64::from(*duration_minutes))
                            .contains(start_minute)
                }
                Block::Document { title, text: s } => text(title, 100) && text(s, 8000),
                Block::Contacts { resident_id } => *resident_id == owner,
            })
            && serde_json::to_vec(self).is_ok_and(|b| b.len() <= 32 * 1024)
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(
    tag = "kind",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Action {
    /// No site_id: the journal allocates one standalone, single-page site.
    Create {
        site_id: Option<u64>,
        route: String,
        content: Content,
    },
    Save {
        content: Content,
    },
    Collaborate {
        editor: u32,
        allow: bool,
    },
    Publish,
    /// Separate, revocable consent for this standalone page. Publishing its
    /// content or adding a contact block does not grant this consent.
    DiscloseOwner {
        allow: bool,
    },
    Discard,
    Withdraw,
    Rollback {
        version: u64,
    },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    /// Stable page_id. None only when allocating a page.
    pub target: Option<u64>,
    pub action: Action,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub payload_version: u16,
    pub request: Request,
}

#[derive(Debug, Clone, Serialize)]
struct Draft {
    author: u32,
    source_seq: i64,
    content: Content,
}
#[derive(Debug, Clone, Serialize)]
struct Edition {
    published_seq: i64,
    at_minute: i64,
    restored_from: Option<u64>,
    draft: Draft,
}
#[derive(Debug, Clone, Serialize)]
struct Page {
    site_id: u64,
    owner_id: u32,
    route: String,
    editors: BTreeSet<u32>,
    draft: Option<Draft>,
    editions: Vec<Edition>,
    /// First still-published version. Withdrawal hides ALL earlier links,
    /// even if the author later publishes something else.
    first_visible: u64,
    registered: bool,
    // Keep the old digest for all pages without a standalone grant.
    #[serde(skip_serializing_if = "not_disclosed")]
    disclose_owner: bool,
}
fn not_disclosed(value: &bool) -> bool {
    !*value
}

/// Current site decision from its authoritative registry. Public content and
/// resident identity are separate. A business-owner grant is not a grant to
/// disclose its resident controller.
#[derive(Copy, Clone, PartialEq, Eq)]
pub(crate) enum SiteAccess {
    Closed,
    Public,
    PublicWithOwner,
}
impl SiteAccess {
    fn readable(self) -> bool {
        self != Self::Closed
    }
    fn disclose_owner(self) -> bool {
        self == Self::PublicWithOwner
    }
}
impl Block {
    fn public_at(&self, owner: Option<u32>) -> bool {
        match self {
            Self::Contacts { resident_id } => Some(*resident_id) == owner,
            _ => true,
        }
    }
}
impl Page {
    fn version(&self) -> u64 {
        self.editions.len() as u64
    }
    fn edition(&self, v: u64) -> Option<&Edition> {
        self.editions.get(usize::try_from(v.checked_sub(1)?).ok()?)
    }
    fn site_access(&self, w: &World, world_id: &str, at: SimTime) -> SiteAccess {
        if !adult(w, self.owner_id, at) {
            SiteAccess::Closed
        } else if self.registered {
            registered_access(w, world_id, self.site_id, self.owner_id)
        } else if self.disclose_owner {
            SiteAccess::PublicWithOwner
        } else {
            SiteAccess::Public
        }
    }
    fn available(&self, w: &World, world_id: &str, at: SimTime) -> bool {
        self.site_access(w, world_id, at).readable()
    }
    /// The data version is pinned; authorization never is. Shared by the
    /// public card, direct release and joint address resolver.
    fn public_edition(
        &self,
        w: &World,
        world_id: &str,
        version: u64,
        at: SimTime,
    ) -> Option<(&Edition, Option<u32>)> {
        let access = self.site_access(w, world_id, at);
        if !access.readable() || version < self.first_visible {
            return None;
        }
        let edition = self.edition(version)?;
        let owner = access.disclose_owner().then_some(self.owner_id);
        // A contact-only release with no grant has no public material.
        (edition.at_minute <= at.0
            && edition
                .draft
                .content
                .blocks
                .iter()
                .any(|b| b.public_at(owner)))
        .then_some((edition, owner))
    }
    fn member(&self, id: u32) -> bool {
        self.owner_id == id || self.editors.contains(&id)
    }
}
#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Index {
    world_id: Option<String>,
    pages: BTreeMap<u64, Page>,
    requests: BTreeMap<String, i64>,
    last_minute: i64,
}
impl Index {
    pub(crate) fn is_empty(&self) -> bool {
        self.pages.is_empty()
    }
    fn belongs(&self, id: &str) -> bool {
        self.world_id.as_deref().is_none_or(|old| old == id)
    }
}

// Without an authoritative registry projection there is no grant of any kind.
fn registered_access(_: &World, _: &str, _: u64, _: u32) -> SiteAccess {
    SiteAccess::Closed
}

fn valid_id(s: &str, request: bool) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes().all(|b| {
            b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.') || request && b == b':'
        })
}
fn adult(w: &World, id: u32, at: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| r.alive && r.age(at) >= 18)
}
fn active(w: &World, id: u32, at: SimTime) -> bool {
    adult(w, id, at)
        && w.residents
            .get(&id)
            .is_some_and(|r| !r.deployed && r.jail_until.is_none_or(|until| until <= at))
}

impl Record {
    fn validate(&self, w: &World, at: SimTime) -> Result<(), Reason> {
        let r = &self.request;
        let b = &w.builder;
        if self.payload_version != 1
            || !valid_id(&r.request_id, true)
            || !valid_id(&r.world_id, false)
            || !(0..JSON_MAX as i64).contains(&r.expected_revision)
        {
            return Err(Reason::Invalid);
        }
        if !b.belongs(&r.world_id) || !active(w, r.actor, at) {
            return Err(Reason::Unavailable);
        }
        if r.expected_revision != w.journal_revision
            || r.expected_minute != at.0
            || at.0 < b.last_minute
        {
            return Err(Reason::Stale);
        }
        if b.requests.contains_key(&r.request_id) {
            return Err(Reason::Conflict);
        }
        if let Action::Create {
            site_id,
            route,
            content,
        } = &r.action
        {
            let slug = route.strip_prefix('/').ok_or(Reason::Invalid)?;
            if r.target.is_some()
                || !(1..=48).contains(&slug.len())
                || !slug.bytes().all(|b| {
                    b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'-' | b'_')
                })
                || !content.valid(r.actor)
            {
                return Err(Reason::Invalid);
            }
            if b.pages.values().filter(|p| p.owner_id == r.actor).count() >= MAX_PAGES {
                return Err(Reason::Limit);
            }
            if let Some(site) = site_id {
                if !registered_access(w, &r.world_id, *site, r.actor).readable() {
                    return Err(Reason::Unavailable);
                }
                if b.pages
                    .values()
                    .any(|p| p.site_id == *site && p.route == *route)
                {
                    return Err(Reason::Conflict);
                }
            }
            return Ok(());
        }
        let p = r
            .target
            .and_then(|id| b.pages.get(&id))
            .filter(|p| p.member(r.actor) && p.available(w, &r.world_id, at))
            .ok_or(Reason::Unavailable)?;
        if r.actor != p.owner_id && !matches!(r.action, Action::Save { .. }) {
            return Err(Reason::Unavailable);
        }
        match &r.action {
            Action::Save { content } if !content.valid(p.owner_id) => Err(Reason::Invalid),
            Action::Collaborate { editor, allow }
                if *editor == r.actor || (*allow && !adult(w, *editor, at)) =>
            {
                Err(Reason::Invalid)
            }
            Action::Collaborate { editor, allow } if p.editors.contains(editor) == *allow => {
                Err(Reason::Conflict)
            }
            Action::Collaborate { allow: true, .. } if p.editors.len() >= 8 => Err(Reason::Limit),
            Action::Publish | Action::Rollback { .. } if p.editions.len() >= MAX_VERSIONS => {
                Err(Reason::Limit)
            }
            Action::Publish if p.draft.is_none() => Err(Reason::Conflict),
            Action::DiscloseOwner { .. } if p.registered => Err(Reason::Unavailable),
            Action::DiscloseOwner { allow } if p.disclose_owner == *allow => Err(Reason::Conflict),
            Action::Discard if p.draft.is_none() || p.editions.is_empty() => Err(Reason::Conflict),
            Action::Withdraw if p.version() < p.first_visible => Err(Reason::Conflict),
            Action::Rollback { version } if p.draft.is_some() || p.edition(*version).is_none() => {
                Err(Reason::Conflict)
            }
            _ => Ok(()),
        }
    }
    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            w.journal_revision.checked_add(1) == Some(seq) && self.validate(w, at).is_ok(),
            "invalid page event #{seq}"
        );
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, at: SimTime) {
        // Called only after validation at commit time or on streaming replay.
        let r = &self.request;
        let seq = w.journal_revision + 1;
        let b = &mut w.builder;
        b.world_id.get_or_insert_with(|| r.world_id.clone());
        b.requests.insert(r.request_id.clone(), seq);
        b.last_minute = at.0;
        let draft = |v: &Content| Draft {
            author: r.actor,
            source_seq: seq,
            content: v.clone(),
        };
        if let Action::Create {
            site_id,
            route,
            content,
        } = &r.action
        {
            b.pages.insert(
                seq as u64,
                Page {
                    owner_id: r.actor,
                    site_id: site_id.unwrap_or(seq as u64),
                    registered: site_id.is_some(),
                    disclose_owner: false,
                    route: route.clone(),
                    draft: Some(draft(content)),
                    editions: vec![],
                    editors: BTreeSet::new(),
                    first_visible: 1,
                },
            );
            return;
        }
        let p = b.pages.get_mut(&r.target.unwrap()).unwrap();
        match &r.action {
            Action::Save { content } => p.draft = Some(draft(content)),
            Action::Collaborate { editor, allow } => {
                if *allow {
                    p.editors.insert(*editor);
                } else {
                    p.editors.remove(editor);
                }
            }
            Action::Publish => p.editions.push(Edition {
                published_seq: seq,
                at_minute: at.0,
                draft: p.draft.take().unwrap(),
                restored_from: None,
            }),
            Action::Rollback { version } => {
                let draft = p.edition(*version).unwrap().draft.clone();
                p.editions.push(Edition {
                    published_seq: seq,
                    at_minute: at.0,
                    draft,
                    restored_from: Some(*version),
                });
            }
            Action::DiscloseOwner { allow } => p.disclose_owner = *allow,
            Action::Discard => p.draft = None,
            Action::Withdraw => p.first_visible = p.version() + 1,
            Action::Create { .. } => unreachable!(),
        }
    }
}
