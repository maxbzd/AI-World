//! #124. Explicit, simulated listening in the R6 journal. No audio is inferred
//! from a Work or a library description. Ordinary turns never opt a resident in.
mod catalog;
pub mod cli;
mod command;

use crate::{
    model::{ResidentId, ResolvedAction, Work},
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
pub use command::{Access, Outcome};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

// Fictional rules, not real streaming prices. A separate, opt-in micro-sale
// from a known resident, NOT an allocation from the estimated WorkMonthly.
pub const PRICE_MINOR: i64 = 5;
pub const TRACK_MINUTES: i64 = 3;
pub const DAILY_MINUTES: i64 = 12;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Spotify,
    AppleMusic,
    Soundcloud,
}

impl Service {
    pub fn name(self) -> &'static str {
        match self {
            Self::Spotify => "Spotify",
            Self::AppleMusic => "Apple Music",
            Self::Soundcloud => "SoundCloud",
        }
    }
}

/// Optional source pointer. The world is checked even when no integration
/// provider is installed. Never attach raw notes or a public URL to an event.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Document {
    pub world_id: String,
    pub kind: String,
    pub id: i64,
    pub version: u32,
}

fn permitted(_w: &World, _at: SimTime, _artist: ResidentId, _song: u32, _doc: &Document) -> bool {
    // The base branch has no #105. Fail closed, including during replay.
    // The temporary joint build binds this call to its real edition/ACL.
    false
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Release {
        service: Service,
        song: u32,
        album: Option<u32>,
        document: Option<Document>,
    },
    Playlist {
        title: String,
        public: bool,
        releases: Vec<i64>,
    },
    Remove {
        target: i64,
    },
    Start {
        release: i64,
        playlist: Option<i64>,
        limit_minutes: i64,
    },
    Close {
        start: i64,
        cancel: bool,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub actor: ResidentId,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub action: Action,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum End {
    Complete,
    Skipped,
    Cancelled,
    Interrupted,
    Unavailable,
    InsufficientFunds,
    Expired,
}

/// The settlement's event seq is the payment id. The starting seq names
/// the reservation, not a second transfer or a second completed stream.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Settlement {
    pub start: i64,
    pub release: i64,
    pub playlist: Option<i64>,
    pub service: Service,
    pub artist: ResidentId,
    pub song: u32,
    pub end: End,
    pub cost_minutes: i64,
    /// Null unless money moved. The ID is this single R6 event, not
    /// another generated payment or a transaction in an external service.
    pub payment_seq: Option<i64>,
    pub currency: String,
    pub fee_minor: i64,
    pub amount_minor: i64,
    pub author_minor: i64,
    pub curator: Option<ResidentId>,
    pub curator_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "effect", rename_all = "snake_case", deny_unknown_fields)]
pub enum Effect {
    Published,
    Collected,
    Removed,
    Reserved { until_minute: i64 },
    Closed { result: Settlement },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
    effect: Effect,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Conflict,
    Stale,
    Invalid,
    Unavailable,
    Busy,
    Budget,
    InsufficientFunds,
    TooEarly,
    TooLate,
    Full,
}

#[derive(Debug, Clone, Serialize)]
struct Release {
    service: Service,
    artist: ResidentId,
    song: u32,
    album: Option<u32>,
    document: Option<Document>,
    minute: i64,
    withdrawn: bool,
    listeners: BTreeSet<ResidentId>,
    completions: i64,
    author_minor: i64,
}

#[derive(Debug, Clone, Serialize)]
struct Playlist {
    owner: ResidentId,
    title: String,
    public: bool,
    releases: Vec<i64>,
}

#[derive(Debug, Clone, Serialize)]
struct Session {
    start: i64,
    release: i64,
    playlist: Option<i64>,
    minute: i64,
    until: i64,
    interrupted: Option<i64>,
    revoked: Option<i64>,
}

#[derive(Default, Debug, Clone, Serialize)]
pub(crate) struct Music {
    releases: BTreeMap<i64, Release>,
    lists: BTreeMap<i64, Playlist>,
    pending: BTreeMap<ResidentId, Session>,
    // (day, minutes spent) on the day the session was started.
    spent: BTreeMap<ResidentId, (i64, i64)>,
    // Only the journal pointers are indexed. No second log or account table.
    receipts: BTreeMap<String, i64>,
    last_minute: i64,
    // Derived entirely from existing R6 actions, even before the first opt-in.
    #[serde(skip)]
    busy_until: BTreeMap<ResidentId, i64>,
}

fn active(w: &World, id: ResidentId, at: SimTime) -> bool {
    w.residents.get(&id).is_some_and(|r| {
        r.alive
            && !r.real
            && r.age(at) >= 18
            && !r.deployed
            && r.jail_until.is_none_or(|end| end <= at)
    })
}

