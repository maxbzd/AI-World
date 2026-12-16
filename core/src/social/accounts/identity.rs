//! Optional adapter on the actual #81 registry. No separate role, account or
//! follower lists. All principals and active viewers must come from the host.
//! Never expose these host-side APIs as an arbitrary resident lookup.
use super::*;
use crate::social::identity::{Alias, Mandate, Notice, ProfileRef, Space, Window};
use serde::Serialize;

/// Authenticated work switcher only. Being an editor does not entitle one to
/// view the inbox, the team's membership or a private account's biography.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct WorkspaceCard {
    pub profile: ProfileRef,
    pub handle: String,
    pub role: Role,
}

/// Only the controlling owner sees these entries. An ended entry can still
/// be explicitly removed, but it gives no authority, even after a re-hire.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct TeamMember {
    pub resident_id: ResidentId,
    pub active: bool,
}

impl Node {
    fn reference(&self, world: &str) -> ProfileRef {
        ProfileRef {
            world_id: world.into(),
            app_id: self.app,
            account_id: self.id,
        }
    }

    fn space(&self, principal: ResidentId) -> Space {
        Space::for_actor(self.owner == Owner::Resident && self.owner_id == principal)
    }

    /// One predicate for the #81 role API, workspaces and every new Publish.
    pub(super) fn role(&self, w: &World, p: ResidentId) -> Option<Role> {
        if !self.open(w) || !w.residents.get(&p)?.alive {
            return None;
        }
        if self.owner_is(w, p) {
            Some(Role::Owner)
        } else if self.editors.get(&p) == Some(&Mandate::Active) {
            Some(Role::Editor)
        } else {
            None
        }
    }

    /// Public response is deliberately smaller than #81 Account, including
    /// for the current owner. Do not copy display_name, bio, role or owner.
    fn alias(&self, world: &str, view: &View<'_>) -> Option<Alias> {
        if self.details.visibility != Visibility::Public
            || !view.can_read(self.app, self.id, Visibility::Public)
        {
            return None;
        }
        Some(Alias {
            profile: self.reference(world),
            handle: self.details.handle.clone(),
        })
    }
}

impl Registry {
    /// Fold from the original employment effect, not a second journal event.
    /// Re-hiring never resurrects the old grant, even in the same game minute.
    pub(crate) fn end_employment(&mut self, business: crate::model::BusinessId, who: ResidentId) {
        for n in self.nodes.values_mut() {
            if let Some(grant) = n.editors.get_mut(&who) {
                grant
                    .employment_ended((n.owner == Owner::Business).then_some(n.owner_id), business);
            }
        }
    }

    /// Confirmed records made before this policy still replay under their
    /// original rules. Apply the stricter test only to NEW live requests.
    pub(super) fn validate_live(&self, w: &World, p: ResidentId, r: &Request) -> Check<Id> {
        let app = self.validate(w, p, r)?;
        if matches!(r.command, Command::Publish { .. }) {
            require(
                r.actor_account_id
                    .and_then(|i| self.nodes.get(&i))
                    .and_then(|n| n.role(w, p))
                    .is_some(),
                "forbidden",
            )?;
        }
        Ok(app)
    }

    fn lookup(&self, address: &ProfileRef) -> Option<&Node> {
        if self.session.as_ref()?.id != address.world_id {
            return None;
        }
        self.nodes
            .get(&address.account_id)
            .filter(|n| n.app == address.app_id)
    }
}

