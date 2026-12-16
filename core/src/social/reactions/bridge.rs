// Adapter deliberately compiled only by the #81 integration patch.
// Reuse the actual Registry privacy policy for both replay and fresh reads.
use super::*;
use crate::{
    life,
    model::{Activity, Delta, Primitive, ResolvedAction, Stat},
    social::reactions as rx,
};
use rx::Gate;

struct Permissions<'a> {
    w: &'a World,
    session: &'a archive::Session,
}
impl<'a> Permissions<'a> {
    fn view(&self, who: Option<Id>) -> Option<View<'a>> {
        let registry = &self.w.social_registry;
        let viewer = if let Some(id) = who {
            Some(registry.nodes.get(&id).filter(|n| n.open(self.w))?)
        } else {
            None
        };
        Some(View {
            w: self.w,
            registry,
            session: self.session,
            viewer,
        })
    }
}
impl Gate for Permissions<'_> {
    fn controls(&self, id: u32, account: Id) -> bool {
        self.w
            .residents
            .get(&id)
            .is_some_and(|p| p.alive && !p.real)
            && self
                .w
                .social_registry
                .nodes
                .get(&account)
                .is_some_and(|a| a.open(self.w) && a.owner_is(self.w, id))
    }
    fn personal(&self, id: Id) -> bool {
        self.w
            .social_registry
            .nodes
            .get(&id)
            .is_some_and(|a| a.owner == Owner::Resident)
    }
    fn profile(&self, who: Option<Id>, id: Id) -> Option<rx::Profile> {
        let v = self.view(who)?;
        let n = v.node(id)?;
        if !v.can_read(n.app, id, Visibility::Public) {
            return None;
        }
        let a = v.account(id)?;
        Some(rx::Profile {
            account_id: id,
            app_id: a.app_id,
            service_key: service(a.app_id)?.service_key.into(),
            display_name: a.display_name,
            handle: a.handle,
        })
    }
    fn original(&self, who: Option<Id>, id: PostId) -> Option<rx::Material> {
        let v = self.view(who)?;
        // Read-only #81 archive, including posts evicted from R6's 400-post cache.
        let author = v.registry.originals.get(&id).copied().or_else(|| {
            self.session
                .archive
                .iter()
                .find(|(_, n)| n.posts.contains_key(&id))
                .map(|(id, _)| *id)
        })?;
        let n = v.node(author)?;
        let p = n.posts.get(&id)?;
        if !v.can_read(n.app, author, p.visibility) {
            return None;
        }
        Some(rx::Material {
            post_id: id,
            app_id: p.app_id,
            account_id: p.account_id,
            format: p.format.key().into(),
            created_minute: p.created_minute,
            visibility: match p.visibility {
                Visibility::Public => rx::Visibility::Public,
                Visibility::Followers => rx::Visibility::Followers,
                Visibility::Group => rx::Visibility::Group,
                Visibility::Private => rx::Visibility::Private,
            },
            text: p.text.clone(),
            origin_post_id: p.origin_post_id,
            expires_minute: p.expires_minute,
            estimated_likes: p.estimated_likes,
            estimated_comments: p.estimated_comments,
        })
    }
    fn next_post_id(&self) -> Option<PostId> {
        self.w.post_count.checked_add(1).filter(|n| *n < u32::MAX)
    }
}

