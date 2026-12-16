//! Confirmed digital operations. A receipt is a delta on *one* native R6 event.
//! No shadow wallet, event stream or clock. Never call this from a viewer.
use crate::{
    events::Event,
    model::{Delta, Primitive, ResidentId, Stat},
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

mod commit;
pub(crate) use commit::receipt_count;
#[cfg(test)]
mod tests;

const VERSION: u16 = 1;
const LABEL: &str = "AI World · цифровое действие №93/v1";
const MAX_JSON: u64 = (1 << 53) - 1;

/// This is the app-only subset of the №92 reference, pinned to a version.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AppRef {
    pub world_id: String,
    pub kind: TargetKind,
    pub id: u64,
    pub version: u64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetKind {
    App,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Install,
    Permission,
    Publish,
    Action,
}

/// These are the only commands allowed here, not arbitrary R6 deltas.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged, deny_unknown_fields)]
pub enum Payload {
    Install { installed: bool },
    Permission { allowed: bool },
    Publish { text: String, topic: String },
    Action { action: Action },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Open,
    /// Existing simulated voluntary R6 transfer, *not* a purchase or a bank.
    Transfer {
        to: ResidentId,
        amount_minor: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub request_id: String,
    pub world_id: String,
    pub actor: ResidentId,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub kind: Kind,
    pub target: AppRef,
    pub payload: Payload,
}

/// A trusted *host* decision for this exact operation, never deserialized from
/// the command. №92/95/96 supply the live version, free interval and access.
/// No implicit permit/default. Confirmed retries need identity, not a new slot.
pub struct Admission<'a> {
    pub active_world: &'a str,
    pub actor: ResidentId,
    pub app_id: u64,
    pub version: u64,
    pub allowed: bool,
    pub free_minutes: i64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Committed,
    WrongScope,
    Invalid,
    Conflict,
    Stale,
    Unavailable,
    NotInstalled,
    PermissionDenied,
    Busy,
    InsufficientFunds,
    Refused,
    NoChange,
}

/// No user text or private delta is exposed by a confirmation.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Reply {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub post_id: Option<u32>,
}

/// Seq and minute are backed by events.seq and events.t. A checked source
/// refers to an earlier committed fact of this actor in the same world.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u16,
    command: Command,
    source_refs: Vec<i64>,
    cost_minutes: i64,
    post_id: Option<u32>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Evidence {
    pub seq: i64,
    pub at_minute: i64,
    pub actor: ResidentId,
    pub kind: Kind,
    pub target: AppRef,
    pub source_refs: Vec<i64>,
    pub payload_version: u16,
    pub result: Reply,
}

impl Record {
    fn evidence(&self, seq: i64, at_minute: i64) -> Evidence {
        let c = &self.command;
        let amount_minor = match c.payload {
            Payload::Action {
                action: Action::Transfer { amount_minor, .. },
            } => amount_minor,
            _ => 0,
        };
        Evidence {
            seq,
            at_minute,
            actor: c.actor,
            kind: c.kind,
            target: c.target.clone(),
            source_refs: self.source_refs.clone(),
            payload_version: self.payload_version,
            result: Reply {
                accepted: true,
                reason: Reason::Committed,
                event_refs: vec![seq],
                revision: seq,
                cost_minutes: self.cost_minutes,
                amount_minor,
                post_id: self.post_id,
            },
        }
    }
}

#[derive(Debug, Serialize)]
pub struct Snapshot<'a> {
    pub world_id: &'a str,
    /// Decimal string: ordinary R6 u64 seeds need not fit a JS Number.
    pub seed: String,
    pub revision: i64,
    pub now_minute: i64,
    pub settings: Settings<'a>,
}

#[derive(Debug, Serialize)]
pub struct Settings<'a> {
    pub home_city: &'a str,
    pub start_minute: i64,
    pub pack_hash: String,
}

impl Sim {
    pub fn digital_snapshot<'a>(&'a self, active_world: &'a str) -> Snapshot<'a> {
        let w = &self.world;
        Snapshot {
            world_id: active_world,
            seed: w.seed.to_string(),
            revision: w.journal_revision,
            now_minute: w.now.0,
            settings: Settings {
                home_city: &w.home_city_name,
                start_minute: w.start.0,
                pack_hash: format!("{:016x}", self.pack.hash),
            },
        }
    }
}

