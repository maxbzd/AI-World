//! Compiled only in the temporary #81 + #83 checkout, from the permissions
//! adapter so it can consult private registry records without exposing them.
use super::*;
use crate::social::boundaries as b;

struct Acl<'a> {
    w: &'a World,
    s: &'a archive::Session,
    at: i64,
}
impl Acl<'_> {
    fn permissions(&self) -> Permissions<'_> {
        Permissions {
            w: self.w,
            session: self.s,
            at89: self.at,
        }
    }
}
impl b::Gate for Acl<'_> {
    fn world_id(&self) -> &str {
        &self.s.id
    }
    fn revision(&self) -> Id {
        self.w.social_registry.revision
    }
    fn now(&self) -> i64 {
        self.at
    }
    fn next_post(&self) -> Option<PostId> {
        self.permissions().next_post_id()
    }
    fn controls(&self, p: u32, a: Id) -> bool {
        self.permissions().controls(p, a)
    }
    fn personal_app(&self, a: Id) -> Option<Id> {
        let n = self.w.social_registry.nodes.get(&a)?;
        (n.owner == Owner::Resident && n.open(self.w) && self.controls(n.owner_id, a))
            .then_some(n.app)
    }
    fn service_key(&self, app: Id) -> Option<&str> {
        Some(service(app)?.service_key)
    }
    fn reachable(&self, viewer: Id, account: Id) -> bool {
        let Some(app) = self.personal_app(viewer) else {
            return false;
        };
        self.personal_app(account) == Some(app)
            && self.permissions().profile(Some(viewer), account).is_some()
    }
    fn external(&self, viewer: Option<Id>, p: PostId) -> Option<b::Material> {
        let (m, _) =
            self.w
                .social_registry
                .discussion
                .material(&self.permissions(), viewer, p, self.at)?;
        Some(b::Material {
            post_id: m.post_id,
            app_id: m.app_id,
            account_id: m.account_id,
            created_minute: m.created_minute,
            text: m.text,
            format: m.format,
            expires_minute: m.expires_minute,
            origin_post_id: m.origin_post_id,
            visibility: match m.visibility {
                rx::Visibility::Public => "public",
                rx::Visibility::Followers => "followers",
                rx::Visibility::Group => "group",
                rx::Visibility::Private => "private",
            }
            .into(),
        })
    }
}
pub(super) fn room(
    w: &World,
    s: &archive::Session,
    viewer: Option<Id>,
    id: PostId,
    at: i64,
) -> Option<rx::Material> {
    // Plain group messages participate in #83 conversations. Group redirects
    // are read through boundary_link only; never render them as originals.
    let p = w
        .social_registry
        .boundaries
        .group_material(&Acl { w, s, at }, viewer, id)?;
    if p.origin_post_id.is_some() {
        return None;
    }
    Some(rx::Material {
        post_id: id,
        app_id: p.app_id,
        account_id: p.account_id,
        created_minute: p.created_minute,
        text: p.text,
        format: p.format,
        expires_minute: p.expires_minute,
        origin_post_id: None,
        visibility: rx::Visibility::Group,
        estimated_comments: None,
        estimated_likes: None,
    })
}

pub(super) fn delivery(w: &World, e: &rx::Confirmed) -> Option<b::Pulse> {
    let reg = &w.social_registry;
    use rx::Kind::*;
    if e.remove_id.is_some() {
        return None;
    }
    let k = match e.request.kind {
        Like => b::NoticeKind::Like,
        Reply => b::NoticeKind::Reply,
        Comment => b::NoticeKind::Comment,
        Repost => b::NoticeKind::Repost,
        Quote => b::NoticeKind::Quote,
        Share => b::NoticeKind::Share,
        _ => return None,
    };
    let to = if e.request.kind == Share {
        e.request.payload.recipient_account_id
    } else {
        reg.discussion
            .notifier(e.post_id, e.parent_id)
            .or_else(|| reg.originals.get(&e.post_id).copied())
            .or_else(|| reg.boundaries.group_author(e.post_id))
    };
    let target_account_id = to?;
    if !reg.boundaries.listening(target_account_id) {
        return None;
    }
    let session = archive::Session {
        id: e.request.world_id.clone(),
        ..Default::default()
    };
    let acl = Acl {
        w,
        s: &session,
        at: e.at_minute,
    };
    let link = b::Link {
        world_id: session.id.clone(),
        app_id: e.app_id,
        post_id: e.post_id,
    };
    reg.boundaries.open(&acl, Some(target_account_id), &link)?;
    Some(b::Pulse {
        event_id: e.event_id,
        at_minute: e.at_minute,
        actor_account_id: e.request.actor_account_id,
        target_account_id,
        post_id: e.post_id,
        kind: k,
    })
}