fn work<'a>(
    w: &'a World,
    artist: ResidentId,
    id: u32,
    kind: &str,
    at: SimTime,
) -> Option<&'a Work> {
    w.residents
        .get(&artist)?
        .works
        .iter()
        .find(|v| v.id == id && v.kind == kind && v.published.is_some_and(|t| t <= at))
}

fn token(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}

impl Release {
    fn visible(&self, w: &World, at: SimTime) -> bool {
        !self.withdrawn
            && active(w, self.artist, at)
            && work(w, self.artist, self.song, "song", at).is_some()
            && self
                .album
                .is_none_or(|a| work(w, self.artist, a, "album", at).is_some())
            && self
                .document
                .as_ref()
                .is_none_or(|d| permitted(w, at, self.artist, self.song, d))
    }
}

impl Playlist {
    fn visible(&self, w: &World, at: SimTime, actor: Option<ResidentId>) -> bool {
        (self.public || actor == Some(self.owner)) && active(w, self.owner, at)
    }
}

impl Music {
    pub(crate) fn empty(&self) -> bool {
        self.receipts.is_empty()
    }

    pub(crate) fn observe(&mut self, id: ResidentId, at: SimTime, actions: &[ResolvedAction]) {
        // R6 can already have committed a future action. Conservatively
        // reserve up to the last known end instead of filling apparent gaps.
        let length = actions
            .iter()
            .filter(|a| a.ok)
            .map(|a| a.minutes.max(0))
            .fold(0i64, i64::saturating_add);
        if length == 0 {
            return;
        }
        let end = at.0.saturating_add(length);
        let busy = self.busy_until.entry(id).or_default();
        *busy = (*busy).max(end);
        if let Some(s) = self.pending.get_mut(&id)
            && at.0 < s.until
            && end > s.minute
        {
            let first = at.0.max(s.minute);
            s.interrupted = Some(s.interrupted.map_or(first, |n| n.min(first)));
        }
    }

    /// Recheck each affected reservation at withdrawal time. Restoring a
    /// document later cannot resurrect an interrupted interval.
    pub(crate) fn recheck(w: &mut World, t: SimTime) {
        let revoked: Vec<_> = w
            .music
            .pending
            .iter()
            .filter_map(|(&actor, s)| {
                let r = w.music.releases.get(&s.release)?;
                (!r.visible(w, t) || w.music.owner(w, t, actor, s.release, s.playlist).is_err())
                    .then_some(actor)
            })
            .collect();
        for actor in revoked {
            if let Some(session) = w.music.pending.get_mut(&actor) {
                session.revoked.get_or_insert(t.0);
            }
        }
    }

    fn remaining(&self, id: ResidentId, at: SimTime) -> i64 {
        let day = at.0.div_euclid(MIN_PER_DAY);
        DAILY_MINUTES
            - self
                .spent
                .get(&id)
                .filter(|(d, _)| *d == day)
                .map_or(0, |(_, m)| *m)
    }

    fn reserved(w: &World, id: ResidentId, t: SimTime, len: i64) -> bool {
        let r = &w.residents[&id];
        let m = t.minute_of_day();
        let work = r.occupation.as_ref().map_or_else(
            || {
                if t.weekday() < 5 && r.profession.is_some() {
                    480
                } else {
                    0
                }
            },
            |job| job.schedule.minutes(t),
        );
        // life::week supplies totals, not exact shifts. This experiment
        // keeps a conservative 09:00 block and a waking window.
        let study = if r.studying.is_some() && t.weekday() < 5 {
            150
        } else {
            0
        };
        let busy = work + study;
        m < 420
            || m + len > 1380
            || (busy > 0 && m + len > 540 && m < 540 + busy)
            || w.music
                .busy_until
                .get(&id)
                .is_some_and(|until| *until > t.0)
            || w.paths
                .get(&id)
                .and_then(|p| p.booking.as_ref())
                .is_some_and(|b| b.when.0 < t.0 + len && b.when.0 + 60 > t.0)
    }

    fn owner(
        &self,
        w: &World,
        at: SimTime,
        actor: ResidentId,
        release: i64,
        playlist: Option<i64>,
    ) -> Result<Option<ResidentId>, Reason> {
        let Some(list) = playlist else {
            return Ok(None);
        };
        let p = self
            .lists
            .get(&list)
            .filter(|p| p.visible(w, at, Some(actor)) && p.releases.contains(&release))
            .ok_or(Reason::Unavailable)?;
        Ok((p.owner != actor && p.owner != self.releases[&release].artist).then_some(p.owner))
    }
}