/// Only pointers and current state, never retained text or copies of actions.
#[derive(Clone, Debug, Default, Serialize)]
pub struct State(BTreeMap<String, Scope>);

#[derive(Clone, Debug, Default, Serialize)]
struct Scope {
    last_minute: i64,
    requests: BTreeMap<String, i64>,
    residents: BTreeMap<ResidentId, Profile>,
}

#[derive(Clone, Debug, Default, Serialize)]
struct Profile {
    apps: BTreeMap<u64, Installation>,
    /// End of the last confirmed R6 interval, not a new simulation clock.
    occupied_until: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Installation {
    pub version: u64,
    pub installed_at_seq: i64,
    pub permission_seq: Option<i64>,
    pub allowed: bool,
    pub last_open_seq: Option<i64>,
}

impl State {
    pub(crate) fn count(&self) -> u64 {
        self.0
            .values()
            .map(|scope| scope.requests.len() as u64)
            .sum()
    }

    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    pub fn installation(&self, world: &str, actor: ResidentId, app: u64) -> Option<&Installation> {
        self.0.get(world)?.residents.get(&actor)?.apps.get(&app)
    }

    fn find(&self, c: &Command) -> Option<i64> {
        self.0
            .get(&c.world_id)?
            .requests
            .get(&c.request_id)
            .copied()
    }

    pub(crate) fn apply(&mut self, seq: i64, at: SimTime, r: &Record) {
        let c = &r.command;
        let scope = self.0.entry(c.world_id.clone()).or_default();
        scope.requests.insert(c.request_id.clone(), seq);
        scope.last_minute = at.0;
        let profile = scope.residents.entry(c.actor).or_default();
        profile.occupied_until = profile.occupied_until.max(at.0 + r.cost_minutes);
        let id = c.target.id;
        match c.payload {
            Payload::Install { installed: true } => {
                profile.apps.insert(
                    id,
                    Installation {
                        version: c.target.version,
                        installed_at_seq: seq,
                        permission_seq: None,
                        allowed: false,
                        last_open_seq: None,
                    },
                );
            }
            Payload::Install { installed: false } => {
                profile.apps.remove(&id);
            }
            Payload::Permission { allowed } => {
                if let Some(app) = profile.apps.get_mut(&id) {
                    app.allowed = allowed;
                    app.permission_seq = Some(seq);
                }
            }
            Payload::Action {
                action: Action::Open,
            } => {
                if let Some(app) = profile.apps.get_mut(&id) {
                    app.last_open_seq = Some(seq);
                }
            }
            _ => {}
        }
    }
}

fn valid_key(s: &str, request: bool) -> bool {
    (1..=96).contains(&s.len())
        && !matches!(s, "." | "..")
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b) || request && b == b':')
}

