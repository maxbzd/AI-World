//! Built by the isolated patch only. No write access to Sim or Registry.
//! Permission is checked once before reading and again by #83 prepare.
use super::*;
use crate::social::voices as v;

pub(super) fn request(
    gate: &Permissions<'_>,
    principal: u32,
    t: SimTime,
    week: SimTime,
    actor: Id,
    id: PostId,
) -> Option<rx::Request> {
    let w = gate.w;
    let profile = gate.profile(Some(actor), actor)?;
    let material = gate.original(Some(actor), id)?;
    if !gate.controls(principal, actor)
        || material.visibility != rx::Visibility::Public
        || gate.original(None, id).is_none()
    {
        return None;
    }
    let reg = &w.social_registry;
    let reader = v::Account {
        account_id: actor,
        app_id: profile.app_id,
        service: v::Service::from_key(&profile.service_key)?,
    };
    let source = v::Read {
        post_id: id,
        account_id: material.account_id,
        app_id: material.app_id,
        created_minute: material.created_minute,
        expires_minute: material.expires_minute,
        public: true,
        text: &material.text,
        reader,
    };
    let p = w.residents.get(&principal)?.traits;
    let req = format!("game88:{principal}:{}", week.0);
    let turn = v::Turn {
        actor: reader,
        request_id: &req,
        world_id: &gate.session.id,
        expected_revision: reg.revision,
        at_minute: t.0,
        minutes_left: MINUTES as u32,
        audience: v::Audience::Public,
        character: v::Character {
            outgoing: p.extraversion,
            open: p.openness,
            careful: p.conscientiousness,
            kind: p.agreeableness,
            anxious: p.neuroticism,
        },
        recent: &[],
    };
    // No proof of a volunteer's free slot, so no offer of help here.
    let q = v::decide(
        turn,
        v::Occasion::Discuss {
            source,
            parent: None,
            can_help: false,
        },
        v::Strategy::Personal,
    )?;
    let (counts, page) =
        reg.discussion
            .page(gate, Some(actor), id, t.0, rx::Tab::Comments, 0, rx::PAGE)?;
    // Don't add a duplicate to a crowded discussion we can't fully check.
    if counts.comments as usize > rx::PAGE
        || page
            .items
            .iter()
            .any(|c| c.actor_account_id == actor || c.text == q.request.payload.text)
    {
        return None;
    }
    serde_json::from_value(serde_json::to_value(q.request).ok()?).ok()
}
