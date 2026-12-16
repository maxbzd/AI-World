//! Only compiled by join.sh when #81 + #83 + #89 + #95 are all available.
//! Host entry points only, deliberately not connected to the observer HTTP API.
use super::{Group, Key, Kind, Priority, Scope, Source, Topic, Viewer, collect, quiet};
use crate::{
    attention::{Command, Device, Endpoint, Intent, Use},
    sim::Sim,
    social::{
        accounts::{Role, Viewer as Who},
        boundaries::{Link, Material, NoticeKind as N, Target},
    },
};
use anyhow::{Result, ensure};

/// Use only host credentials. Rebuild from current ACL buckets, not archived
/// notification payloads. Older pages must not bypass a revoked link.
pub fn current(sim: &Sim, scope: Scope<'_>) -> Result<Vec<Group>> {
    let Viewer::Resident {
        resident,
        app,
        account,
    } = scope.viewer
    else {
        return Ok(vec![]);
    };
    if sim.social_role(scope.world_id, resident, app, account)? != Some(Role::Owner) {
        return Ok(vec![]);
    }
    let viewer = Who::As { resident, account };
    let mut before = None;
    let mut rows = Vec::new();
    loop {
        let Some(page) = sim.boundary_notices(viewer, before)? else {
            return Ok(vec![]);
        };
        if page.is_empty() {
            break;
        }
        for notice in page {
            ensure!(
                before.is_none_or(|t| notice.ticket < t),
                "inbox cursor did not advance"
            );
            before = Some(notice.ticket);
            let priority = match notice.kind {
                N::Invite | N::Mention | N::Reply | N::Share => Priority::Important,
                _ => Priority::Normal,
            };
            let (topic, author, deadline) = match notice.target_kind {
                Target::Group if notice.kind == N::Invite => {
                    (Topic::Group(notice.target_id), None, None)
                }
                Target::Post => {
                    let id = notice.target_id.try_into()?;
                    let link = Link {
                        world_id: scope.world_id.into(),
                        app_id: app,
                        post_id: id,
                    };
                    let Some(p) = sim.boundary_link(viewer, &link)? else {
                        continue;
                    };
                    (Topic::Thread(id), Some(p.account_id), p.expires_minute)
                }
                _ => continue,
            };
            rows.push((
                scope,
                Key {
                    priority,
                    deadline,
                    author,
                    topic,
                },
                Source {
                    kind: match notice.kind {
                        N::Like => Kind::Like,
                        N::Comment => Kind::Comment,
                        N::Reply => Kind::Reply,
                        N::Repost => Kind::Repost,
                        N::Quote => Kind::Quote,
                        N::Share => Kind::Share,
                        N::Mention => Kind::Mention,
                        N::Invite => Kind::Invite,
                    },
                    ticket: notice.ticket,
                    at: notice.last_minute,
                    count: notice.count,
                },
            ));
        }
    }
    collect(scope, sim.world.now, rows, Some).map_err(anyhow::Error::msg)
}

/// Revalidate the ticket and the material; never expose an invite's group
/// body before membership. The owner may explicitly decline or reply via #89.
pub fn source(sim: &Sim, scope: Scope<'_>, ticket: u64) -> Result<Option<Material>> {
    let Viewer::Resident {
        resident,
        account,
        app,
    } = scope.viewer
    else {
        return Ok(None);
    };
    for g in current(sim, scope)? {
        if g.sources.iter().any(|s| s.ticket == ticket)
            && let Topic::Thread(post_id) = g.key.topic
        {
            return sim.boundary_link(
                Who::As { resident, account },
                &Link {
                    world_id: scope.world_id.into(),
                    app_id: app,
                    post_id,
                },
            );
        }
    }
    Ok(None)
}

/// A proposal, not a receipt. Only Open (not zero-duration Delivery) checks
/// sleep, work and the minute budget. No automatic reservation or wake.
/// A confirmation must recompute this offer and match the exact intent.
pub fn offer(sim: &Sim, scope: Scope<'_>, start: i64, end: i64) -> Result<Option<(u64, Intent)>> {
    let Viewer::Resident {
        resident,
        account,
        app,
    } = scope.viewer
    else {
        return Ok(None);
    };
    if quiet(sim.world.now, start, end) {
        return Ok(None);
    }
    for g in current(sim, scope)? {
        for s in g.sources {
            let intent = Intent {
                world_id: scope.world_id.to_string(),
                request_id: format!("inbox:{account}:{}", s.ticket),
                actor: resident,
                expected_revision: sim.world.attention.revision(),
                expected_minute: sim.world.now.0,
                command: Command::Use {
                    app_id: app,
                    endpoint: Endpoint {
                        owner: resident,
                        device: Device::Phone,
                    },
                    activity: Use::Open,
                    duration_minutes: 1,
                },
            };
            if sim.world.attention_check(scope.world_id, &intent).is_ok() {
                return Ok(Some((s.ticket, intent)));
            }
        }
    }
    Ok(None)
}

/// Explicit confirmation from the trusted host. Do not reserve on render.
/// Re-read ACL, timing and the whole command, not just its numeric ticket.
/// #95's conditional commit also checks the SQLite head. For a lost receipt,
/// replay the unchanged *accepted* intent via #95; it cannot spend twice.
pub fn choose(
    sim: &mut Sim,
    scope: Scope<'_>,
    start: i64,
    end: i64,
    selected: u64,
    intent: &Intent,
) -> Result<Option<crate::attention::Reply>> {
    let Some((ticket, allowed)) = offer(sim, scope, start, end)? else {
        return Ok(None);
    };
    if selected != ticket || intent != &allowed {
        return Ok(None);
    }
    sim.attend(scope.world_id, allowed).map(Some)
}
