//! Read-only, viewer-specific projections. No counters or links are materialized
//! from similarity of names. Reauthorize before reading even a previously shared ID.
use super::*;
use serde::{Deserialize, Serialize};

/// A keyset position, not a grant. Do not trust any field when it comes back.
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Cursor {
    world: String,
    viewer: Option<Id>,
    profile: Id,
    tab: Tab,
    revision: Id,
    at: i64,
    before: Id,
}

pub struct View<'a> {
    w: &'a World,
    registry: &'a Registry,
    session: &'a archive::Session,
    viewer: Option<&'a Node>,
}

impl Sim {
    /// Request boundary for saved games. A second process may have revoked a
    /// link since this Sim was opened. Refuse to expose a stale snapshot.
    pub fn checked_social_view(&self, viewer: Viewer) -> Result<Option<View<'_>>> {
        let reg = &self.world.social_registry;
        if reg.session.is_none() {
            return Ok(None);
        }
        ensure!(
            self.store.social_head(reg.revision, self.world.now)?,
            "stale world; reopen before reading"
        );
        Ok(self.world.social_view(viewer))
    }
}

impl World {
    /// Pure projection of *this snapshot*. External readers should acquire a
    /// fresh view via Sim::checked_social_view for every request.
    pub fn social_view(&self, viewer: Viewer) -> Option<View<'_>> {
        let registry = &self.social_registry;
        let session = registry.session.as_ref()?;
        let viewer = match viewer {
            Viewer::Observer => None,
            Viewer::As { resident, account } => {
                let n = registry.nodes.get(&account)?;
                if !self.residents.get(&resident)?.alive
                    || !n.open(self)
                    || !n.owner_is(self, resident)
                {
                    return None;
                }
                Some(n)
            }
        };
        Some(View {
            w: self,
            registry,
            session,
            viewer,
        })
    }
}