impl Command {
    fn validate(&self, w: &World, at: SimTime) -> std::result::Result<Vec<i64>, Reason> {
        use Reason::*;
        let t = &self.target;
        if !valid_key(&self.world_id, false)
            || !valid_key(&self.request_id, true)
            || self.world_id != t.world_id
            || !(1..=MAX_JSON).contains(&t.id)
            || !(1..=MAX_JSON).contains(&t.version)
            || self.actor == 0
            || !(1..MAX_JSON as i64).contains(&self.expected_revision)
            || self.expected_minute != at.0
            || w.digital
                .0
                .get(&self.world_id)
                .is_some_and(|scope| at.0 < scope.last_minute)
            || at < w.start
            || at > SimTime::from_ymd(9999, 12, 31)
        {
            return Err(Invalid);
        }
        let me = w
            .residents
            .get(&self.actor)
            .filter(|r| r.alive)
            .ok_or(Unavailable)?;
        let app = w.digital.installation(&self.world_id, self.actor, t.id);
        match (&self.kind, &self.payload) {
            (Kind::Install, Payload::Install { installed: true }) => {
                return match app {
                    Some(a) if a.version == t.version => Err(NoChange),
                    Some(a) if a.version > t.version => Err(Stale),
                    Some(a) => Ok(vec![a.installed_at_seq]),
                    None => Ok(vec![]),
                };
            }
            (Kind::Install, Payload::Install { .. })
            | (Kind::Permission, Payload::Permission { .. }) => {}
            (Kind::Publish, Payload::Publish { text, topic }) => {
                if text.is_empty()
                    || text.trim() != text
                    || text.chars().count() > 500
                    || topic.trim() != topic
                    || topic.chars().count() > 40
                    || text.contains('\0')
                    || topic.contains('\0')
                    || w.post_count >= u32::MAX - 1
                {
                    return Err(Invalid);
                }
            }
            (
                Kind::Action,
                Payload::Action {
                    action: Action::Open,
                },
            ) => {}
            (
                Kind::Action,
                Payload::Action {
                    action: Action::Transfer { to, amount_minor },
                },
            ) => {
                let peer = w
                    .residents
                    .get(to)
                    .filter(|r| r.alive && *to != self.actor && *to != 0)
                    .ok_or(Unavailable)?;
                if !(1..=MAX_JSON as i64).contains(amount_minor)
                    || peer.cash_minor.checked_add(*amount_minor).is_none()
                {
                    return Err(Invalid);
                }
                if *amount_minor > me.cash_minor {
                    return Err(InsufficientFunds);
                }
            }
            _ => return Err(Invalid),
        }
        let a = app.ok_or(NotInstalled)?;
        if a.version != t.version {
            return Err(Stale);
        }
        match self.payload {
            Payload::Permission { allowed } if allowed == a.allowed => return Err(NoChange),
            Payload::Install { .. } | Payload::Permission { .. } => {}
            _ if !a.allowed => return Err(PermissionDenied),
            _ => {}
        }
        let mut refs = vec![a.installed_at_seq];
        refs.extend(a.permission_seq);
        Ok(refs)
    }

    fn interval(&self, w: &World, at: SimTime, cost: i64) -> bool {
        if cost == 0 {
            return true;
        }
        let Some(end) = at.0.checked_add(cost) else {
            return false;
        };
        cost > 0
            && end <= SimTime::from_ymd(9999, 12, 31).0
            && w.digital
                .0
                .get(&self.world_id)
                .and_then(|s| s.residents.get(&self.actor))
                .is_none_or(|p| p.occupied_until <= at.0)
            && w.paths
                .get(&self.actor)
                .and_then(|p| p.booking.as_ref())
                .is_none_or(|b| b.when < at || b.when.0 >= end)
    }

    fn primitive(&self) -> Option<Primitive> {
        match &self.payload {
            Payload::Publish { text, topic } => Some(Primitive::Post {
                text: text.clone(),
                topic: topic.clone(),
            }),
            Payload::Action {
                action: Action::Transfer { to, amount_minor },
            } => Some(Primitive::Transfer {
                to: *to,
                amount_minor: *amount_minor,
            }),
            _ => None,
        }
    }
}

fn marker(d: &Delta) -> Option<&Record> {
    if let Delta::Digital { record } = d {
        Some(record)
    } else {
        None
    }
}

pub(crate) fn record(ev: &Event) -> Option<&Record> {
    match ev {
        Event::Effects { effects, .. } => effects.iter().find_map(|(_, d)| marker(d)),
        Event::ActionResolved { actions, .. } => actions
            .iter()
            .flat_map(|a| &a.effects)
            .find_map(|(_, d)| marker(d)),
        _ => None,
    }
}

