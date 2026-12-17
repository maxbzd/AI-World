//! #127. A studio makes one arrangement per signed agreement. This is not
//! an extra revenue stream for an existing WorkMonthly item. A patron can
//! pay for a finished arrangement once; there is no source of new money.
mod desk;
pub use desk::{Desk, Snapshot};

use crate::{
    life::{self, Change, Entry},
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const SESSION: i64 = 45;
const MAX_FEE: i64 = 100_000_000;
const MAX_PEOPLE: usize = 16;
const MAX_PROJECTS: usize = 256;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Author,
    Performer,
    Director,
    Editor,
    Organizer,
}

/// Typed creative inputs, not untrusted instructions. An arrangement is
/// eight pitches, accents, tempo, editing order and number of takes played.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "role", rename_all = "snake_case", deny_unknown_fields)]
pub enum Part {
    Author { notes: [u8; 8] },
    Performer { accents: [u8; 8] },
    Director { bpm: u16 },
    Editor { rotate: u8 },
    Organizer { repeats: u8 },
}
impl Part {
    fn role(&self) -> Result<Role> {
        Ok(match self {
            Self::Author { notes }
                if notes.iter().all(|x| *x <= 7) && notes.iter().any(|x| *x != notes[0]) =>
            {
                Role::Author
            }
            Self::Performer { accents } if accents.iter().all(|x| (1..=9).contains(x)) => {
                Role::Performer
            }
            Self::Director { bpm: 60..=180 } => Role::Director,
            Self::Editor { rotate: 0..=7 } => Role::Editor,
            Self::Organizer { repeats: 1..=4 } => Role::Organizer,
            _ => bail!("BadContribution"),
        })
    }
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Credit {
    pub member: u32,
    pub roles: Vec<Role>,
    pub bps: u16,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Deal {
    pub studio: i64,
    pub title: String,
    /// R6 absolute minutes. This session is remote, in the world's clock.
    pub slot: SimTime,
    pub deadline: SimTime,
    pub patron: Option<u32>,
    pub fee_minor: i64,
    pub cast: Vec<Credit>,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Found {
        title: String,
    },
    Invite {
        studio: i64,
        member: u32,
    },
    Join {
        studio: i64,
    },
    Leave {
        studio: i64,
    },
    Plan {
        deal: Deal,
    },
    Sign {
        project: i64,
        after_exit: bool,
        parts: Vec<Part>,
    },
    Record {
        project: i64,
    },
    Release {
        project: i64,
    },
    Cancel {
        project: i64,
    },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Stamp {
    pub world_id: String,
    pub seed: u64,
    pub expected_revision: i64,
    pub expected_minute: SimTime,
    pub journal: String,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stamp: Stamp,
    pub actor: u32,
    pub request_id: String,
    pub action: Action,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Mix {
    pub notes: [u8; 8],
    pub accents: [u8; 8],
    pub bpm: u16,
    pub repeats: u8,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Payment {
    pub member: u32,
    pub amount_minor: i64,
}
#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Evidence {
    pub minutes_per_member: i64,
    pub mix: Option<Mix>,
    /// Balanced wallet changes on release, sorted credits after the debit.
    pub transfers: Vec<Payment>,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub payload_version: u8,
    pub seq: i64,
    pub request: Request,
    pub effect: Evidence,
}
#[derive(Clone, Debug, Serialize)]
pub struct Studio {
    pub title: String,
    pub producer: Option<u32>,
    /// Sequence of admission distinguishes an exit followed by a rejoin.
    pub members: BTreeMap<u32, i64>,
    pub invited: BTreeSet<u32>,
}
#[derive(Clone, Debug, Serialize)]
pub struct Signature {
    pub seq: i64,
    pub after_exit: bool,
    pub parts: Vec<Part>,
}
#[derive(Clone, Debug, Serialize)]
pub struct Project {
    pub producer: u32,
    pub deal: Deal,
    pub admissions: BTreeMap<u32, i64>,
    pub signed: BTreeMap<u32, Signature>,
    pub recording: Option<(i64, Mix)>,
    pub release: Option<i64>,
    pub cancelled: Option<i64>,
}
#[derive(Clone, Debug, Default)]
pub struct Ledger {
    studios: BTreeMap<i64, Studio>,
    projects: BTreeMap<i64, Project>,
    receipts: BTreeMap<(String, String), Record>,
    // No new clock. R6 can already have committed activities after
    // the displayed minute (a turn resolves several intents together).
    committed_until: BTreeMap<u32, i64>,
    last_seq: i64,
}

fn adult(w: &World, id: u32, t: SimTime) -> Result<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| !r.real && r.age(t) >= 18 && life::available(r, t))
        .context("Unavailable")
}
fn label(s: &str) -> Result<()> {
    ensure!(
        !s.trim().is_empty()
            && s.trim() == s
            && s.chars().count() <= 80
            && !s
                .chars()
                .any(|c| c.is_control()
                    || matches!(c,'\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')),
        "BadTitle"
    );
    Ok(())
}
/// Equal fractional remainders are settled by resident ID, never list position.
pub fn split(cast: &[Credit], fee: i64) -> Result<Vec<Payment>> {
    ensure!(
        (0..=MAX_FEE).contains(&fee) && (2..=5).contains(&cast.len()),
        "BadTerms"
    );
    let mut ids = BTreeSet::new();
    ensure!(
        cast.iter()
            .all(|p| p.member != 0 && ids.insert(p.member) && (fee == 0 || p.bps > 0)),
        "BadCast"
    );
    let total: u32 = cast.iter().map(|p| u32::from(p.bps)).sum();
    if fee == 0 {
        ensure!(total == 0, "FreeMeansFree");
        return Ok(vec![]);
    }
    ensure!(total == 10_000, "BadShares");
    let mut shares: Vec<_> = cast
        .iter()
        .map(|p| {
            let n = fee * i64::from(p.bps);
            (
                n % 10_000,
                Payment {
                    member: p.member,
                    amount_minor: n / 10_000,
                },
            )
        })
        .collect();
    let left = fee - shares.iter().map(|(_, p)| p.amount_minor).sum::<i64>();
    shares.sort_by_key(|(r, p)| (std::cmp::Reverse(*r), p.member));
    for (_, p) in shares.iter_mut().take(left as usize) {
        p.amount_minor += 1;
    }
    shares.sort_by_key(|(_, p)| p.member);
    Ok(shares.into_iter().map(|(_, p)| p).collect())
}

fn schedule(w: &World, id: u32, t: SimTime) -> Result<()> {
    let r = adult(w, id, t)?;
    let end = t.plus_minutes(SESSION);
    // Decline known wakes rather than suppressing another ordinary turn.
    ensure!(
        !w.artists.committed_until.get(&id).is_some_and(|x| *x > t.0)
            && t.next_periodic(crate::sim::weekly_phase(id), crate::time::MIN_PER_WEEK) >= end
            && !r.wake_at.is_some_and(|x| x >= t && x < end)
            && !w
                .agendas
                .get(&id)
                .is_some_and(|agenda| agenda.active.iter().any(|p| p.due > t && p.due < end)),
        "Busy"
    );
    // R6 only defines daily work duration. Assume a 09:00 start,
    // 30 minutes' return, 150 minutes for current studies on weekdays.
    let job = r.occupation.as_ref().map_or_else(
        || {
            if r.profession.is_some() && t.weekday() < 5 {
                480
            } else {
                0
            }
        },
        |j| j.schedule.minutes(t),
    );
    let school = if r.studying.is_some() && t.weekday() < 5 {
        150
    } else {
        0
    };
    ensure!(t.minute_of_day() >= 9 * 60 + job + school + 30, "Shift");
    if let Some(p) = w.paths.get(&id) {
        ensure!(
            p.pending.is_none()
                && !p
                    .last_session
                    .is_some_and(|last| t.0 - last.0 < MIN_PER_DAY)
                && !p.booking.as_ref().is_some_and(
                    |b| b.when < t.plus_minutes(SESSION) && b.when.plus_minutes(90) > t
                )
                && !p.history.iter().any(|e| e.minutes > 0
                    && e.at < t.plus_minutes(SESSION)
                    && e.at.0.saturating_add(e.minutes) > t.0),
            "Busy"
        );
    }
    Ok(())
}
fn render(p: &Project) -> Result<Mix> {
    let mut m = Mix {
        notes: [0; 8],
        accents: [0; 8],
        bpm: 0,
        repeats: 0,
    };
    let mut rotate = 0;
    for c in &p.deal.cast {
        for part in &p.signed.get(&c.member).context("MissingConsent")?.parts {
            match part {
                Part::Author { notes } => m.notes = *notes,
                Part::Performer { accents } => m.accents = *accents,
                Part::Director { bpm } => m.bpm = *bpm,
                Part::Editor { rotate: n } => rotate = *n,
                Part::Organizer { repeats } => m.repeats = *repeats,
            }
        }
    }
    m.notes.rotate_left(rotate.into());
    m.accents.rotate_left(rotate.into());
    Ok(m)
}
impl Ledger {
    pub(crate) fn observe(
        &mut self,
        id: u32,
        at: SimTime,
        actions: &[crate::model::ResolvedAction],
    ) {
        let minutes = actions
            .iter()
            .fold(0i64, |acc, a| acc.saturating_add(a.minutes.max(0)));
        if minutes > 0 {
            let end = at.0.saturating_add(minutes);
            let through = self.committed_until.entry(id).or_default();
            *through = (*through).max(end);
        }
    }
    pub(crate) fn digest(&self, seed: u64) -> u64 {
        if self.receipts.is_empty() {
            return seed;
        }
        // Include the artistic state, not the location of this copy or
        // opaque file-bound anti-staleness tokens in request receipts.
        let projection = serde_json::to_vec(&(&self.studios, &self.projects))
            .expect("artists projection serializes");
        crate::rng::mix(seed, crate::rng::fnv1a(&projection))
    }

    fn studio(&self, id: i64) -> Result<&Studio> {
        self.studios.get(&id).context("NoStudio")
    }
    fn project(&self, id: i64) -> Result<&Project> {
        let p = self.projects.get(&id).context("NoContract")?;
        ensure!(p.release.is_none() && p.cancelled.is_none(), "Closed");
        Ok(p)
    }
    fn plan(&self, w: &World, actor: u32, t: SimTime, d: &Deal) -> Result<()> {
        let s = self.studio(d.studio)?;
        ensure!(s.producer == Some(actor), "NotProducer");
        ensure!(self.projects.len() < MAX_PROJECTS, "ArchiveFull");
        label(&d.title)?;
        ensure!(
            d.slot > t
                && d.slot <= t.plus_days(30)
                && (19 * 60..=22 * 60 - SESSION).contains(&d.slot.minute_of_day())
                && d.deadline >= d.slot.plus_minutes(SESSION)
                && d.deadline <= d.slot.plus_days(30),
            "BadDates"
        );
        split(&d.cast, d.fee_minor)?;
        let mut roles = BTreeSet::new();
        for c in &d.cast {
            adult(w, c.member, t)?;
            ensure!(
                s.members.contains_key(&c.member) && !c.roles.is_empty(),
                "NotMember"
            );
            for role in &c.roles {
                ensure!(roles.insert(*role), "DuplicateRole");
                ensure!(
                    *role != Role::Organizer || c.member == actor,
                    "NotOrganizer"
                );
            }
        }
        ensure!(roles.len() == 5, "MissingRole");
        match d.patron {
            None => ensure!(d.fee_minor == 0, "NeedPatron"),
            Some(p) => {
                adult(w, p, t)?;
                ensure!(
                    d.fee_minor > 0 && !d.cast.iter().any(|c| c.member == p),
                    "BadPatron"
                )
            }
        }
        Ok(())
    }
    fn prepare(&self, w: &World, t: SimTime, seq: i64, r: &Request) -> Result<Evidence> {
        let a = r.actor;
        ensure!(
            seq > 1
                && seq > self.last_seq
                && r.stamp.expected_revision == seq - 1
                && t == r.stamp.expected_minute
                && r.stamp.seed == w.seed
                && t >= w.start,
            "Stale"
        );
        ensure!(
            r.stamp.world_id.len() == 16
                && r.stamp.world_id.bytes().all(|b| b.is_ascii_hexdigit())
                && r.stamp.journal.len() == 16
                && r.stamp.journal.bytes().all(|b| b.is_ascii_hexdigit()),
            "BadStamp"
        );
        ensure!(
            (1..=80).contains(&r.request_id.len())
                && r.request_id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"-_:.".contains(&b)),
            "BadRequestId"
        );
        ensure!(
            !self
                .receipts
                .contains_key(&(r.stamp.world_id.clone(), r.request_id.clone())),
            "Duplicate"
        );
        ensure!(self.receipts.len() < 8192, "ArchiveFull");
        adult(w, a, t)?;
        let mut effect = Evidence::default();
        match &r.action {
            Action::Found { title } => {
                label(title)?;
                ensure!(self.studios.len() < 128, "StudioLimit");
            }
            Action::Invite { studio, member } => {
                let s = self.studio(*studio)?;
                ensure!(s.producer == Some(a), "NotProducer");
                adult(w, *member, t)?;
                ensure!(
                    !s.members.contains_key(member)
                        && !s.invited.contains(member)
                        && s.invited.len() + s.members.len() < MAX_PEOPLE,
                    "Roster"
                );
            }
            Action::Join { studio } => {
                let s = self.studio(*studio)?;
                ensure!(
                    s.producer.is_some() && s.invited.contains(&a),
                    "NoInvitation"
                );
            }
            Action::Leave { studio } => {
                ensure!(self.studio(*studio)?.members.contains_key(&a), "NotMember")
            }
            Action::Plan { deal } => self.plan(w, a, t, deal)?,
            Action::Sign { project, parts, .. } => {
                let p = self.project(*project)?;
                let s = self.studio(p.deal.studio)?;
                let c = p
                    .deal
                    .cast
                    .iter()
                    .find(|c| c.member == a)
                    .context("NotCast")?;
                ensure!(
                    t <= p.deal.slot
                        && p.recording.is_none()
                        && !p.signed.contains_key(&a)
                        && s.members.get(&a) == p.admissions.get(&a),
                    "NotSignable"
                );
                let mut roles = BTreeSet::new();
                ensure!(parts.len() == c.roles.len(), "MissingPart");
                for part in parts {
                    let role = part.role()?;
                    ensure!(c.roles.contains(&role) && roles.insert(role), "WrongRole")
                }
            }
            Action::Record { project } => {
                let p = self.project(*project)?;
                let s = self.studio(p.deal.studio)?;
                ensure!(p.producer == a && s.producer == Some(a), "NotProducer");
                ensure!(p.recording.is_none() && t == p.deal.slot, "NotSession");
                for c in &p.deal.cast {
                    ensure!(
                        s.members.get(&c.member) == p.admissions.get(&c.member),
                        "ChangedCast"
                    );
                    schedule(w, c.member, t)?;
                }
                effect.mix = Some(render(p)?);
                effect.minutes_per_member = SESSION;
            }
            Action::Release { project } => {
                let p = self.project(*project)?;
                let d = &p.deal;
                let s = self.studio(d.studio)?;
                ensure!(
                    p.recording.is_some() && t >= d.slot.plus_minutes(SESSION) && t <= d.deadline,
                    "NotReady"
                );
                ensure!(d.patron.unwrap_or(p.producer) == a, "WrongBuyer");
                for c in &d.cast {
                    ensure!(
                        s.members.get(&c.member) == p.admissions.get(&c.member)
                            || p.signed
                                .get(&c.member)
                                .is_some_and(|grant| grant.after_exit),
                        "GrantExpired"
                    );
                    ensure!(
                        w.residents.get(&c.member).is_some_and(|r| r.alive),
                        "RecipientUnavailable"
                    );
                }
                if d.fee_minor > 0 {
                    ensure!(
                        w.residents[&a].cash_minor >= d.fee_minor,
                        "InsufficientFunds"
                    );
                    effect.transfers.push(Payment {
                        member: a,
                        amount_minor: -d.fee_minor,
                    });
                    effect.transfers.extend(split(&d.cast, d.fee_minor)?);
                    for p in &effect.transfers {
                        w.residents[&p.member]
                            .cash_minor
                            .checked_add(p.amount_minor)
                            .context("Overflow")?;
                    }
                }
            }
            Action::Cancel { project } => {
                let p = self.project(*project)?;
                let owner = self.studio(p.deal.studio)?.producer;
                ensure!(
                    a == p.producer
                        || owner == Some(a)
                        || (p.recording.is_none() && p.admissions.contains_key(&a)),
                    "CannotCancel"
                );
            }
        }
        Ok(effect)
    }
}

pub(crate) fn check(w: &World, t: SimTime, seq: i64, record: &Record) -> Result<()> {
    ensure!(
        record.seq == seq && record.payload_version == 1,
        "WrongArtistsVersionOrSeq"
    );
    ensure!(
        w.artists.prepare(w, t, seq, &record.request)? == record.effect,
        "WrongArtistsReceipt"
    );
    Ok(())
}
/// The projection is rebuilt on every replay, even when new commands are disabled.
pub(crate) fn apply(w: &mut World, t: SimTime, record: &Record) {
    // Public World::apply is also used on loose event fragments. Never pay
    // through that route if a check failed. Complete replays return an error.
    if check(w, t, record.seq, record).is_err() {
        return;
    }
    let r = &record.request;
    let a = r.actor;
    let id = record.seq;
    let log = &mut w.artists;
    log.last_seq = id;
    match &r.action {
        Action::Found { title } => {
            log.studios.insert(
                id,
                Studio {
                    title: title.clone(),
                    producer: Some(a),
                    members: BTreeMap::from([(a, id)]),
                    invited: BTreeSet::new(),
                },
            );
        }
        Action::Invite { studio, member } => {
            log.studios.get_mut(studio).unwrap().invited.insert(*member);
        }
        Action::Join { studio } => {
            let s = log.studios.get_mut(studio).unwrap();
            s.invited.remove(&a);
            s.members.insert(a, id);
        }
        Action::Leave { studio } => {
            let s = log.studios.get_mut(studio).unwrap();
            s.members.remove(&a);
            if s.producer == Some(a) {
                s.producer = s.members.keys().next().copied();
                s.invited.clear();
            }
        }
        Action::Plan { deal } => {
            let members = &log.studios[&deal.studio].members;
            let admissions = deal
                .cast
                .iter()
                .map(|c| (c.member, members[&c.member]))
                .collect();
            log.projects.insert(
                id,
                Project {
                    producer: a,
                    deal: deal.clone(),
                    admissions,
                    signed: BTreeMap::new(),
                    recording: None,
                    release: None,
                    cancelled: None,
                },
            );
        }
        Action::Sign {
            project,
            after_exit,
            parts,
        } => {
            log.projects.get_mut(project).unwrap().signed.insert(
                a,
                Signature {
                    seq: id,
                    after_exit: *after_exit,
                    parts: parts.clone(),
                },
            );
        }
        Action::Record { project } => {
            let p = log.projects.get_mut(project).unwrap();
            p.recording = Some((id, record.effect.mix.clone().unwrap()));
            for c in &p.deal.cast {
                let change = Change::Session {
                    entry: Entry {
                        at: t,
                        activity: "ensemble".into(),
                        subject: "music".into(),
                        note: format!("Запись в студии · проект №{project}"),
                        change: 0.,
                        minutes: SESSION,
                    },
                    skill: None,
                    strain: 1.25,
                    social: 2.,
                };
                w.paths.entry(c.member).or_default().apply(t, &change);
            }
        }
        Action::Release { project } => {
            log.projects.get_mut(project).unwrap().release = Some(id);
            for payment in &record.effect.transfers {
                let member = w.residents.get_mut(&payment.member).unwrap();
                member.cash_minor += payment.amount_minor;
                member.life.peak_cash = member.life.peak_cash.max(member.cash_minor);
            }
        }
        Action::Cancel { project } => log.projects.get_mut(project).unwrap().cancelled = Some(id),
    }
    log.receipts.insert(
        (r.stamp.world_id.clone(), r.request_id.clone()),
        record.clone(),
    );
}
