//! Pure proposal, not a second journal. Only call while choosing an action, with
//! current owner-scoped data. The host must reauthorize when committing/reading.
mod language;
mod local;
pub use language::Topic;
use language::{Intent, Register};
pub use local::Local;
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Service {
    X,
    Threads,
    Instagram,
    Tiktok,
    Youtube,
    Telegram,
    Discord,
}

impl Service {
    pub fn from_key(k: &str) -> Option<Self> {
        use Service::*;
        Some(match k {
            "x" => X,
            "threads" => Threads,
            "instagram" => Instagram,
            "tiktok" => Tiktok,
            "youtube" => Youtube,
            "telegram" => Telegram,
            "discord" => Discord,
            _ => return None,
        })
    }

    pub fn key(self) -> &'static str {
        match self {
            Self::X => "x",
            Self::Threads => "threads",
            Self::Instagram => "instagram",
            Self::Tiktok => "tiktok",
            Self::Youtube => "youtube",
            Self::Telegram => "telegram",
            Self::Discord => "discord",
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Audience {
    Friends,
    Peers,
    Public,
}

/// No name, dossier, income, private language examples, employer or model prompt.
#[derive(Clone, Copy, Debug)]
pub struct Character {
    pub outgoing: f32,
    pub open: f32,
    pub kind: f32,
    pub careful: f32,
    pub anxious: f32,
}
impl Character {
    fn valid(self) -> bool {
        [
            self.outgoing,
            self.open,
            self.kind,
            self.careful,
            self.anxious,
        ]
        .into_iter()
        .all(|x| (0.0..=1.0).contains(&x))
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Account {
    pub account_id: u64,
    pub app_id: u64,
    pub service: Service,
}

/// Distinct audiences are provided by the caller, NOT inferred from a name.
#[derive(Clone, Copy, Debug)]
pub struct Turn<'a> {
    pub world_id: &'a str,
    pub request_id: &'a str,
    pub expected_revision: u64,
    pub at_minute: i64,
    pub minutes_left: u32,
    pub actor: Account,
    pub audience: Audience,
    pub character: Character,
    /// Recent meanings projected from the author's confirmed actions. Never
    /// a durable side log, and never the unconfirmed proposals of decide().
    pub recent: &'a [Meaning],
}

#[derive(Clone, Copy, Debug)]
pub struct Read<'a> {
    pub post_id: u32,
    pub app_id: u64,
    pub account_id: u64,
    pub created_minute: i64,
    pub expires_minute: Option<i64>,
    pub public: bool,
    pub text: &'a str,
    /// Caller has already verified current access and ownership of the reader.
    pub reader: Account,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum From {
    Work,
    Hobby,
    Event,
}
#[derive(Clone, Copy, Debug)]
pub struct Idea {
    /// Set by the host only from own chosen work/hobby or an authorized event;
    /// not inferred from other residents' posts or private notes.
    pub topic: Topic,
    pub from: From,
    pub seen_minute: i64,
    pub public_ok: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct Parent<'a> {
    pub event_id: u64,
    pub post_id: u32,
    pub account_id: u64,
    pub at_minute: i64,
    pub public: bool,
    pub text: &'a str,
}

#[derive(Clone, Copy, Debug)]
pub enum Occasion<'a> {
    Publish {
        next_post_id: u32,
        idea: Idea,
    },
    Discuss {
        source: Read<'a>,
        parent: Option<Parent<'a>>,
        can_help: bool,
    },
    Quote(Read<'a>),
    Elsewhere(Read<'a>),
    Forward {
        source: Read<'a>,
        recipient: Account,
        requested: Topic,
    },
}

#[derive(Clone, Copy)]
pub enum Strategy<'a> {
    Off,
    Generic,
    Subject,
    Personal,
    Learned(&'a Local),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Move {
    Publish,
    Ask,
    Agree,
    Differ,
    Help,
    Share,
    Quote,
    Reframe,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct Meaning {
    pub topic: Topic,
    pub act: Move,
    pub angle: u8,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Default)]
pub struct Payload {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub recipient_account_id: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source_account_id: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub format: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub visibility: Option<&'static str>,
}

/// Exactly #81 Publish or #83 reaction command; no stylistic or private data attached.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: u64,
    pub actor_account_id: u64,
    pub kind: &'static str,
    pub target_kind: &'static str,
    pub target_id: u64,
    pub payload: Payload,
}

/// Private reasoning metadata; only request crosses the command boundary.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Proposal {
    pub request: Request,
    pub meaning: Meaning,
    pub reserve_minutes: u32,
}

fn valid(id: u64) -> bool {
    (1..(1u64 << 53)).contains(&id)
}
fn minute(n: i64) -> bool {
    (0..1_i64 << 53).contains(&n)
}
fn account(a: Account) -> bool {
    valid(a.account_id) && valid(a.app_id)
}
fn token(t: &str) -> bool {
    (1..=128).contains(&t.len())
        && t.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-:".contains(&b))
}

fn eligible(turn: &Turn<'_>, source: &Read<'_>) -> bool {
    source.public
        && source.post_id > 0
        && account(source.reader)
        && valid(source.account_id)
        && source.reader.app_id == source.app_id
        && source.reader.account_id != source.account_id
        && turn.actor.account_id != source.account_id
        && minute(source.created_minute)
        && source.created_minute <= turn.at_minute
        && source
            .expires_minute
            .is_none_or(|e| minute(e) && turn.at_minute < e)
}

/// An explicit opportunity to speak is not a mandate. None is normal. No RNG
/// consumption, charging, I/O or cache writes; no model on a read path.
pub fn decide(
    turn: Turn<'_>,
    opportunity: Occasion<'_>,
    strategy: Strategy<'_>,
) -> Option<Proposal> {
    use Occasion::*;
    let a = turn.actor;
    let p = turn.character;
    if matches!(strategy, Strategy::Off)
        || !p.valid()
        || !minute(turn.at_minute)
        || !account(a)
        || !token(turn.world_id)
        || !token(turn.request_id)
        || !valid(turn.expected_revision.checked_add(1)?)
        || turn.minutes_left < 15
    {
        return None;
    }
    let personal = matches!(strategy, Strategy::Personal | Strategy::Learned(_));
    if personal && p.anxious > 0.78 && p.outgoing < 0.25 && turn.audience == Audience::Public {
        return None;
    }
    let mut payload = Payload::default();
    let mut target_kind = "post";
    let mut reserve = 15;
    let mut previous = "";
    let mut register = Register::new(&turn, personal);
    let (kind, target_id, topic, act) = match opportunity {
        Publish {
            next_post_id: id,
            idea,
        } => {
            if !idea.public_ok
                || !minute(idea.seen_minute)
                || idea.seen_minute > turn.at_minute
                || id == 0
                || id == u32::MAX
            {
                return None;
            }
            // Don't silently widen an intended circle. Group policy belongs to #89.
            payload.visibility = Some(match turn.audience {
                Audience::Public => "public",
                Audience::Peers => "followers",
                Audience::Friends => "group",
            });
            payload.format = Some(match a.service {
                Service::X | Service::Threads | Service::Discord => "short_text",
                Service::Telegram => "channel",
                Service::Instagram => "photo",
                Service::Tiktok | Service::Youtube => "short_video",
            });
            register.from = Some(idea.from);
            ("publish", id.into(), idea.topic, Move::Publish)
        }
        Discuss { source, .. } | Quote(source) | Elsewhere(source) | Forward { source, .. } => {
            if !eligible(&turn, &source) {
                return None;
            }
            let across = matches!(opportunity, Elsewhere(_));
            if across {
                if source.app_id == a.app_id
                    || source.reader.account_id == a.account_id
                    || source.reader.service == a.service
                    || !matches!(a.service, Service::X | Service::Threads | Service::Telegram)
                {
                    return None;
                }
                payload.source_account_id = Some(source.reader.account_id);
            } else if source.reader != a {
                return None;
            }
            previous = source.text;
            let (topic, mut intent) = language::read(previous)?;
            if let Discuss {
                parent: Some(c), ..
            } = opportunity
            {
                if !c.public
                    || !valid(c.event_id)
                    || !valid(c.account_id)
                    || c.account_id == a.account_id
                    || c.post_id != source.post_id
                    || c.at_minute < source.created_minute
                    || c.at_minute > turn.at_minute
                {
                    return None;
                }
                let (parent_topic, parent_intent) = language::read(c.text)?;
                if parent_topic != topic {
                    return None;
                }
                previous = c.text;
                intent = parent_intent;
            }
            let id = source.post_id.into();
            match opportunity {
                Discuss {
                    parent, can_help, ..
                } => {
                    let act = if personal {
                        let role = local::Situation::new(p, turn.audience, intent, can_help);
                        match strategy {
                            Strategy::Learned(m) => m.select(role),
                            _ => role.choose(),
                        }
                    } else {
                        Move::Ask
                    };
                    register.focus(topic, previous);
                    match parent {
                        None => ("comment", id, topic, act),
                        Some(c) => {
                            target_kind = "comment";
                            ("reply", c.event_id, topic, act)
                        }
                    }
                }
                Quote(_)
                    if a.service == Service::X
                        && turn.audience == Audience::Public
                        && p.open >= 0.4 =>
                {
                    ("quote", id, topic, Move::Quote)
                }
                Elsewhere(_) if turn.audience == Audience::Public && p.open >= 0.4 => {
                    ("copy", id, topic, Move::Reframe)
                }
                Forward {
                    recipient: r,
                    requested,
                    ..
                } if account(r)
                    && r.app_id == a.app_id
                    && r.service == a.service
                    && r.account_id != a.account_id
                    && r.account_id != source.account_id
                    && topic == requested
                    && p.kind >= 0.5 =>
                {
                    payload.recipient_account_id = Some(r.account_id);
                    ("share", id, topic, Move::Share)
                }
                _ => return None,
            }
        }
    };
    let (text, angle) = if act == Move::Share {
        (None, 0)
    } else {
        let (line, i) = if matches!(strategy, Strategy::Generic) && act == Move::Ask {
            ("А с чего лучше начать?".into(), 0)
        } else {
            register.compose(topic, act)
        };
        if language::copies(previous, &line)
            || matches!(opportunity, Discuss{source,parent:Some(_),..} if language::copies(source.text,&line))
        {
            return None;
        }
        if matches!(act, Move::Publish | Move::Quote | Move::Reframe) {
            reserve += line.chars().count() as u32 / 12;
        }
        (Some(line), i)
    };
    let meaning = Meaning { topic, act, angle };
    if turn.minutes_left < reserve || turn.recent.contains(&meaning) {
        return None;
    }
    payload.text = text;
    let request = Request {
        world_id: turn.world_id.to_string(),
        request_id: turn.request_id.to_string(),
        expected_revision: turn.expected_revision,
        actor_account_id: a.account_id,
        kind,
        target_kind,
        target_id,
        payload,
    };
    Some(Proposal {
        request,
        meaning,
        reserve_minutes: reserve,
    })
}

/// Number of independent *visible* origins and platforms for a topic, never
/// follower counts. Supply only reauthorized public roots with their visible
/// derivatives. An inaccessible origin or expired mention contributes nothing.
pub fn trace<'a>(now: i64, topic: Topic, rows: &[(Read<'a>, Option<u32>)]) -> (usize, usize) {
    if !minute(now) {
        return (0, 0);
    }
    // Id order is the allocator order; each derivation must follow its parent.
    // Conflicting representations of the same id fail closed.
    let mut index = BTreeMap::new();
    for (r, origin) in rows {
        let value = if r.public
            && r.post_id > 0
            && valid(r.account_id)
            && account(r.reader)
            && r.app_id == r.reader.app_id
            && minute(r.created_minute)
            && r.created_minute <= now
            && r.expires_minute.is_none_or(|e| minute(e) && now < e)
            && language::read(r.text).is_some_and(|(t, _)| t == topic)
        {
            Some((
                *origin,
                r.reader.service.key(),
                r.created_minute,
                r.account_id,
                r.app_id,
                r.text,
            ))
        } else {
            None
        };
        index
            .entry(r.post_id)
            .and_modify(|v| {
                if *v != value {
                    *v = None
                }
            })
            .or_insert(value);
    }
    let mut roots = 0;
    let mut accepted = BTreeMap::new();
    let mut services = BTreeSet::new();
    for (id, row) in index {
        let Some((origin, key, at, ..)) = row else {
            continue;
        };
        if let Some(parent) = origin {
            if !accepted.get(&parent).is_some_and(|minute| *minute <= at) {
                continue;
            }
        } else {
            roots += 1;
        }
        accepted.insert(id, at);
        services.insert(key);
    }
    (roots, services.len())
}

#[cfg(test)]
mod tests;
