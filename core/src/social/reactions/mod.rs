//! #83. A projection of confirmed events in the world's journal, not a log.
//! No network, wall clock, RNG, entitlement cache or implicit subscription.
//! The host supplies an authenticated principal and one current ACL snapshot.
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
mod view;
pub use view::*;

pub type Id = u64;
pub type PostId = u32;
pub const MAX_ID: Id = (1 << 53) - 1;
pub const MAX_DEPTH: u8 = 32;
const MAX_ORIGINS: usize = 8;
pub const PAGE: usize = 50;
pub type Check<T> = Result<T, &'static str>;
fn require(b: bool, e: &'static str) -> Check<()> {
    if b { Ok(()) } else { Err(e) }
}
fn token(s: &str) -> bool {
    (1..=128).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-:".contains(&b))
}
fn valid(i: Id) -> bool {
    (1..=MAX_ID).contains(&i)
}

macro_rules! names {
 ($ty:ident,$($variant:ident),+) => {
 #[derive(Clone,Copy,Debug,PartialEq,Eq,Ord,PartialOrd,Serialize,Deserialize)]
 #[serde(rename_all="snake_case")]
 pub enum $ty{$($variant),+}
 }
}
names!(
    Kind, Like, Unlike, Comment, Reply, Repost, UndoRepost, Quote, Copy, Share, Save, Unsave,
    Delete, Follow, Unfollow
);
names!(Target, Post, Comment, Reaction, Account);
names!(Visibility, Public, Followers, Group, Private);

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Payload {
    pub text: Option<String>,
    pub recipient_account_id: Option<Id>,
    /// Proof of control is checked separately. This never goes into a public view.
    pub source_account_id: Option<Id>,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub expected_revision: Id,
    pub actor_account_id: Id,
    pub kind: Kind,
    pub target_kind: Target,
    pub target_id: Id,
    pub payload: Payload,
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
    pub fn denied(revision: Id, reason: &'static str) -> Self {
        Self {
            accepted: false,
            reason: Some(reason),
            event_ids: vec![],
            revision,
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
    pub fn accepted(seq: Id, cost_minutes: u32) -> Self {
        Self {
            accepted: true,
            reason: None,
            event_ids: vec![seq],
            revision: seq,
            cost_minutes,
            amount_minor: 0,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Profile {
    pub account_id: Id,
    pub app_id: Id,
    pub service_key: String,
    pub display_name: String,
    pub handle: String,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Material {
    pub post_id: PostId,
    pub app_id: Id,
    pub account_id: Id,
    pub format: String,
    pub created_minute: i64,
    pub visibility: Visibility,
    pub text: String,
    pub origin_post_id: Option<PostId>,
    pub expires_minute: Option<i64>,
    pub estimated_likes: Option<u32>,
    pub estimated_comments: Option<u32>,
}
/// Return None for blocked, closed or unauthorized subjects. `None` viewer
/// means observer. Profiles are minimal, never owner IDs or private bio.
/// Only the host may supply these methods, not a browser or a model.
pub trait Gate {
    fn controls(&self, resident: u32, account: Id) -> bool;
    /// Private links must not change hands on transfer of a company.
    fn personal(&self, account: Id) -> bool;
    fn profile(&self, viewer: Option<Id>, account: Id) -> Option<Profile>;
    fn original(&self, viewer: Option<Id>, post: PostId) -> Option<Material>;
    fn next_post_id(&self) -> Option<PostId>;
}

#[derive(Clone, Copy, Debug)]
pub struct Context<'a> {
    pub world_id: &'a str,
    pub revision: Id,
    pub now: i64,
    pub principal: u32,
}
/// Private journal data. Never serialize it into a public feed.
/// All fields are rederived at the insertion/replay boundary.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Confirmed {
    pub event_id: Id,
    pub at_minute: i64,
    pub principal: u32,
    pub request: Request,
    pub app_id: Id,
    pub post_id: PostId,
    pub visibility: Visibility,
    pub parent_id: Option<Id>,
    pub depth: u8,
    pub new_post_id: Option<PostId>,
    pub remove_id: Option<Id>,
}

#[derive(Clone, Debug)]
struct Entry {
    event_id: Id,
    at_minute: i64,
    actor: Id,
    app: Id,
    post: PostId,
    kind: Kind,
    parent: Option<Id>,
    depth: u8,
    text: Option<String>,
    recipient: Option<Id>,
    child: Option<PostId>,
    source: Id,
    visibility: Visibility,
}
#[derive(Clone, Debug, Default)]
pub struct Index {
    last: Id,
    live: BTreeMap<Id, Entry>,
    by_post: BTreeMap<PostId, BTreeSet<Id>>,
    personal: BTreeMap<Id, BTreeSet<Id>>,
    unique: BTreeMap<(Id, PostId, Kind), Id>,
    publications: BTreeMap<PostId, Id>,
    receipts: BTreeMap<String, Id>,
}
impl Index {
    /// On retry the adapter loads exactly this row from the existing journal
    /// and compares principal + entire request before returning its receipt.
    pub fn receipt_id(&self, key: &str) -> Option<Id> {
        self.receipts.get(key).copied()
    }

    pub fn prepare(&self, g: &impl Gate, c: Context<'_>, r: &Request) -> Check<Confirmed> {
        use Kind::*;
        let actor = r.actor_account_id;
        let viewer = Some(actor);
        require(
            token(&r.world_id) && c.world_id == r.world_id && token(&r.request_id),
            "invalid_scope",
        )?;
        require(
            !self.receipts.contains_key(&r.request_id),
            "request_conflict",
        )?;
        require(
            c.revision >= self.last && c.revision == r.expected_revision && c.revision < MAX_ID,
            "stale_revision",
        )?;
        require(
            c.now >= 0
                && c.now <= MAX_ID as i64
                && valid(actor)
                && valid(r.target_id)
                && c.principal > 0
                && g.controls(c.principal, actor),
            "forbidden",
        )?;
        let account = g.profile(viewer, actor).ok_or("forbidden")?;
        require(
            account.account_id == actor
                && valid(account.app_id)
                && account.service_key != "r6_history",
            "forbidden",
        )?;
        let k = r.kind;
        let t = match k {
            Reply => Target::Comment,
            Delete => Target::Reaction,
            Follow | Unfollow => Target::Account,
            _ => Target::Post,
        };
        require(t == r.target_kind, "wrong_target")?;
        let p = &r.payload;
        require(
            p.recipient_account_id.is_some() == (k == Share)
                && p.source_account_id.is_some() == (k == Copy),
            "bad_address",
        )?;
        require(
            p.text.is_some() == matches!(k, Comment | Reply | Quote | Copy),
            "bad_text",
        )?;
        if let Some(s) = &p.text {
            require(
                !s.trim().is_empty()
                    && s.len() <= 4000
                    && s.chars().count() <= 1000
                    && !s.chars().any(|x| x.is_control() && x != '\n'),
                "bad_text",
            )?;
        }
        if matches!(k, Follow | Unfollow) {
            return Err("delegate_81");
        }
        let mut out = Confirmed {
            event_id: c.revision + 1,
            at_minute: c.now,
            principal: c.principal,
            request: r.clone(),
            app_id: account.app_id,
            post_id: 0,
            visibility: Visibility::Private,
            parent_id: None,
            depth: 0,
            new_post_id: None,
            remove_id: None,
        };

        // Revoking one's own reaction is allowed even after losing access.
        if k == Delete {
            let old = self
                .live
                .get(&r.target_id)
                .filter(|v| v.actor == actor && v.at_minute <= c.now)
                .ok_or("unavailable")?;
            out.remove_id = Some(old.event_id);
            out.post_id = old.post;
            return Ok(out);
        }
        if k == Reply {
            let old = self
                .live
                .get(&r.target_id)
                .filter(|v| matches!(v.kind, Comment | Reply) && v.at_minute <= c.now)
                .ok_or("unavailable")?;
            require(g.profile(viewer, old.actor).is_some(), "unavailable")?;
            require(old.depth < MAX_DEPTH, "depth_limit")?;
            out.post_id = old.post;
            out.parent_id = Some(old.event_id);
            out.depth = old.depth + 1;
        } else {
            out.post_id = r.target_id.try_into().map_err(|_| "wrong_target")?;
        }
        let key = match k {
            Like | Unlike => Some(Like),
            Save | Unsave => Some(Save),
            Repost | UndoRepost => Some(Repost),
            _ => None,
        };
        if let Some(flag) = key {
            let prev = self.unique.get(&(actor, out.post_id, flag));
            if k != flag {
                out.remove_id = Some(
                    *prev
                        .filter(|id| self.live[id].at_minute <= c.now)
                        .ok_or("not_active")?,
                );
                return Ok(out);
            }
            require(prev.is_none(), "already_active")?;
        }

        let mut source = actor;
        if let Some(id) = p.source_account_id {
            require(valid(id) && g.controls(c.principal, id), "forbidden")?;
            source = id
        }
        let (material, levels) = self
            .material(g, Some(source), out.post_id, c.now)
            .ok_or("unavailable")?;
        require(
            g.profile(Some(source), source)
                .is_some_and(|a| a.app_id == material.app_id),
            "wrong_service",
        )?;
        out.visibility = material.visibility;
        if matches!(k, Save | Share) {
            require(g.personal(actor), "personal_only")?;
        }
        match k {
            Share => {
                let to = p.recipient_account_id.unwrap();
                require(
                    valid(to)
                        && g.personal(to)
                        && to != actor
                        && g.profile(viewer, to)
                            .is_some_and(|a| a.app_id == account.app_id),
                    "bad_address",
                )?;
                out.visibility = Visibility::Private;
            }
            Save => out.visibility = Visibility::Private,
            Repost | Quote | Copy => {
                require(
                    material.visibility == Visibility::Public
                        && self.material(g, None, out.post_id, c.now).is_some(),
                    "not_public",
                )?;
                require(
                    (k == Copy) == (account.app_id != material.app_id),
                    "wrong_service",
                )?;
                // A repost is a pointer, never another post. No repost-of-repost chains.
                if k != Repost {
                    require(levels < MAX_ORIGINS, "origin_limit")?;
                    require(
                        matches!(account.service_key.as_str(), "x" | "threads" | "telegram")
                            && (k != Quote || account.service_key == "x"),
                        "unsupported_format",
                    )?;
                    let next = g
                        .next_post_id()
                        .filter(|id| *id > material.post_id && !self.publications.contains_key(id))
                        .ok_or("post_id")?;
                    out.new_post_id = Some(next);
                }
            }
            _ => {}
        }
        Ok(out)
    }

    /// Validate the journal event again before changing *any* index.
    pub fn apply(&mut self, g: &impl Gate, c: Context<'_>, e: &Confirmed) -> Check<()> {
        let expected = self.prepare(g, c, &e.request)?;
        require(&expected == e, "invalid_event")?;
        self.fold(e);
        Ok(())
    }
    // Caller inside this module may fold only the value just checked on that world.
    pub(crate) fn fold(&mut self, e: &Confirmed) {
        use Kind::*;
        self.last = e.event_id;
        let r = &e.request;
        self.receipts.insert(r.request_id.clone(), e.event_id);
        if let Some(id) = e.remove_id {
            let v = self.live.remove(&id).expect("checked entry");
            if let Some(child) = v.child {
                self.publications.remove(&child);
            }
            self.unique.remove(&(v.actor, v.post, v.kind));
            if matches!(v.kind, Share | Save) {
                self.personal.get_mut(&v.actor).unwrap().remove(&id);
                if let Some(to) = v.recipient {
                    self.personal.get_mut(&to).unwrap().remove(&id);
                }
            } else {
                self.by_post.get_mut(&v.post).unwrap().remove(&id);
            }
            return;
        }
        let v = Entry {
            event_id: e.event_id,
            actor: r.actor_account_id,
            app: e.app_id,
            post: e.post_id,
            kind: r.kind,
            at_minute: e.at_minute,
            parent: e.parent_id,
            depth: e.depth,
            text: r.payload.text.clone(),
            recipient: r.payload.recipient_account_id,
            child: e.new_post_id,
            source: r.payload.source_account_id.unwrap_or(r.actor_account_id),
            visibility: e.visibility,
        };
        if let Some(id) = v.child {
            self.publications.insert(id, v.event_id);
        }
        if matches!(v.kind, Like | Save | Repost) {
            self.unique.insert((v.actor, v.post, v.kind), v.event_id);
        }
        if matches!(v.kind, Share | Save) {
            self.personal.entry(v.actor).or_default().insert(v.event_id);
            if let Some(to) = v.recipient {
                self.personal.entry(to).or_default().insert(v.event_id);
            }
        } else {
            self.by_post.entry(v.post).or_default().insert(v.event_id);
        }
        self.live.insert(v.event_id, v);
    }
}