impl Sim {
    /// Administrative commands use #81's stamped write and original receipt.
    /// The scheduler is separate. No click in the viewer calls this method.
    pub fn reaction(&mut self, principal: u32, r: rx::Request) -> Result<rx::Receipt> {
        let w = &self.world;
        let reg = &w.social_registry;
        let rev = reg.revision;
        let deny = |e| Ok(rx::Receipt::denied(rev, e));
        let Some(session) = reg.session.as_deref().filter(|_| self.reactions83) else {
            return deny("off");
        };
        if session.id != r.world_id {
            return deny("wrong_world");
        }
        if matches!(r.kind, rx::Kind::Follow | rx::Kind::Unfollow) {
            if r.target_kind != rx::Target::Account || r.payload != rx::Payload::default() {
                return deny("wrong_target");
            }
            let c = if r.kind == rx::Kind::Follow {
                Command::Follow {}
            } else {
                Command::Unfollow {}
            };
            let a = self.social_change(
                principal,
                Request {
                    request_id: r.request_id,
                    world_id: r.world_id,
                    expected_revision: r.expected_revision,
                    actor_account_id: Some(r.actor_account_id),
                    target_id: r.target_id,
                    target_kind: Target::Account,
                    command: c,
                },
            )?;
            return Ok(rx::Receipt {
                accepted: a.accepted,
                reason: a.reason,
                event_ids: a.event_ids,
                revision: a.revision,
                cost_minutes: a.cost_minutes,
                amount_minor: a.amount_minor,
            });
        }
        if let Some(&seq) = reg.receipts.get(&r.request_id) {
            if let Event::ReactionV7 { record } = self.store.social_event(seq)?
                && record.principal == principal
                && record.request == r
            {
                return Ok(rx::Receipt::accepted(seq, 0));
            }
            return deny("request_conflict");
        }
        if r.request_id.starts_with("game83:") {
            return deny("reserved");
        }
        let now = w.now;
        let ctx = rx::Context {
            revision: rev,
            world_id: &session.id,
            principal,
            now: now.0,
        };
        let rec = match reg.discussion.prepare(&Permissions { w, session }, ctx, &r) {
            Ok(e) => e,
            Err(e) => return deny(e),
        };
        let event = Event::ReactionV7 {
            record: Box::new(rec),
        };
        check(w, rev as i64 + 1, now, &event)?;
        if !self.store.append_social(now, rev, &event)? {
            return deny("stale_revision");
        }
        self.world.apply(now, &event);
        self.stats.events += 1;
        Ok(rx::Receipt::accepted(rev + 1, 0))
    }
    pub fn discussion(
        &self,
        v: Viewer,
        id: PostId,
        after: Id,
        limit: usize,
    ) -> Result<Option<rx::Thread>> {
        let Some(view) = self.checked_social_view(v)?.filter(|_| self.reactions83) else {
            return Ok(None);
        };
        let gate = Permissions {
            w: view.w,
            session: view.session,
        };
        Ok(view.registry.discussion.thread(
            &gate,
            view.viewer.map(|n| n.id),
            id,
            view.w.now.0,
            after,
            limit,
        ))
    }
    pub fn reaction_page(
        &self,
        v: Viewer,
        id: PostId,
        tab: rx::Tab,
        after: Id,
        limit: usize,
    ) -> Result<Option<(rx::Counts, rx::Page)>> {
        let Some(view) = self.checked_social_view(v)?.filter(|_| self.reactions83) else {
            return Ok(None);
        };
        let gate = Permissions {
            w: view.w,
            session: view.session,
        };
        Ok(view.registry.discussion.page(
            &gate,
            view.viewer.map(|n| n.id),
            id,
            view.w.now.0,
            tab,
            after,
            limit,
        ))
    }
    pub fn personal_links(&self, v: Viewer, after: Id, limit: usize) -> Result<Option<rx::Page>> {
        let Viewer::As { resident, account } = v else {
            return Ok(None);
        };
        let Some(view) = self.checked_social_view(v)?.filter(|_| self.reactions83) else {
            return Ok(None);
        };
        let gate = Permissions {
            w: view.w,
            session: view.session,
        };
        Ok(view
            .registry
            .discussion
            .private(&gate, resident, account, view.w.now.0, after, limit))
    }
}

const INTENT: &str = "Обсудить публикацию";
const MINUTES: i64 = 15;
fn primitive() -> Primitive {
    Primitive::SpendTime {
        activity: Activity::Socialize,
        minutes: MINUTES,
    }
}

// Conservative offline decision. One recent post of someone the resident
// already follows. Deliberately no global trends, mentions or automatic joins.
fn choose(
    w: &World,
    principal: u32,
    t: SimTime,
    session: &archive::Session,
) -> Option<rx::Confirmed> {
    let reg = &w.social_registry;
    let me = w.residents.get(&principal)?;
    let week = w.paths.get(&principal)?.last_week?;
    if me.real || !life::available(me, t) || t < week || t.plus_minutes(MINUTES) > week.plus_days(1)
    {
        return None;
    }
    let gate = Permissions { w, session };
    for a in reg
        .nodes
        .values()
        .filter(|n| n.owner == Owner::Resident && n.owner_id == principal && n.open(w))
    {
        for (&author, bond) in &a.outgoing {
            let n = reg.nodes.get(&author)?;
            if bond.minute > week.0
                || n.owner != Owner::Resident
                || n.owner_id == principal
                || !w
                    .residents
                    .get(&n.owner_id)
                    .is_some_and(|p| p.alive && !p.real)
            {
                continue;
            }
            for (&id, post) in n.posts.iter().rev().take(4) {
                if post.created_minute > week.0
                    || post.created_minute < week.plus_days(-7).0
                    || post.visibility != Visibility::Public
                {
                    continue;
                }
                let request = rx::Request {
                    request_id: format!("game83:{principal}:{}", week.0),
                    world_id: session.id.clone(),
                    expected_revision: reg.revision,
                    actor_account_id: a.id,
                    kind: rx::Kind::Like,
                    target_kind: rx::Target::Post,
                    target_id: id.into(),
                    payload: rx::Payload::default(),
                };
                if reg.receipts.contains_key(&request.request_id) {
                    return None;
                }
                let ctx = rx::Context {
                    world_id: &session.id,
                    revision: reg.revision,
                    principal,
                    now: t.0,
                };
                if let Ok(e) = reg.discussion.prepare(&gate, ctx, &request) {
                    return Some(e);
                }
            }
        }
    }
    None
}