/// Check facts against the historical prefix, not today's product policy or
/// model. A digital receipt cannot smuggle unrelated R6 deltas into a save.
pub(crate) fn check(w: &World, seq: i64, at: SimTime, ev: &Event) -> Result<()> {
    let Some(r) = record(ev) else { return Ok(()) };
    let c = &r.command;
    ensure!(
        r.payload_version == VERSION
            && c.expected_revision == w.journal_revision
            && c.expected_revision.checked_add(1) == Some(seq)
            && w.digital.find(c).is_none(),
        "Неверная версия, порядок или повтор запроса №{seq}"
    );
    let refs = c
        .validate(w, at)
        .map_err(|why| anyhow::anyhow!("Команда №{seq}: {why:?}"))?;
    ensure!(
        refs == r.source_refs && c.interval(w, at, r.cost_minutes),
        "Неверные ссылки или минуты №{seq}"
    );
    let actor = c.actor;
    match ev {
        Event::Effects { id, cause, effects } => {
            let cost = match c.payload {
                Payload::Install { .. } | Payload::Permission { .. } => 0,
                Payload::Action {
                    action: Action::Open,
                } => 1,
                _ => anyhow::bail!("Не хватает подтверждённого действия №{seq}"),
            };
            ensure!(
                *id == actor
                    && cause == LABEL
                    && r.post_id.is_none()
                    && r.cost_minutes == cost
                    && matches!(effects.as_slice(),[(who,Delta::Digital{..})] if *who==actor),
                "Некорректное изменение №{seq}"
            );
        }
        Event::ActionResolved {
            id,
            intent,
            actions,
        } => {
            let [a] = actions.as_slice() else {
                anyhow::bail!("Ожидается одно действие №{seq}")
            };
            let primitive = c
                .primitive()
                .context("Действие не соответствует квитанции")?;
            ensure!(
                *id == actor
                    && intent == LABEL
                    && a.ok
                    && a.primitive == primitive
                    && a.price.is_none()
                    && a.follow_origin.is_none()
                    && a.minutes == r.cost_minutes
                    && matches!(a.effects.last(),Some((who,Delta::Digital{..})) if *who==actor),
                "Подмена исполнителя или действия №{seq}"
            );
            let mut native = crate::model::ResolvedAction::new(primitive);
            native.ok = true;
            native.minutes = a.minutes;
            match &native.primitive {
                Primitive::Post { text, topic } => {
                    let Some((
                        who,
                        delta @ Delta::Post {
                            id,
                            text: body,
                            topic: subject,
                            likes,
                            new_followers,
                            ..
                        },
                    )) = a.effects.first()
                    else {
                        anyhow::bail!("Нет записи публикации №{seq}")
                    };
                    ensure!(
                        *who == actor
                            && text == body
                            && topic == subject
                            && a.minutes == 15 + text.chars().count() as i64 / 12
                            && r.post_id == Some(*id)
                            && *id == w.next_post_id()
                            && w.residents[&actor]
                                .followers
                                .checked_add(*new_followers)
                                .is_some(),
                        "Неверный адрес публикации №{seq}"
                    );
                    // Audience numbers are observed R6 outcomes, not recomputed
                    // recommendations. Skill experience is checked below.
                    let mood =
                        (*likes as f32 / 10.0).min(6.0) - if *likes == 0 { 1.0 } else { 0.0 };
                    native.effects = vec![
                        (actor, delta.clone()),
                        (
                            actor,
                            Delta::Stat {
                                stat: Stat::Mood,
                                d: mood,
                            },
                        ),
                    ];
                }
                Primitive::Transfer { to, amount_minor } => {
                    ensure!(
                        a.minutes == 10 && r.post_id.is_none(),
                        "Неверная цена времени перевода №{seq}"
                    );
                    native.effects = vec![
                        (
                            actor,
                            Delta::Cash {
                                amount: -amount_minor,
                            },
                        ),
                        (
                            *to,
                            Delta::Cash {
                                amount: *amount_minor,
                            },
                        ),
                        (actor, Delta::Relation { with: *to, d: 0.08 }),
                        (
                            *to,
                            Delta::Relation {
                                with: actor,
                                d: 0.08,
                            },
                        ),
                        (
                            *to,
                            Delta::Stat {
                                stat: Stat::Mood,
                                d: 2.0,
                            },
                        ),
                    ];
                }
                _ => anyhow::bail!("Неизвестное действие №{seq}"),
            }
            crate::life::enrich(w, &w.residents[&actor], at, &mut native);
            ensure!(
                native.effects == a.effects[..a.effects.len() - 1],
                "Посторонний или неверный эффект №{seq}"
            );
        }
        _ => anyhow::bail!("Неверная запись №{seq}"),
    }
    Ok(())
}
