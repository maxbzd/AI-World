//! Per-world accounts. Writes go through one checked, conditional INSERT into the
//! existing journal. This module is inert until the host opts in on a test copy.
mod archive;
mod read;
mod types;

use crate::{
    events::Event,
    model::{PostId, ResidentId},
    rng::{fnv1a, mix},
    sim::Sim,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
pub use read::{Role, View};
use std::collections::{BTreeMap, BTreeSet};
pub use types::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Edge {
    seq: Id,
    minute: i64,
}

#[derive(Clone, Debug)]
struct Node {
    id: Id,
    app: Id,
    owner: Owner,
    owner_id: u32,
    details: Details,
    status: Status,
    created: Option<i64>,
    last_activity: Option<i64>,
    editors: BTreeSet<ResidentId>,
    incoming: BTreeMap<Id, Edge>,
    outgoing: BTreeMap<Id, Edge>,
    requests: BTreeMap<Id, Edge>,
    sent: BTreeSet<Id>,
    blocked: BTreeSet<Id>,
    posts: BTreeMap<PostId, Material>,
}
impl Node {
    fn new(
        id: Id,
        app: Id,
        owner: Owner,
        owner_id: u32,
        details: Details,
        created: Option<i64>,
    ) -> Self {
        Self {
            id,
            app,
            owner,
            owner_id,
            details,
            status: Status::Live,
            created,
            last_activity: None,
            editors: BTreeSet::new(),
            incoming: BTreeMap::new(),
            outgoing: BTreeMap::new(),
            requests: BTreeMap::new(),
            sent: BTreeSet::new(),
            blocked: BTreeSet::new(),
            posts: BTreeMap::new(),
        }
    }
    fn open(&self, w: &World) -> bool {
        self.status == Status::Live
            && (self.owner != Owner::Business
                || w.businesses.get(&self.owner_id).is_some_and(|b| b.open))
    }
    fn owner_is(&self, w: &World, principal: ResidentId) -> bool {
        controls(w, principal, self.owner, self.owner_id)
    }
    fn blocked_by(&self, other: &Node) -> bool {
        self.blocked.contains(&other.id) || other.blocked.contains(&self.id)
    }
}

fn controls(w: &World, principal: ResidentId, owner: Owner, owner_id: u32) -> bool {
    match owner {
        Owner::Resident => owner_id == principal,
        Owner::Business => w
            .businesses
            .get(&owner_id)
            .is_some_and(|b| b.open && b.owner == principal),
        Owner::System => false,
    }
}

#[derive(Clone, Debug, Default)]
pub struct Registry {
    // Fold position, not an independent clock or journal. Empty on a new World.
    revision: Id,
    nodes: BTreeMap<Id, Node>,
    handles: BTreeMap<(Id, String), Id>,
    // Only the location of a receipt. Exact request bytes/fields live in SQLite.
    receipts: BTreeMap<String, Id>,
    fingerprint: Option<Id>,
    // Never serialized. Building a historical index is an explicit session decision.
    session: Option<Box<archive::Session>>,
}

pub(super) fn token(s: &str) -> bool {
    (1..=128).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-' | b'.' | b':'))
}
pub type Check<T> = std::result::Result<T, &'static str>;
fn require(ok: bool, code: &'static str) -> Check<()> {
    if ok { Ok(()) } else { Err(code) }
}

impl Registry {
    pub(crate) fn digest(&self, old: Id) -> Id {
        self.fingerprint.map_or(old, |f| mix(old, f))
    }
    pub(crate) fn advance(&mut self) {
        self.revision += 1;
    }
    fn validate(&self, w: &World, principal: ResidentId, r: &Request) -> Check<Id> {
        use Command::*;
        require(token(&r.request_id) && token(&r.world_id), "invalid_scope")?;
        require(
            !self.receipts.contains_key(&r.request_id),
            "request_conflict",
        )?;
        require(
            self.revision == r.expected_revision && self.revision < MAX_ID,
            "stale_revision",
        )?;
        require(
            principal != 0 && w.residents.get(&principal).is_some_and(|p| p.alive),
            "forbidden",
        )?;
        let target = r.target_id;
        require((1..ARCHIVE_OFFSET).contains(&target), "invalid_target")?;
        if let CreateAccount {
            app_id,
            owner_kind,
            owner_id,
            details,
        } = &r.command
        {
            require(
                r.actor_account_id.is_none()
                    && r.target_kind == Target::Account
                    && (1..HISTORY).contains(app_id),
                "invalid_registration",
            )?;
            require(controls(w, principal, *owner_kind, *owner_id), "forbidden")?;
            let handle = details.normalized().ok_or("invalid_profile")?;
            require(
                !self.nodes.contains_key(&target) && !self.handles.contains_key(&(*app_id, handle)),
                "already_reserved",
            )?;
            return Ok(*app_id);
        }
        let actor = r
            .actor_account_id
            .and_then(|id| self.nodes.get(&id))
            .filter(|a| a.open(w))
            .ok_or("forbidden")?;
        let owner = actor.owner_is(w, principal);
        require(
            owner || actor.editors.contains(&principal) && matches!(r.command, Publish { .. }),
            "forbidden",
        )?;
        match &r.command {
            CreateAccount { .. } => unreachable!(),
            EditAccount { details } => {
                require(
                    r.target_kind == Target::Account && target == actor.id,
                    "wrong_target",
                )?;
                let h = details.normalized().ok_or("invalid_profile")?;
                require(
                    self.handles
                        .get(&(actor.app, h))
                        .is_none_or(|id| *id == actor.id),
                    "already_reserved",
                )?;
            }
            GrantEditor {} | RevokeEditor {} => {
                let id = ResidentId::try_from(target).map_err(|_| "invalid_target")?;
                require(
                    r.target_kind == Target::Resident && id != principal,
                    "wrong_target",
                )?;
                match &r.command {
                    GrantEditor {} => require(
                        w.residents.get(&id).is_some_and(|p| p.alive)
                            && !actor.editors.contains(&id),
                        "invalid_editor",
                    )?,
                    _ => require(actor.editors.contains(&id), "invalid_editor")?,
                }
            }
            Close {} => require(
                r.target_kind == Target::Account && target == actor.id,
                "wrong_target",
            )?,
            Publish {
                format,
                visibility,
                text,
            } => {
                require(
                    r.target_kind == Target::Post
                        && w.post_count < u32::MAX - 1
                        && target == u64::from(w.next_post_id()),
                    "invalid_post_id",
                )?;
                require(
                    service(actor.app).is_some_and(|s| s.capabilities.contains(&format.key()))
                        && !text.trim().is_empty()
                        && text.chars().count() <= 4096
                        && *visibility != Visibility::Group,
                    "invalid_material",
                )?;
            }
            cmd => {
                require(
                    r.target_kind == Target::Account && target != actor.id,
                    "wrong_target",
                )?;
                let peer = self
                    .nodes
                    .get(&target)
                    .filter(|n| n.open(w) && n.app == actor.app)
                    .ok_or("unavailable")?;
                if !matches!(cmd, Block {} | Unblock {}) {
                    require(!actor.blocked_by(peer), "unavailable")?;
                }
                let free = !actor.outgoing.contains_key(&target) && !actor.sent.contains(&target);
                match cmd {
                    Follow {} | FollowRequest {} => {
                        // A private account has no discoverable identity with which
                        // an owner could review, block or remove a pending request.
                        require(
                            actor.details.visibility != Visibility::Private,
                            "private_actor",
                        )?;
                        require(
                            free && !(actor.owner == peer.owner && actor.owner_id == peer.owner_id),
                            "already_linked",
                        )?;
                        require(
                            peer.details.visibility
                                == if matches!(cmd, Follow {}) {
                                    Visibility::Public
                                } else {
                                    Visibility::Followers
                                },
                            "unavailable",
                        )?;
                    }
                    Unfollow {} => require(!free, "not_linked")?,
                    Approve {} | Reject {} => {
                        require(actor.requests.contains_key(&target), "not_requested")?
                    }
                    Revoke {} => require(actor.incoming.contains_key(&target), "not_linked")?,
                    Block {} => require(!actor.blocked.contains(&target), "already_blocked")?,
                    Unblock {} => require(actor.blocked.contains(&target), "not_blocked")?,
                    _ => unreachable!(),
                }
            }
        }
        Ok(actor.app)
    }

    fn get_mut(&mut self, id: Id) -> &mut Node {
        self.nodes.get_mut(&id).expect("checked account")
    }
    fn unlink(&mut self, from: Id, to: Id) {
        let a = self.get_mut(from);
        a.outgoing.remove(&to);
        a.sent.remove(&to);
        let b = self.get_mut(to);
        b.incoming.remove(&from);
        b.requests.remove(&from);
    }
    fn disconnect(&mut self, id: Id, outbound: bool) {
        let n = &self.nodes[&id];
        let inbound: Vec<_> = n
            .incoming
            .keys()
            .chain(n.requests.keys())
            .copied()
            .collect();
        for peer in inbound {
            self.unlink(peer, id);
        }
        if outbound {
            let n = &self.nodes[&id];
            let targets: Vec<_> = n.outgoing.keys().chain(n.sent.iter()).copied().collect();
            for peer in targets {
                self.unlink(id, peer);
            }
        }
    }
    fn commit(&mut self, c: &Confirmed) {
        use Command::*;
        let r = &c.request;
        let target = r.target_id;
        let actor = r.actor_account_id.unwrap_or(target);
        let edge = Edge {
            seq: c.event_id,
            minute: c.at_minute,
        };
        self.receipts.insert(r.request_id.clone(), c.event_id);
        self.fingerprint = Some(mix(
            self.fingerprint.unwrap_or(0),
            fnv1a(&serde_json::to_vec(c).expect("serializable receipt")),
        ));
        match &r.command {
            CreateAccount {
                app_id,
                owner_kind,
                owner_id,
                details,
            } => {
                let mut p = details.clone();
                p.handle = details.normalized().expect("validated handle");
                self.handles.insert((*app_id, p.handle.clone()), actor);
                self.nodes.insert(
                    actor,
                    Node::new(actor, *app_id, *owner_kind, *owner_id, p, Some(c.at_minute)),
                );
            }
            EditAccount { details } => {
                let current = &self.nodes[&actor].details;
                self.handles.remove(&(c.app_id, current.handle.clone()));
                let mut p = details.clone();
                p.handle = details.normalized().expect("validated handle");
                self.handles.insert((c.app_id, p.handle.clone()), actor);
                if current.visibility != p.visibility {
                    match p.visibility {
                        Visibility::Public => {
                            // Keep approved readers. Do not silently convert requests.
                            let pending: Vec<_> =
                                self.nodes[&actor].requests.keys().copied().collect();
                            for requester in pending {
                                self.unlink(requester, actor);
                            }
                        }
                        // A previously public link is not approval for a closed account.
                        Visibility::Followers => self.disconnect(actor, false),
                        Visibility::Private | Visibility::Group => self.disconnect(actor, true),
                    }
                }
                self.get_mut(actor).details = p;
            }
            GrantEditor {} => {
                self.get_mut(actor).editors.insert(target as u32);
            }
            RevokeEditor {} => {
                self.get_mut(actor).editors.remove(&(target as u32));
            }
            Close {} => {
                self.disconnect(actor, true);
                self.get_mut(actor).status = Status::Closed;
            }
            Follow {} | Approve {} => {
                let (from, to) = if matches!(r.command, Follow {}) {
                    (actor, target)
                } else {
                    (target, actor)
                };
                self.unlink(from, to);
                self.get_mut(from).outgoing.insert(to, edge);
                self.get_mut(to).incoming.insert(from, edge);
            }
            FollowRequest {} => {
                self.get_mut(actor).sent.insert(target);
                self.get_mut(target).requests.insert(actor, edge);
            }
            Unfollow {} => self.unlink(actor, target),
            Reject {} | Revoke {} => self.unlink(target, actor),
            Block {} => {
                self.unlink(actor, target);
                self.unlink(target, actor);
                self.get_mut(actor).blocked.insert(target);
            }
            Unblock {} => {
                self.get_mut(actor).blocked.remove(&target);
            }
            Publish {
                format,
                visibility,
                text,
            } => {
                let id = target as PostId;
                self.get_mut(actor).posts.insert(
                    id,
                    Material {
                        post_id: id,
                        app_id: c.app_id,
                        account_id: actor,
                        format: *format,
                        created_minute: c.at_minute,
                        visibility: *visibility,
                        text: text.clone(),
                        origin_post_id: None,
                        expires_minute: (*format == Format::Story)
                            .then(|| c.at_minute + MIN_PER_DAY),
                        estimated_likes: None,
                        estimated_comments: None,
                    },
                );
            }
        }
        self.get_mut(actor).last_activity = Some(c.at_minute);
    }
}

impl Confirmed {
    pub(crate) fn check(&self, w: &World, seq: i64, t: SimTime) -> Result<()> {
        ensure!(
            self.event_id == seq as Id
                && self.event_id == w.social_registry.revision + 1
                && self.at_minute == t.0
                && t >= w.start
                && t <= SimTime::from_ymd(9999, 12, 31)
                && w.social_registry.validate(w, self.principal, &self.request) == Ok(self.app_id),
            "invalid account event #{seq}"
        );
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, t: SimTime) -> bool {
        if self.check(w, self.event_id as i64, t).is_err() {
            return false;
        }
        if matches!(self.request.command, Command::Publish { .. }) {
            w.post_count = self.request.target_id as PostId;
        }
        w.social_registry.commit(self);
        true
    }
}

impl Sim {
    /// Call only on an authenticated host's explicit choice. No UI action invokes this.
    pub fn social_change(&mut self, principal: ResidentId, r: Request) -> Result<Receipt> {
        let registry = &self.world.social_registry;
        let deny = |code| Ok(Receipt::new(registry.revision, Some(code)));
        let Some(session) = registry.session.as_ref() else {
            return deny("off");
        };
        if session.id != r.world_id {
            return deny("wrong_world");
        }
        if let Some(&seq) = registry.receipts.get(&r.request_id) {
            if let Event::SocialV7 { record } = self.store.social_event(seq)?
                && record.principal == principal
                && record.request == r
            {
                return Ok(Receipt::new(seq, None));
            }
            return deny("request_conflict");
        }
        let app_id = match registry.validate(&self.world, principal, &r) {
            Ok(app_id) => app_id,
            Err(code) => return deny(code),
        };
        let t = self.world.now;
        let event_id = registry.revision + 1;
        let record = Box::new(Confirmed {
            event_id,
            at_minute: t.0,
            principal,
            request: r,
            app_id,
        });
        record.check(&self.world, event_id as i64, t)?;
        let event = Event::SocialV7 { record };
        if !self.store.append_social(t, registry.revision, &event)? {
            return deny("stale_revision");
        }
        self.world.apply(t, &event);
        self.stats.events += 1;
        Ok(Receipt::new(event_id, None))
    }
}

impl World {
    /// Pure preflight of a *new* intent for an already authenticated principal.
    /// The write path rechecks it; exact retries use the original SQLite receipt.
    pub fn validate_social(&self, principal: ResidentId, r: &Request) -> Check<Id> {
        let reg = &self.social_registry;
        let session = reg.session.as_ref().ok_or("off")?;
        require(session.id == r.world_id, "wrong_world")?;
        reg.validate(self, principal, r)
    }

    /// Optional full diagnostic, not called during projection. O((V+E+P) log V)
    /// on existing records, never on the set of possible resident pairs.
    pub fn audit_social(&self) -> Result<()> {
        let reg = &self.social_registry;
        ensure!(reg.handles.len() == reg.nodes.len(), "handle count");
        let mut posts = BTreeSet::new();
        let mut receipts = BTreeSet::new();
        for seq in reg.receipts.values() {
            ensure!(
                *seq > 0 && *seq <= reg.revision && receipts.insert(*seq),
                "receipt index"
            );
        }
        for (id, n) in &reg.nodes {
            ensure!(
                *id == n.id
                    && (1..ARCHIVE_OFFSET).contains(id)
                    && reg.handles.get(&(n.app, n.details.handle.clone())) == Some(id),
                "account index"
            );
            ensure!(
                n.details.normalized().as_ref() == Some(&n.details.handle),
                "noncanonical handle"
            );
            if n.status == Status::Closed || n.details.visibility == Visibility::Private {
                ensure!(
                    n.incoming.is_empty()
                        && n.outgoing.is_empty()
                        && n.requests.is_empty()
                        && n.sent.is_empty(),
                    "inaccessible edge"
                );
            }
            for (reader, e) in &n.incoming {
                ensure!(
                    reg.nodes.get(reader).and_then(|r| r.outgoing.get(id)) == Some(e),
                    "missing outbound"
                );
            }
            for (author, e) in &n.outgoing {
                let peer = reg
                    .nodes
                    .get(author)
                    .ok_or_else(|| anyhow::anyhow!("missing target"))?;
                ensure!(
                    n.app == peer.app
                        && id != author
                        && !n.blocked_by(peer)
                        && peer.incoming.get(id) == Some(e)
                        && receipts.contains(&e.seq),
                    "invalid follow"
                );
            }
            for (reader, e) in &n.requests {
                let a = reg
                    .nodes
                    .get(reader)
                    .ok_or_else(|| anyhow::anyhow!("missing applicant"))?;
                ensure!(
                    n.details.visibility == Visibility::Followers
                        && a.app == n.app
                        && !a.blocked_by(n)
                        && !n.incoming.contains_key(reader)
                        && a.sent.contains(id)
                        && receipts.contains(&e.seq),
                    "invalid application"
                );
            }
            for peer in &n.sent {
                ensure!(
                    reg.nodes
                        .get(peer)
                        .is_some_and(|b| b.requests.contains_key(id)),
                    "orphan application"
                );
            }
            for (&post_id, p) in &n.posts {
                ensure!(
                    post_id == p.post_id
                        && p.app_id == n.app
                        && p.account_id == *id
                        && post_id <= self.post_count
                        && posts.insert(post_id),
                    "post collision"
                );
            }
        }
        if let Some(session) = &reg.session {
            for n in session.archive.values() {
                ensure!(
                    n.id == historical_id(n.owner_id) && n.app == HISTORY,
                    "invalid history"
                );
                for id in n.posts.keys() {
                    ensure!(posts.insert(*id), "archive collision");
                }
                for (target, e) in &n.outgoing {
                    ensure!(
                        session
                            .archive
                            .get(target)
                            .and_then(|p| p.incoming.get(&n.id))
                            == Some(e),
                        "broken archive edge"
                    );
                }
            }
        }
        Ok(())
    }
}