impl<'a> View<'a> {
    pub fn revision(&self) -> Id {
        self.registry.revision
    }
    pub fn apps(&self) -> Vec<App> {
        let end = if self
            .session
            .archive
            .values()
            .any(|a| self.historical_visible(a))
        {
            HISTORY
        } else {
            HISTORY - 1
        };
        (1..=end).filter_map(service).collect()
    }
    fn historical_visible(&self, a: &Node) -> bool {
        let now = self.w.now.0;
        a.posts.values().any(|p| p.created_minute <= now)
            || a.incoming
                .values()
                .chain(a.outgoing.values())
                .any(|e| e.minute <= now)
    }
    fn node(&self, id: Id) -> Option<&'a Node> {
        let n = if id > ARCHIVE_OFFSET {
            self.session
                .archive
                .get(&id)
                .filter(|n| self.historical_visible(n))?
        } else {
            self.registry.nodes.get(&id)?
        };
        if !n.open(self.w) || self.viewer.is_some_and(|v| v.blocked_by(n)) {
            None
        } else {
            Some(n)
        }
    }
    fn mine(&self, n: &Node) -> bool {
        self.viewer.is_some_and(|v| v.id == n.id)
    }
    fn access(&self, n: &Node, visibility: Visibility) -> bool {
        // A channel owner is not necessarily inside a particular room.
        // Until the group authority is connected, never authorize this scope.
        if visibility == Visibility::Group {
            return false;
        }
        if self.mine(n) {
            return true;
        }
        match visibility {
            Visibility::Public => true,
            Visibility::Followers => self
                .viewer
                .is_some_and(|v| v.app == n.app && n.incoming.contains_key(&v.id)),
            Visibility::Group | Visibility::Private => false,
        }
    }
    pub fn can_read(&self, app_id: Id, account_id: Id, visibility: Visibility) -> bool {
        self.node(account_id).is_some_and(|n| {
            n.app == app_id && self.access(n, n.details.visibility) && self.access(n, visibility)
        })
    }
    fn visible_post(&self, n: &Node, p: &Material) -> bool {
        p.created_minute <= self.w.now.0
            && p.expires_minute.is_none_or(|end| self.w.now.0 < end)
            && self.can_read(p.app_id, n.id, p.visibility)
    }
    pub fn material(&self, app_id: Id, account_id: Id, post_id: PostId) -> Option<&'a Material> {
        let n = self.node(account_id)?;
        n.posts
            .get(&post_id)
            .filter(|p| p.app_id == app_id && self.visible_post(n, p))
    }
    fn card(&self, n: &Node) -> Account {
        let p = &n.details;
        let full = self.access(n, p.visibility);
        let show_owner = full && (self.mine(n) || p.disclose_owner);
        let name = if n.app == HISTORY {
            self.w
                .residents
                .get(&n.owner_id)
                .map_or_else(|| p.handle.clone(), |r| r.name.clone())
        } else {
            p.display_name.clone()
        };
        Account {
            account_id: n.id,
            app_id: n.app,
            owner_kind: show_owner.then_some(n.owner),
            owner_id: show_owner.then_some(n.owner_id),
            handle: p.handle.clone(),
            display_name: name,
            bio: full.then(|| p.bio.clone()),
            visibility: p.visibility,
            status: n.status,
            created_minute: n.created,
        }
    }
    pub fn account(&self, id: Id) -> Option<Account> {
        let n = self.node(id)?;
        if n.details.visibility == Visibility::Private && !self.mine(n) {
            return None;
        }
        Some(self.card(n))
    }
    /// Public, consented links only. This cannot be used for discovering hidden aliases.
    pub fn disclosed(
        &self,
        owner: Owner,
        id: u32,
        before: Option<Id>,
        limit: usize,
    ) -> Vec<Account> {
        let before = before.unwrap_or(MAX_ID + 1);
        self.session
            .archive
            .range(..before)
            .rev()
            .chain(self.registry.nodes.range(..before).rev())
            .filter(|(_, n)| {
                n.owner == owner
                    && n.owner_id == id
                    && n.details.disclose_owner
                    && n.details.visibility == Visibility::Public
            })
            .filter_map(|(id, _)| self.account(*id))
            .take(limit.min(MAX_PAGE))
            .collect()
    }
    fn current(&self, id: Id, e: &Edge) -> bool {
        e.minute <= self.w.now.0 && self.node(id).is_some()
    }
    fn counters(&self, n: &Node) -> Counters {
        let now = self.w.now.0;
        let known = n
            .incoming
            .iter()
            .filter(|(id, e)| self.current(**id, e))
            .count();
        let following = n
            .outgoing
            .iter()
            .filter(|(id, e)| self.current(**id, e))
            .count();
        let old = n.app == HISTORY;
        let external = if old
            && n.posts.values().all(|p| p.created_minute <= now)
            && n.incoming.values().all(|e| e.minute <= now)
        {
            self.w
                .residents
                .get(&n.owner_id)
                .and_then(|p| p.followers.checked_sub(known as u32))
        } else {
            None
        };
        let active = |days| {
            self.mine(n).then(|| {
                (!old).then(|| {
                    n.incoming
                        .keys()
                        .filter_map(|id| self.node(*id))
                        .filter(|a| {
                            a.owner == Owner::Resident
                                && a.last_activity
                                    .is_some_and(|t| t > now - days * MIN_PER_DAY && t <= now)
                        })
                        .map(|a| a.owner_id)
                        .collect::<BTreeSet<_>>()
                        .len()
                })
            })
        };
        Counters {
            account_id: n.id,
            followers_known: known,
            following_known: following,
            followers_external_estimate: external,
            estimate_source: external.map(|_| "r6_total_minus_known"),
            active_7d: active(7),
            active_30d: active(30),
            as_of_minute: now,
        }
    }
    /// Aggregate across accounts controlled by this owner. Never reveal the
    /// identities used for deduplication or attribute a business to its operator.
    pub fn audience(&self, ids: &[Id]) -> Check<Audience> {
        let viewer = self.viewer.ok_or("forbidden")?;
        require(!ids.is_empty() && ids.len() <= MAX_PAGE, "invalid_scope")?;
        let mut residents = BTreeSet::new();
        let mut links = 0;
        let mut organization_links = 0;
        for id in ids.iter().collect::<BTreeSet<_>>() {
            let n = self.node(*id).ok_or("unavailable")?;
            require(
                n.owner == viewer.owner && n.owner_id == viewer.owner_id,
                "forbidden",
            )?;
            for (reader, edge) in &n.incoming {
                if edge.minute > self.w.now.0 {
                    continue;
                }
                // No identities leave this aggregate, including undisclosed aliases.
                let Some(a) = self
                    .registry
                    .nodes
                    .get(reader)
                    .or_else(|| self.session.archive.get(reader))
                else {
                    continue;
                };
                if !a.open(self.w) {
                    continue;
                }
                links += 1;
                if a.owner == Owner::Resident {
                    residents.insert(a.owner_id);
                } else {
                    organization_links += 1;
                }
            }
        }
        Ok(Audience {
            links,
            unique_known: residents.len(),
            organization_links,
            unique_total: None,
        })
    }

    pub fn profile(&self, id: Id, tab: Tab, cursor: Option<&str>, limit: usize) -> Check<Page> {
        require((1..=MAX_PAGE).contains(&limit), "invalid_limit")?;
        let account = self.account(id).ok_or("unavailable")?;
        let n = self.node(id).ok_or("unavailable")?;
        let viewer = self.viewer.map(|v| v.id);
        let now = self.w.now.0;
        let revision = self.revision();
        let mut pos = if let Some(raw) = cursor {
            require(raw.len() <= 1024, "invalid_cursor")?;
            let c: Cursor = serde_json::from_str(raw).map_err(|_| "invalid_cursor")?;
            require(
                c.world == self.session.id
                    && c.viewer == viewer
                    && c.profile == id
                    && c.tab == tab
                    && c.revision <= revision
                    && (self.w.start.0..=now).contains(&c.at)
                    && (1..=MAX_ID).contains(&c.before),
                "invalid_cursor",
            )?;
            c
        } else {
            Cursor {
                world: self.session.id.clone(),
                viewer,
                profile: id,
                tab,
                revision,
                at: now,
                before: MAX_ID + 1,
            }
        };
        let mut p = Page {
            account,
            counters: None,
            tab,
            posts: vec![],
            accounts: vec![],
            next_cursor: None,
            revision,
        };
        if !self.access(n, n.details.visibility) {
            require(cursor.is_none() && tab == Tab::Posts, "unavailable")?;
            return Ok(p);
        }
        p.counters = Some(self.counters(n));
        let next = if tab == Tab::Posts {
            let bound = pos.before.min(u32::MAX as u64) as u32;
            p.posts = n
                .posts
                .range(..bound)
                .rev()
                .map(|(_, p)| p)
                .filter(|p| p.created_minute <= pos.at && self.visible_post(n, p))
                .take(limit + 1)
                .cloned()
                .collect();
            if p.posts.len() > limit {
                p.posts.pop();
                p.posts.last().map(|p| Id::from(p.post_id))
            } else {
                None
            }
        } else {
            let edges = match tab {
                Tab::Followers => &n.incoming,
                Tab::Following => &n.outgoing,
                Tab::Requests if self.mine(n) => &n.requests,
                _ => return Err("forbidden"),
            };
            p.accounts = edges
                .range(..pos.before)
                .rev()
                .filter(|(_, e)| e.seq <= pos.revision && e.minute <= pos.at)
                .filter_map(|(id, _)| self.account(*id))
                .take(limit + 1)
                .collect();
            if p.accounts.len() > limit {
                p.accounts.pop();
                p.accounts.last().map(|a| a.account_id)
            } else {
                None
            }
        };
        if let Some(before) = next {
            pos.before = before;
            p.next_cursor = Some(serde_json::to_string(&pos).expect("cursor"));
        }
        Ok(p)
    }
}