pub(crate) fn check(w: &World, seq: i64, t: SimTime, event: &Event) -> Result<()> {
    let Event::BoundaryV7 { record: e } = event else {
        return Ok(());
    };
    let session = archive::Session {
        id: e.request.world_id.clone(),
        ..Default::default()
    };
    let reg = &w.social_registry;
    let given = reg.boundaries.prepare(
        &Acl {
            w,
            s: &session,
            at: t.0,
        },
        e.principal,
        &e.request,
    );
    ensure!(
        t >= w.start
            && t <= SimTime::from_ymd(9999, 12, 31)
            && seq > 0
            && e.event_id == seq as Id
            && !reg.receipts.contains_key(&e.request.request_id)
            && given.as_ref().ok() == Some(e),
        "invalid boundary event #{seq}"
    );
    Ok(())
}
pub(crate) fn apply(w: &mut World, t: SimTime, event: &Event) -> bool {
    let Event::BoundaryV7 { record: e } = event else {
        return true;
    };
    if check(w, w.social_registry.revision as i64 + 1, t, event).is_err() {
        return false;
    }
    if matches!(e.request.command, b::Command::PublishGroup { .. }) {
        w.post_count = e.request.target_id as PostId;
    }
    let reg = &mut w.social_registry;
    reg.receipts
        .insert(e.request.request_id.clone(), e.event_id);
    reg.fingerprint = Some(mix(
        reg.fingerprint.unwrap_or(0),
        fnv1a(&serde_json::to_vec(e).expect("journal")),
    ));
    reg.boundaries.fold(e);
    true
}
impl Sim {
    /// Host authenticates principal. The viewer is NOT allowed to submit these.
    pub fn boundary_change(&mut self, principal: u32, r: b::Request) -> Result<Receipt> {
        let w = &self.world;
        let reg = &w.social_registry;
        let rev = reg.revision;
        let deny = |code| Ok(Receipt::new(rev, Some(code)));
        let Some(s) = reg.session.as_deref().filter(|_| self.boundaries89) else {
            return deny("off");
        };
        if s.id != r.world_id {
            return deny("wrong_world");
        }
        if let Some(&seq) = reg.receipts.get(&r.request_id) {
            if let Event::BoundaryV7 { record } = self.store.social_event(seq)?
                && record.principal == principal
                && record.request == r
            {
                return Ok(Receipt::new(seq, None));
            }
            return deny("request_conflict");
        }
        if rev != r.expected_revision {
            return deny("stale_revision");
        }
        let t = w.now;
        let e = match reg
            .boundaries
            .prepare(&Acl { w, s, at: t.0 }, principal, &r)
        {
            Ok(e) => e,
            Err(code) => return deny(code),
        };
        let event = Event::BoundaryV7 {
            record: Box::new(e),
        };
        check(w, rev as i64 + 1, t, &event)?;
        if !self.store.append_social(t, rev, &event)? {
            return deny("stale_revision");
        }
        self.world.apply(t, &event);
        self.stats.events += 1;
        Ok(Receipt::new(rev + 1, None))
    }

    fn acl89(&self, viewer: Viewer) -> Result<Option<(Acl<'_>, Option<Id>)>> {
        if !self.boundaries89 {
            return Ok(None);
        }
        Ok(self.checked_social_view(viewer)?.map(|v| {
            (
                Acl {
                    w: v.w,
                    s: v.session,
                    at: v.w.now.0,
                },
                v.viewer.map(|a| a.id),
            )
        }))
    }
    pub fn boundary_link(&self, v: Viewer, link: &b::Link) -> Result<Option<b::Material>> {
        let Some((g, who)) = self.acl89(v)? else {
            return Ok(None);
        };
        Ok(g.w.social_registry.boundaries.open(&g, who, link))
    }
    pub fn boundary_search(
        &self,
        v: Viewer,
        app_id: Id,
        candidates: &[PostId],
        term: &str,
    ) -> Result<Vec<b::Material>> {
        let Some((g, who)) = self.acl89(v)? else {
            return Ok(vec![]);
        };
        Ok(g.w
            .social_registry
            .boundaries
            .search(&g, who, app_id, candidates, term))
    }
    pub fn boundary_notices(
        &self,
        v: Viewer,
        before: Option<Id>,
    ) -> Result<Option<Vec<b::Notice>>> {
        let Some((g, Some(who))) = self.acl89(v)? else {
            return Ok(None);
        };
        Ok(Some(
            g.w.social_registry.boundaries.notices(&g, who, before),
        ))
    }
    pub fn boundary_suggestion(&self, v: Viewer, slot: b::Window) -> Result<Option<b::Notice>> {
        let Some((g, Some(who))) = self.acl89(v)? else {
            return Ok(None);
        };
        Ok(g.w.social_registry.boundaries.suggest(&g, who, slot))
    }
    pub fn boundary_reports(&self, v: Viewer, post: PostId) -> Result<Option<usize>> {
        let Some((g, Some(who))) = self.acl89(v)? else {
            return Ok(None);
        };
        Ok(g.w.social_registry.boundaries.reports_for(&g, who, post))
    }
}