pub(crate) fn decide(
    w: &World,
    principal: u32,
    at: SimTime,
    judge: crate::judge::Judge,
    context: &crate::mind::DecisionContext,
) -> Result<Option<Event>> {
    let Some(session) = w.social_registry.session.as_deref() else {
        return Ok(None);
    };
    let Some(record) = choose(w, principal, at, session) else {
        return Ok(None);
    };
    let mut actions = judge.resolve(w, principal, INTENT, &[primitive()], at, context)?;
    let [a] = &mut actions[..] else {
        return Ok(None);
    };
    if !a.ok {
        return Ok(None);
    }
    a.reaction83 = Some(Box::new(record));
    let event = Event::ActionResolved {
        id: principal,
        intent: INTENT.into(),
        actions,
    };
    check(w, w.social_registry.revision as i64 + 1, at, &event)?;
    Ok(Some(event))
}
pub(crate) fn check<'a>(
    w: &World,
    seq: i64,
    t: SimTime,
    ev: &'a Event,
) -> Result<Option<&'a rx::Confirmed>> {
    let reg = &w.social_registry;
    let record = match ev {
        Event::ReactionV7 { record } => {
            ensure!(
                !record.request.request_id.starts_with("game83:"),
                "invalid source"
            );
            record.as_ref()
        }
        Event::ActionResolved {
            id,
            intent,
            actions,
        } => {
            let Some(e) = actions.iter().find_map(|a| a.reaction83.as_deref()) else {
                return Ok(None);
            };
            let session = archive::Session {
                id: e.request.world_id.clone(),
                ..Default::default()
            };
            ensure!(
                intent == INTENT
                    && actions.len() == 1
                    && choose(w, *id, t, &session).as_ref() == Some(e),
                "invalid decision"
            );
            // Rebuild the exact Socialize outcome (including experience); no extra cash or activity.
            let mut expected = ResolvedAction::new(primitive());
            expected.ok = true;
            expected.minutes = MINUTES;
            expected.note = "spent time with people".into();
            expected.effects = vec![
                (
                    *id,
                    Delta::Stat {
                        stat: Stat::Mood,
                        d: 0.5,
                    },
                ),
                (
                    *id,
                    Delta::Stat {
                        stat: Stat::Energy,
                        d: -0.5,
                    },
                ),
            ];
            life::enrich(w, &w.residents[id], t, &mut expected);
            expected.reaction83 = Some(Box::new(e.clone()));
            ensure!(actions[0] == expected, "invalid costs or effects");
            e
        }
        _ => return Ok(None),
    };
    let ctx = rx::Context {
        revision: reg.revision,
        world_id: &record.request.world_id,
        now: t.0,
        principal: record.principal,
    };
    let session = archive::Session::default();
    let expected = reg.discussion.prepare(
        &Permissions {
            w,
            session: &session,
        },
        ctx,
        &record.request,
    );
    ensure!(
        t >= w.start
            && seq > 0
            && record.event_id == seq as Id
            && !reg.receipts.contains_key(&record.request.request_id)
            && expected.as_ref().ok() == Some(record),
        "invalid reaction #{seq}"
    );
    Ok(Some(record))
}
pub(crate) fn apply(w: &mut World, t: SimTime, ev: &Event) -> bool {
    let e = match check(w, w.social_registry.revision as i64 + 1, t, ev) {
        Err(_) => return false,
        Ok(None) => return true,
        Ok(Some(e)) => e,
    };
    let reg = &mut w.social_registry;
    if let Some(id) = e.new_post_id {
        w.post_count = id
    }
    reg.receipts
        .insert(e.request.request_id.clone(), e.event_id);
    reg.fingerprint = Some(mix(
        reg.fingerprint.unwrap_or(0),
        fnv1a(&serde_json::to_vec(e).expect("reaction")),
    ));
    reg.discussion.fold(e);
    true
}
