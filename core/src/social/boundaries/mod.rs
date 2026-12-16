//! Access and quiet inbox for the fictional networks in one game save.
//! The only durable source is the engine journal. No query changes the world.
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

mod inbox;
pub use inbox::{Notice, NoticeKind, Pulse, Window};

pub type Id = u64;
pub type PostId = u32;
pub type Check<T> = Result<T, &'static str>;
const MAX: Id = (1 << 53) - 1;
const PAGE: usize = 50;
const DENY: &str = "unavailable";
fn id(x: Id) -> bool {
    (1..=MAX).contains(&x)
}
fn token(s: &str) -> bool {
    (1..=128).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._-:".contains(&c))
}
fn require(b: bool) -> Check<()> {
    if b { Ok(()) } else { Err(DENY) }
}

/// Provided only by the authenticated host for the current snapshot. Account
/// scopes, follow approvals, blocks and channel editors belong to #81.
pub trait Gate {
    fn world_id(&self) -> &str;
    fn revision(&self) -> Id;
    fn now(&self) -> i64;
    fn next_post(&self) -> Option<PostId>;
    fn controls(&self, principal: u32, account: Id) -> bool;
    /// Only live personal accounts may own inboxes or community roles.
    fn personal_app(&self, account: Id) -> Option<Id>;
    fn service_key(&self, app_id: Id) -> Option<&str>;
    /// Current and bidirectional. A private/inactive account is not discoverable.
    fn reachable(&self, viewer: Id, account: Id) -> bool;
    /// #81/#83 originals or derivatives, rechecking the whole chain for viewer.
    /// Groups below are resolved separately, never by a test-only authority.
    fn external(&self, viewer: Option<Id>, post: PostId) -> Option<Material>;
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub world_id: String,
    pub app_id: Id,
    pub post_id: PostId,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Material {
    pub post_id: PostId,
    pub app_id: Id,
    pub account_id: Id,
    pub format: String,
    pub created_minute: i64,
    pub visibility: String,
    pub text: String,
    pub origin_post_id: Option<PostId>,
    pub expires_minute: Option<i64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Target {
    Group,
    Post,
    Account,
    Notice,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(
    tag = "kind",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Command {
    CreateGroup {},
    Invite {
        account_id: Id,
    },
    Accept {},
    Decline {},
    GrantAdmin {
        account_id: Id,
    },
    RevokeAdmin {
        account_id: Id,
    },
    Transfer {
        account_id: Id,
    },
    Remove {
        account_id: Id,
    },
    Leave {},
    Dissolve {},
    CreateRoom {
        room_id: Id,
    },
    GrantRoom {
        room_id: Id,
        account_id: Id,
    },
    RevokeRoom {
        room_id: Id,
        account_id: Id,
    },
    /// Text XOR a pointer. Forwarding does not publish a copied excerpt.
    PublishGroup {
        group_id: Id,
        room_id: Option<Id>,
        text: Option<String>,
        origin: Option<Link>,
    },
    Mention {
        account_id: Id,
    },
    Hide {},
    Unhide {},
    Report {},
    Delete {},
    Notifications {
        enabled: bool,
    },
    Snooze {
        until_minute: i64,
    },
    Dismiss {},
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub expected_revision: Id,
    pub actor_account_id: Id,
    pub target_kind: Target,
    pub target_id: Id,
    #[serde(flatten)]
    pub command: Command,
}
/// Private engine event. No public serializer of State, reports, or membership.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Confirmed {
    pub event_id: Id,
    pub at_minute: i64,
    pub app_id: Id,
    pub principal: u32,
    /// Computed at acceptance, never sent to the person issuing the mention.
    alert: bool,
    pub request: Request,
}

#[derive(Clone, Debug)]
struct Group {
    app: Id,
    owner: Id,
    members: Set<Id>,
    admins: Set<Id>,
    invites: Map<Id, (Id, Id)>, // recipient -> (inviter, event)
    rooms: Map<Id, Set<Id>>,
}
impl Group {
    fn member(&self, g: &impl Gate, who: Id) -> bool {
        self.members.contains(&who)
            && g.personal_app(who) == Some(self.app)
            && g.personal_app(self.owner) == Some(self.app)
            && (who == self.owner || g.reachable(who, self.owner) && g.reachable(self.owner, who))
    }
    fn admin(&self, g: &impl Gate, who: Id) -> bool {
        self.member(g, who) && (who == self.owner || self.admins.contains(&who))
    }
    fn inside(&self, g: &impl Gate, who: Id, room: Option<Id>) -> bool {
        self.member(g, who)
            && room.is_none_or(|r| self.rooms.get(&r).is_some_and(|v| v.contains(&who)))
    }
    fn invited(&self, g: &impl Gate, who: Id) -> Option<Id> {
        let &(by, seq) = self.invites.get(&who)?;
        (self.admin(g, by)
            && g.personal_app(who) == Some(self.app)
            && g.reachable(who, by)
            && g.reachable(by, who)
            && g.reachable(who, self.owner)
            && g.reachable(self.owner, who))
        .then_some(seq)
    }
    fn remove(&mut self, who: Id) {
        self.members.remove(&who);
        self.admins.remove(&who);
        self.invites.retain(|to, (by, _)| *to != who && *by != who);
        for room in self.rooms.values_mut() {
            room.remove(&who);
        }
    }
}
#[derive(Clone, Debug)]
struct Message {
    post: Material,
    group: Id,
    room: Option<Id>,
}

#[derive(Clone, Debug, Default)]
pub struct State {
    world_id: Option<String>,
    groups: Map<Id, Group>,
    dissolved: Set<Id>,
    messages: Map<PostId, Message>,
    hidden: Set<(Id, PostId)>,
    deleted: Set<PostId>,
    reports: Set<(Id, PostId)>,
    mentions: Set<(Id, PostId, Id)>,
    inbox: inbox::Index,
}

impl State {
    /// Bind only when the first boundary event is committed. This leaves
    /// old saves untouched and prevents using a new world ID as a relabel.
    pub fn matches_world(&self, world: &str) -> bool {
        token(world) && self.world_id.as_deref().is_none_or(|id| id == world)
    }
    pub fn active(&self) -> bool {
        self.world_id.is_some()
    }
    /// Overlay for the original #81/#83 views as well as this module.
    pub fn permitted(&self, viewer: Option<Id>, post: PostId) -> bool {
        !self.deleted.contains(&post) && !viewer.is_some_and(|v| self.hidden.contains(&(v, post)))
    }
    fn group(&self, app: Id, group: Id) -> Check<&Group> {
        self.groups.get(&group).filter(|v| v.app == app).ok_or(DENY)
    }
    pub fn group_material(
        &self,
        g: &impl Gate,
        viewer: Option<Id>,
        post: PostId,
    ) -> Option<Material> {
        let who = viewer?;
        let msg = self.messages.get(&post)?;
        let p = &msg.post;
        let group = self.groups.get(&msg.group)?;
        if !self.matches_world(g.world_id())
            || !self.permitted(viewer, post)
            || !group.inside(g, who, msg.room)
            || p.created_minute > g.now()
            || !g.reachable(who, p.account_id)
        {
            return None;
        }
        if let Some(source) = p.origin_post_id {
            // Forward targets are strictly older, non-group sources; recheck
            // sender AND reader. The stored object never contains source text.
            for reader in [who, p.account_id] {
                if !self.permitted(Some(reader), source)
                    || g.external(Some(reader), source)?.app_id != p.app_id
                {
                    return None;
                }
            }
        }
        Some(p.clone())
    }
    /// Low-level handle for a trusted session, not an account ID from a URL.
    pub fn open(&self, g: &impl Gate, viewer: Option<Id>, link: &Link) -> Option<Material> {
        let post = link.post_id;
        if !self.matches_world(g.world_id())
            || link.world_id != g.world_id()
            || !id(link.app_id)
            || post == 0
            || !self.permitted(viewer, post)
            || viewer.is_some_and(|a| g.personal_app(a) != Some(link.app_id))
        {
            return None;
        }
        let p = if self.messages.contains_key(&post) {
            self.group_material(g, viewer, post)?
        } else {
            g.external(viewer, post)?
        };
        (p.post_id == post
            && p.app_id == link.app_id
            && p.created_minute <= g.now()
            && p.expires_minute.is_none_or(|t| g.now() < t))
        .then_some(p)
    }
    /// Search only the caller-supplied candidate IDs; no count of excluded hits.
    pub fn search(
        &self,
        g: &impl Gate,
        viewer: Option<Id>,
        app: Id,
        ids: &[PostId],
        query: &str,
    ) -> Vec<Material> {
        let q = query.trim().to_lowercase();
        let mut seen = Set::new();
        if q.is_empty() || q.len() > 512 {
            return vec![];
        }
        ids.iter()
            .take(512)
            .copied()
            .filter(|p| seen.insert(*p))
            .filter_map(|post_id| {
                self.open(
                    g,
                    viewer,
                    &Link {
                        world_id: g.world_id().into(),
                        app_id: app,
                        post_id,
                    },
                )
            })
            .filter(|p| p.text.to_lowercase().contains(&q))
            .take(PAGE)
            .collect()
    }
    /// Group moderators only see counts for material they can currently read.
    /// Outside groups the confidential referral is retained for moderation.
    pub fn reports_for(&self, g: &impl Gate, who: Id, post: PostId) -> Option<usize> {
        let msg = self.messages.get(&post)?;
        self.group_material(g, Some(who), post)?;
        self.groups
            .get(&msg.group)?
            .admin(g, who)
            .then(|| self.reports.iter().filter(|(_, p)| *p == post).count())
    }
}

impl State {
    /// Pure preflight. The host checks request_id uniqueness across #81/83/89
    /// in the shared registry and compares exact requests on lost responses.
    pub fn prepare(&self, g: &impl Gate, principal: u32, r: &Request) -> Check<Confirmed> {
        use Command::*;
        let who = r.actor_account_id;
        let app = g.personal_app(who).ok_or(DENY)?;
        require(principal != 0 && id(who) && id(app) && g.controls(principal, who))?;
        require(
            self.matches_world(&r.world_id)
                && r.world_id == g.world_id()
                && token(&r.request_id)
                && !r.request_id.starts_with("game83:")
                && g.revision() < MAX
                && r.expected_revision == g.revision()
                && (0..=MAX as i64).contains(&g.now())
                && id(r.target_id),
        )?;
        let target = r.target_id;
        let expected = match &r.command {
            PublishGroup { .. } | Mention { .. } | Hide {} | Unhide {} | Report {} | Delete {} => {
                Target::Post
            }
            Notifications { .. } => Target::Account,
            Snooze { .. } | Dismiss {} => Target::Notice,
            _ => Target::Group,
        };
        require(r.target_kind == expected)?;
        let post = if expected == Target::Post {
            PostId::try_from(target).map_err(|_| DENY)?
        } else {
            0
        };
        let link = Link {
            world_id: r.world_id.clone(),
            app_id: app,
            post_id: post,
        };
        let peer = |a: Id| {
            a != who
                && id(a)
                && g.personal_app(a) == Some(app)
                && g.reachable(who, a)
                && g.reachable(a, who)
        };
        match &r.command {
            CreateGroup {} => require(
                matches!(g.service_key(app), Some("telegram" | "discord"))
                    && !self.groups.contains_key(&target)
                    && !self.dissolved.contains(&target),
            )?,
            Invite { account_id: a } => {
                let group = self.group(app, target)?;
                require(
                    group.admin(g, who)
                        && peer(*a)
                        && !group.members.contains(a)
                        && group.invited(g, *a).is_none()
                        && g.reachable(group.owner, *a)
                        && g.reachable(*a, group.owner),
                )?;
            }
            Accept {} | Decline {} => require(self.group(app, target)?.invited(g, who).is_some())?,
            GrantAdmin { account_id: a }
            | RevokeAdmin { account_id: a }
            | Transfer { account_id: a } => {
                let group = self.group(app, target)?;
                require(group.owner == who && *a != who && group.members.contains(a))?;
                if matches!(r.command, RevokeAdmin { .. }) {
                    require(group.admins.contains(a))?;
                } else {
                    require(peer(*a) && group.member(g, *a))?;
                    if matches!(r.command, GrantAdmin { .. }) {
                        require(!group.admins.contains(a))?;
                    }
                }
            }
            Remove { account_id: a } => {
                let group = self.group(app, target)?;
                require(
                    group.admin(g, who)
                        && *a != who
                        && *a != group.owner
                        && (who == group.owner || !group.admins.contains(a))
                        && (group.members.contains(a) || group.invites.contains_key(a)),
                )?;
            }
            Leave {} => {
                let group = self.group(app, target)?;
                require(who != group.owner && group.members.contains(&who))?;
            }
            Dissolve {} => require(self.group(app, target)?.owner == who)?,
            CreateRoom { room_id: x } => {
                let group = self.group(app, target)?;
                require(
                    g.service_key(app) == Some("discord")
                        && group.admin(g, who)
                        && id(*x)
                        && !group.rooms.contains_key(x),
                )?;
            }
            GrantRoom {
                room_id: x,
                account_id: a,
            }
            | RevokeRoom {
                room_id: x,
                account_id: a,
            } => {
                let group = self.group(app, target)?;
                let members = group.rooms.get(x).ok_or(DENY)?;
                require(group.admin(g, who) && *a != who && members.contains(&who))?;
                if matches!(r.command, GrantRoom { .. }) {
                    require(peer(*a) && group.member(g, *a) && !members.contains(a))?;
                } else {
                    require(
                        members.contains(a)
                            && (*a != group.owner
                                && (!group.admins.contains(a) || who == group.owner)),
                    )?;
                }
            }
            PublishGroup {
                group_id,
                room_id,
                text,
                origin,
            } => {
                require(
                    self.group(app, *group_id)?.inside(g, who, *room_id)
                        && g.next_post() == Some(post)
                        && post < u32::MAX
                        && !self.messages.contains_key(&post)
                        && !self.deleted.contains(&post),
                )?;
                match (text, origin) {
                    (Some(body), None) => {
                        require(!body.trim().is_empty() && body.chars().count() <= 4096)?
                    }
                    (None, Some(src)) => require(
                        src.app_id == app
                            && src.post_id < post
                            && !self.messages.contains_key(&src.post_id)
                            && self.open(g, Some(who), src).is_some(),
                    )?,
                    _ => return Err(DENY),
                }
            }
            Mention { account_id: a } => {
                // Do not turn a mention into an oracle of the recipient's private rights.
                require(
                    peer(*a)
                        && self.open(g, Some(who), &link).is_some()
                        && !self.mentions.contains(&(who, post, *a)),
                )?;
            }
            Hide {} | Report {} => {
                let p = self.open(g, Some(who), &link).ok_or(DENY)?;
                if matches!(r.command, Report {}) {
                    require(p.account_id != who && !self.reports.contains(&(who, post)))?;
                }
            }
            Unhide {} => require(self.hidden.contains(&(who, post)))?,
            Delete {} => {
                let p = self.open(g, Some(who), &link).ok_or(DENY)?;
                // Derived posts use the source module's own delete protocol.
                require(if let Some(msg) = self.messages.get(&post) {
                    p.account_id == who || self.group(app, msg.group)?.admin(g, who)
                } else {
                    p.account_id == who && p.origin_post_id.is_none()
                })?;
            }
            Notifications { enabled } => {
                require(target == who && self.inbox.enabled(who) != *enabled)?
            }
            Snooze { .. } | Dismiss {} => {
                require(self.ticket(g, who, target).is_some())?;
                if let Snooze { until_minute } = r.command {
                    require(until_minute > g.now() && until_minute <= MAX as i64)?;
                }
            }
        }
        let alert = if let Mention { account_id } = r.command {
            self.open(g, Some(account_id), &link).is_some()
        } else {
            false
        };
        Ok(Confirmed {
            alert,
            event_id: g.revision() + 1,
            at_minute: g.now(),
            app_id: app,
            principal,
            request: r.clone(),
        })
    }
    /// For the real host, validation happens also on replay before any mutation.
    pub fn apply(&mut self, g: &impl Gate, e: &Confirmed) -> Check<()> {
        require(&self.prepare(g, e.principal, &e.request)? == e)?;
        self.fold(e);
        Ok(())
    }
    pub(crate) fn fold(&mut self, e: &Confirmed) {
        use Command::*;
        let r = &e.request;
        self.world_id.get_or_insert_with(|| r.world_id.clone());
        let who = r.actor_account_id;
        let target = r.target_id;
        let post = target as PostId;
        let seq = e.event_id;
        macro_rules! change {
            () => {
                self.groups.get_mut(&target).expect("validated group")
            };
        }
        match &r.command {
            CreateGroup {} => {
                self.groups.insert(
                    target,
                    Group {
                        owner: who,
                        app: e.app_id,
                        members: Set::from([who]),
                        admins: Set::new(),
                        invites: Map::new(),
                        rooms: Map::new(),
                    },
                );
            }
            Invite { account_id: a } => {
                change!().invites.insert(*a, (who, seq));
                self.inbox
                    .add(*a, NoticeKind::Invite, target, who, seq, e.at_minute);
            }
            Accept {} | Decline {} => {
                let group = change!();
                group.invites.remove(&who);
                if matches!(r.command, Accept {}) {
                    group.members.insert(who);
                }
                self.inbox.clear(who, NoticeKind::Invite, target);
            }
            GrantAdmin { account_id: a } => {
                change!().admins.insert(*a);
            }
            RevokeAdmin { account_id: a } => {
                let group = change!();
                group.admins.remove(a);
                group.invites.retain(|_, (by, _)| by != a);
            }
            Transfer { account_id: a } => {
                let group = change!();
                group.owner = *a;
                group.remove(who);
                group.admins.remove(a);
                group.invites.clear(); // no delegated pending invitations survive leadership change
            }
            Remove { account_id: a } => {
                change!().remove(*a);
            }
            Leave {} => {
                change!().remove(who);
            }
            Dissolve {} => {
                self.groups.remove(&target);
                self.dissolved.insert(target);
            }
            CreateRoom { room_id: x } => {
                change!().rooms.insert(*x, Set::from([who]));
            }
            GrantRoom {
                room_id: x,
                account_id: a,
            } => {
                change!().rooms.get_mut(x).unwrap().insert(*a);
            }
            RevokeRoom {
                room_id: x,
                account_id: a,
            } => {
                change!().rooms.get_mut(x).unwrap().remove(a);
            }
            PublishGroup {
                group_id,
                room_id,
                text,
                origin,
            } => {
                self.messages.insert(
                    post,
                    Message {
                        group: *group_id,
                        room: *room_id,
                        post: Material {
                            post_id: post,
                            account_id: who,
                            app_id: e.app_id,
                            format: "short_text".into(),
                            created_minute: e.at_minute,
                            visibility: "group".into(),
                            text: text.clone().unwrap_or_default(),
                            origin_post_id: origin.as_ref().map(|l| l.post_id),
                            expires_minute: None,
                        },
                    },
                );
            }
            Mention { account_id: a } => {
                self.mentions.insert((who, post, *a));
                if e.alert {
                    self.inbox
                        .add(*a, NoticeKind::Mention, target, who, seq, e.at_minute);
                }
            }
            Hide {} => {
                self.hidden.insert((who, post));
            }
            Unhide {} => {
                self.hidden.remove(&(who, post));
            }
            Report {} => {
                self.reports.insert((who, post));
            }
            Delete {} => {
                self.deleted.insert(post);
                self.messages.remove(&post);
            }
            Notifications { enabled } => self.inbox.enable(who, *enabled),
            Snooze { until_minute } => self.inbox.act(who, target, Some(*until_minute)),
            Dismiss {} => self.inbox.act(who, target, None),
        }
    }
}

impl State {
    pub fn group_author(&self, p: PostId) -> Option<Id> {
        self.messages.get(&p).map(|m| m.post.account_id)
    }
    /// Applying #81 block revokes owner/member grants and outstanding direct
    /// invitations. Unblocking is not implicit readmission.
    pub fn block(&mut self, a: Id, b: Id) {
        for group in self.groups.values_mut() {
            if group.owner == a {
                group.remove(b);
            } else if group.owner == b {
                group.remove(a);
            } else {
                group
                    .invites
                    .retain(|to, (by, _)| !((*to == a && *by == b) || (*to == b && *by == a)));
            }
        }
    }
}