impl Sim {
    fn identity_view(&self, world: &str, viewer: Viewer) -> Result<View<'_>> {
        ensure!(
            self.world
                .social_registry
                .session
                .as_ref()
                .is_some_and(|s| s.id == world),
            "identity unavailable"
        );
        self.checked_social_view(viewer)?
            .ok_or_else(|| anyhow::anyhow!("identity unavailable"))
    }

    /// Only for the authenticated operator. The returned cards are NOT
    /// suitable for search, notifications or authorization of later writes.
    pub fn identity_space(
        &self,
        world: &str,
        principal: ResidentId,
        space: Space,
        before: Option<Id>,
        limit: usize,
    ) -> Result<Window<WorkspaceCard>> {
        let view = self.identity_view(world, Viewer::Observer)?;
        ensure!(
            self.world
                .residents
                .get(&principal)
                .is_some_and(|p| p.alive),
            "identity unavailable"
        );
        let cards = self
            .world
            .social_registry
            .nodes
            .range(..before.unwrap_or(ARCHIVE_OFFSET))
            .rev()
            .filter_map(|(&id, n)| {
                if n.space(principal) != space {
                    return None;
                }
                let role = n.role(&self.world, principal)?;
                Some((
                    id,
                    WorkspaceCard {
                        profile: n.reference(world),
                        handle: n.details.handle.clone(),
                        role,
                    },
                ))
            });
        window(world, view.revision(), limit, cards)
    }

    /// Missing, wrong app, wrong owner and closed accounts share one denial.
    pub fn identity_team(
        &self,
        principal: ResidentId,
        account: &ProfileRef,
        before: Option<Id>,
        limit: usize,
    ) -> Result<Window<TeamMember>> {
        let view = self.identity_view(&account.world_id, Viewer::Observer)?;
        let n = self
            .world
            .social_registry
            .lookup(account)
            .filter(|n| n.role(&self.world, principal) == Some(Role::Owner))
            .ok_or_else(|| anyhow::anyhow!("identity unavailable"))?;
        let members = n
            .editors
            .iter()
            .rev()
            .filter(|(p, _)| Id::from(**p) < before.unwrap_or(MAX_ID))
            .map(|(&p, _)| {
                (
                    Id::from(p),
                    TeamMember {
                        resident_id: p,
                        active: n.role(&self.world, p) == Some(Role::Editor),
                    },
                )
            });
        window(&account.world_id, view.revision(), limit, members)
    }

    /// Prefix match on a public handle inside one app. No inspection of owner,
    /// employer, name, profile bio or relationship graph. A private profile is
    /// not even a hit for its own operator on this surface.
    pub fn identity_search(
        &self,
        world: &str,
        viewer: Viewer,
        app: Id,
        query: &str,
        before: Option<Id>,
        limit: usize,
    ) -> Result<Window<Alias>> {
        let view = self.identity_view(world, viewer)?;
        let prefix = crate::social::identity::handle_prefix(query)
            .ok_or_else(|| anyhow::anyhow!("invalid handle prefix"))?;
        let hits = self
            .world
            .social_registry
            .nodes
            .range(..before.unwrap_or(ARCHIVE_OFFSET))
            .rev()
            .filter(|(_, n)| n.app == app && n.details.handle.starts_with(&prefix))
            .filter_map(|(&id, n)| n.alias(world, &view).map(|a| (id, a)));
        window(world, view.revision(), limit, hits)
    }

    /// Each endpoint independently opts in with the existing EditAccount.
    /// An empty list also covers nonexistent, blocked and undisclosed origins.
    /// Historical R6 aliases are intentionally not opt-ins to this feature.
    pub fn identity_links(
        &self,
        viewer: Viewer,
        origin: &ProfileRef,
        before: Option<Id>,
        limit: usize,
    ) -> Result<Window<Alias>> {
        let world = &origin.world_id;
        let view = self.identity_view(world, viewer)?;
        let registry = &self.world.social_registry;
        let source = registry
            .lookup(origin)
            .filter(|n| n.details.disclose_owner && n.alias(world, &view).is_some());
        let links = source.into_iter().flat_map(|source| {
            registry
                .nodes
                .range(..before.unwrap_or(ARCHIVE_OFFSET))
                .rev()
                .filter(move |(_, n)| {
                    n.id != source.id
                        && n.details.disclose_owner
                        && n.owner == source.owner
                        && n.owner_id == source.owner_id
                })
                .filter_map(|(&id, n)| n.alias(world, &view).map(|a| (id, a)))
        });
        window(world, view.revision(), limit, links)
    }

    /// Render just the current public sender of an existing public post.
    /// Invitation/notification consumers must resolve again on every open.
    pub fn identity_notice(&self, viewer: Viewer, notice: &Notice) -> Result<Option<Alias>> {
        let address = &notice.source;
        let view = self.identity_view(&address.world_id, viewer)?;
        let Some(n) = self.world.social_registry.lookup(address) else {
            return Ok(None);
        };
        let public = view
            .material(n.app, n.id, notice.post_id)
            .is_some_and(|p| p.visibility == Visibility::Public);
        Ok(if public {
            n.alias(&address.world_id, &view)
        } else {
            None
        })
    }

    /// Validate the workspace and app in addition to the original #81 checks.
    /// Never infer authority from a handle or UI state. Retrying an EXACT
    /// request still returns only its original receipt from #81.
    pub fn identity_change(
        &mut self,
        principal: ResidentId,
        space: Space,
        app: Id,
        r: Request,
    ) -> Result<Receipt> {
        let reg = &self.world.social_registry;
        let deny = |reason| Ok(Receipt::new(reg.revision, Some(reason)));
        let Some(session) = &reg.session else {
            return deny("off");
        };
        if session.id != r.world_id {
            return deny("wrong_world");
        }
        let correct = match &r.command {
            Command::CreateAccount {
                app_id,
                owner_kind,
                owner_id,
                ..
            } => {
                *app_id == app
                    && Space::for_actor(*owner_kind == Owner::Resident && *owner_id == principal)
                        == space
            }
            _ => r
                .actor_account_id
                .and_then(|id| reg.nodes.get(&id))
                .is_some_and(|n| n.app == app && n.space(principal) == space),
        };
        if !correct {
            return deny("forbidden");
        }
        self.social_change(principal, r)
    }
}

fn window<T>(
    world: &str,
    revision: Id,
    limit: usize,
    rows: impl Iterator<Item = (Id, T)>,
) -> Result<Window<T>> {
    ensure!((1..=MAX_PAGE).contains(&limit), "invalid page size");
    Ok(Window::collect(world, revision, limit, rows).expect("nonzero limit"))
}