/// Internal delegation for the trusted identity module, never a list of
/// pseudonym owners in a public response. Editors may submit Publish only.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Owner,
    Editor,
}

impl Sim {
    /// Like checked_social_view, this refuses stale snapshots. The principal
    /// must come from the host, not an untrusted search query.
    pub fn social_role(
        &self,
        world_id: &str,
        principal: ResidentId,
        app_id: Id,
        account_id: Id,
    ) -> Result<Option<Role>> {
        let Some(view) = self.checked_social_view(Viewer::Observer)? else {
            return Ok(None);
        };
        if view.session.id != world_id
            || !self
                .world
                .residents
                .get(&principal)
                .is_some_and(|p| p.alive)
        {
            return Ok(None);
        }
        let Some(n) = view
            .registry
            .nodes
            .get(&account_id)
            .filter(|n| n.app == app_id && n.open(&self.world))
        else {
            return Ok(None);
        };
        Ok(if n.owner_is(&self.world, principal) {
            Some(Role::Owner)
        } else if n.editors.contains(&principal) {
            Some(Role::Editor)
        } else {
            None
        })
    }
}

impl World {
    /// Determine an unoccupied modern ID inside the engine. A concurrent
    /// creation still requires the atomic revision check. Closed IDs stay taken.
    pub fn next_social_account_id(&self) -> Option<Id> {
        let reg = &self.social_registry;
        reg.session.as_ref()?;
        let next = reg.nodes.keys().next_back().copied().unwrap_or(0) + 1;
        if next < ARCHIVE_OFFSET {
            return Some(next);
        }
        // An imported high number does not exhaust the unused lower range.
        let mut free = 1;
        for id in reg.nodes.keys() {
            if *id != free {
                break;
            }
            free += 1;
        }
        (free < ARCHIVE_OFFSET).then_some(free)
    }
}