impl Request {
    fn plan(&self, w: &World, at: SimTime) -> Result<Effect, Reason> {
        use Reason::*;
        let actor = self.actor;
        let m = &w.music;
        if !token(&self.world_id)
            || !token(&self.request_id)
            || !(1..(1_i64 << 52)).contains(&self.expected_revision)
            || m.receipts.contains_key(&self.request_id)
            || at.0 < m.last_minute
        {
            return Err(Invalid);
        }
        if self.expected_minute != at.0 || self.expected_revision != w.journal_revision {
            return Err(Stale);
        }
        if !active(w, actor, at) {
            return Err(Unavailable);
        }
        match &self.action {
            Action::Release {
                service,
                song,
                album,
                document,
            } => {
                if work(w, actor, *song, "song", at).is_none()
                    || album.is_some_and(|a| work(w, actor, a, "album", at).is_none())
                    || document.as_ref().is_some_and(|d| {
                        d.world_id != self.world_id
                            || d.kind != "document"
                            || !permitted(w, at, actor, *song, d)
                    })
                {
                    return Err(Unavailable);
                }
                if m.releases.len() >= 4096 {
                    return Err(Full);
                }
                if m.releases.values().any(|r| {
                    !r.withdrawn && r.artist == actor && r.service == *service && r.song == *song
                }) {
                    return Err(Conflict);
                }
                Ok(Effect::Published)
            }
            Action::Playlist {
                title, releases, ..
            } => {
                if title.trim().is_empty()
                    || title.chars().count() > 64
                    || title.chars().any(|c| {
                        c.is_control()
                            || matches!(c,'\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
                    })
                    || !(1..=24).contains(&releases.len())
                    || releases.iter().collect::<BTreeSet<_>>().len() != releases.len()
                {
                    return Err(Invalid);
                }
                if m.lists.len() >= 4096 {
                    return Err(Full);
                }
                let mut service = None;
                for id in releases {
                    let r = m
                        .releases
                        .get(id)
                        .filter(|r| r.visible(w, at))
                        .ok_or(Unavailable)?;
                    if service.replace(r.service).is_some_and(|s| s != r.service) {
                        return Err(Invalid);
                    }
                }
                Ok(Effect::Collected)
            }
            Action::Remove { target } => {
                if m.releases
                    .get(target)
                    .is_some_and(|r| r.artist == actor && !r.withdrawn)
                    || m.lists.get(target).is_some_and(|p| p.owner == actor)
                {
                    Ok(Effect::Removed)
                } else {
                    Err(Unavailable)
                }
            }
            Action::Start {
                release,
                playlist,
                limit_minutes,
            } => {
                if !(1..=TRACK_MINUTES).contains(limit_minutes) {
                    return Err(Invalid);
                }
                m.releases
                    .get(release)
                    .filter(|r| r.artist != actor && r.visible(w, at))
                    .ok_or(Unavailable)?;
                m.owner(w, at, actor, *release, *playlist)?;
                if m.pending.contains_key(&actor) || Music::reserved(w, actor, at, *limit_minutes) {
                    return Err(Busy);
                }
                if *limit_minutes > m.remaining(actor, at) {
                    return Err(Budget);
                }
                if *limit_minutes == TRACK_MINUTES && w.residents[&actor].cash_minor < PRICE_MINOR {
                    return Err(InsufficientFunds);
                }
                Ok(Effect::Reserved {
                    until_minute: at.0 + limit_minutes,
                })
            }
            Action::Close { start, cancel } => {
                let s = m
                    .pending
                    .get(&actor)
                    .filter(|s| s.start == *start)
                    .ok_or(Unavailable)?;
                let r = &m.releases[&s.release];
                let owner = m.owner(w, at, actor, s.release, s.playlist);
                // Do not turn a complete play into a free one by cancelling
                // at the deadline. No implicit charge on a rejected command.
                if *cancel && at.0 >= s.until {
                    return Err(TooLate);
                }
                let end = if *cancel {
                    End::Cancelled
                } else if s.interrupted.is_some() {
                    End::Interrupted
                } else if s.revoked.is_some() || !r.visible(w, at) || owner.is_err() {
                    End::Unavailable
                } else if at.0 < s.until {
                    return Err(TooEarly);
                } else if at.0 - s.until >= MIN_PER_DAY {
                    End::Expired
                } else if s.until - s.minute < TRACK_MINUTES {
                    End::Skipped
                } else if w.residents[&actor].cash_minor < PRICE_MINOR {
                    End::InsufficientFunds
                } else {
                    End::Complete
                };
                let cost_minutes =
                    at.0.min(s.interrupted.unwrap_or(s.until))
                        .min(s.revoked.unwrap_or(s.until))
                        .min(s.until)
                        - s.minute;
                if cost_minutes < 0 {
                    return Err(Stale);
                }
                let amount_minor = if end == End::Complete { PRICE_MINOR } else { 0 };
                let curator = owner.ok().flatten().filter(|_| amount_minor > 0);
                let curator_minor = if curator.is_some() { 1 } else { 0 };
                let author_minor = amount_minor - curator_minor;
                if amount_minor > 0
                    && (w.residents[&r.artist]
                        .cash_minor
                        .checked_add(author_minor)
                        .is_none()
                        || work(w, r.artist, r.song, "song", at)
                            .unwrap()
                            .income_minor
                            .checked_add(author_minor)
                            .is_none()
                        || curator.is_some_and(|c| {
                            w.residents[&c]
                                .cash_minor
                                .checked_add(curator_minor)
                                .is_none()
                        }))
                {
                    return Err(Invalid);
                }
                Ok(Effect::Closed {
                    result: Settlement {
                        start: *start,
                        release: s.release,
                        playlist: s.playlist,
                        service: r.service,
                        artist: r.artist,
                        song: r.song,
                        end,
                        cost_minutes,
                        payment_seq: (amount_minor > 0).then_some(self.expected_revision + 1),
                        currency: "UAH".into(),
                        fee_minor: 0,
                        amount_minor,
                        author_minor,
                        curator,
                        curator_minor,
                    },
                })
            }
        }
    }
}

impl Record {
    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            self.payload_version == 1
                && seq == w.journal_revision + 1
                && self.request.plan(w, at).as_ref() == Ok(&self.effect),
            "music: invalid journal event #{seq}"
        );
        Ok(())
    }

    pub(crate) fn touched(&self) -> Vec<ResidentId> {
        if let Effect::Closed { result } = &self.effect
            && result.amount_minor > 0
        {
            let mut ids = vec![self.request.actor, result.artist];
            ids.extend(result.curator);
            return ids;
        }
        vec![]
    }

    pub(crate) fn apply(&self, w: &mut World, t: SimTime) {
        let seq = w.journal_revision + 1;
        let actor = self.request.actor;
        let m = &mut w.music;
        m.last_minute = t.0;
        m.receipts.insert(self.request.request_id.clone(), seq);
        match &self.request.action {
            Action::Release {
                service,
                song,
                album,
                document,
            } => {
                m.releases.insert(
                    seq,
                    Release {
                        artist: actor,
                        song: *song,
                        album: *album,
                        service: *service,
                        document: document.clone(),
                        minute: t.0,
                        withdrawn: false,
                        listeners: BTreeSet::new(),
                        completions: 0,
                        author_minor: 0,
                    },
                );
            }
            Action::Playlist {
                title,
                releases,
                public,
            } => {
                m.lists.insert(
                    seq,
                    Playlist {
                        owner: actor,
                        title: title.clone(),
                        releases: releases.clone(),
                        public: *public,
                    },
                );
            }
            Action::Remove { target } => {
                if let Some(r) = m.releases.get_mut(target) {
                    r.withdrawn = true;
                } else {
                    m.lists.remove(target);
                }
                Music::recheck(w, t);
            }
            Action::Start {
                release, playlist, ..
            } => {
                if let Effect::Reserved { until_minute } = self.effect {
                    m.pending.insert(
                        actor,
                        Session {
                            start: seq,
                            minute: t.0,
                            until: until_minute,
                            interrupted: None,
                            revoked: None,
                            release: *release,
                            playlist: *playlist,
                        },
                    );
                }
            }
            Action::Close { .. } => {
                let Some(session) = m.pending.remove(&actor) else {
                    return;
                };
                let Effect::Closed { result: p } = &self.effect else {
                    return;
                };
                let day = session.minute.div_euclid(MIN_PER_DAY);
                let used = m.spent.entry(actor).or_insert((day, 0));
                if day != used.0 {
                    *used = (day, 0)
                }
                used.1 += p.cost_minutes;
                if p.end != End::Complete {
                    return;
                }
                let r = m
                    .releases
                    .get_mut(&p.release)
                    .expect("validated reservation");
                r.listeners.insert(actor);
                r.completions += 1;
                r.author_minor += p.author_minor;
                let people = &mut w.residents;
                people.get_mut(&actor).expect("listener").cash_minor -= p.amount_minor;
                let artist = people.get_mut(&p.artist).expect("artist");
                artist.cash_minor += p.author_minor;
                artist
                    .works
                    .iter_mut()
                    .find(|v| v.id == p.song)
                    .expect("song")
                    .income_minor += p.author_minor;
                if let Some(c) = p.curator {
                    people.get_mut(&c).expect("curator").cash_minor += p.curator_minor;
                }
            }
        }
    }
}
