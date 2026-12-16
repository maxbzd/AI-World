//! Typed, opt-in site intentions. The single source of truth is Event::SiteForm.
//! This is not checkout: the quoted total is a ceiling, not a cash delta.
mod attach;
mod journal;
mod links;
mod view;
pub use attach::*;
pub use journal::*;
pub use links::*;
pub use view::*;

use crate::{life, time::SimTime, world::World};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const MAX: i64 = (1 << 53) - 1;

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub world_id: String,
    pub site_id: u64,
    pub page_id: u64,
    pub owner_id: u32,
    pub version: u64,
    pub published_seq: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Service {
    Survey {},
    Booking {
        start_minute: i64,
        duration_minutes: u16,
    },
    Application {},
    Vote {
        left: String,
        right: String,
    },
    Order {},
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Terms {
    pub title: String,
    pub service: Service,
    /// Minor units of the R6 wallet (UAH); no exchange, payment or hold.
    pub unit_minor: i64,
    /// Optional host page from #102, never a caller-provided access flag.
    pub source: Option<Target>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Interest {
    Art,
    Technology,
    City,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Participant,
    Volunteer,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Answer {
    Survey {
        interest: Interest,
        experienced: bool,
    },
    Booking {},
    Application {
        role: Role,
    },
    Vote {
        option: u8,
    },
    Order {
        quantity: u8,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Intent {
    Publish {
        previous: Option<Target>,
        terms: Terms,
    },
    /// Only changes the source edition. All other terms come from the form.
    Attach {
        target: Target,
        source: Target,
    },
    Close {
        target: Target,
    },
    Submit {
        target: Target,
        answer: Answer,
        total_minor: i64,
    },
    Cancel {
        target: Target,
        submission_id: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub request_id: String,
    pub world_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub intent: Intent,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub payload_version: u16,
    pub command: Command,
}

#[derive(Clone, Debug, Serialize)]
pub struct Page {
    pub target: Target,
    pub terms: Terms,
    pub at_minute: i64,
    pub closed: bool,
}

#[derive(Clone, Debug, Serialize)]
pub struct Submission {
    pub submission_id: i64,
    pub target: Target,
    pub actor: u32,
    pub at_minute: i64,
    pub terms: Terms,
    pub answer: Answer,
    pub total_minor: i64,
    pub cancelled_seq: Option<i64>,
}

#[derive(Clone, Debug, Default, Serialize)]
struct Scope {
    pages: BTreeMap<u64, Page>,
    entries: BTreeMap<i64, Submission>,
    receipts: BTreeMap<u32, BTreeMap<String, i64>>,
    // Only Attach enters this map; empty keeps prior journal digests unchanged.
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    first_answer_version: BTreeMap<u64, u64>,
    last_minute: i64,
}

#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Forms(BTreeMap<String, Scope>);

impl Forms {
    pub(crate) fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

// A standalone form is itself a single-page site. No foreign page can be
// asserted by the web client: #107 installs the live bridge in a joint build.
fn source_available(_: &World, _: &str, _: u32, terms: &Terms, _: SimTime) -> bool {
    terms.source.is_none()
}

fn available(w: &World, id: u32, at: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(at) >= 18 && life::available(r, at))
}

fn key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-:".contains(&b))
}
fn line(s: &str, max: usize) -> bool {
    !s.is_empty()
        && s.trim() == s
        && s.chars().count() <= max
        && s.chars().all(|c| {
            !c.is_control()
                && !matches!(c,
            '\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'|'\u{200b}'|'\u{feff}')
        })
}

impl Service {
    fn kind(&self) -> &'static str {
        match self {
            Self::Booking { .. } => "booking",
            Self::Application {} => "application",
            Self::Survey {} => "survey",
            Self::Vote { .. } => "vote",
            Self::Order {} => "order",
        }
    }
}

impl Terms {
    fn valid(&self, now: i64) -> bool {
        if !line(&self.title, 96) || !(0..=9_999_999_999).contains(&self.unit_minor) {
            return false;
        }
        match &self.service {
            Service::Booking {
                start_minute,
                duration_minutes,
            } => {
                let length = i64::from(*duration_minutes);
                (1..=720).contains(&length)
                    && *start_minute > now
                    && *start_minute <= SimTime::from_ymd(9999, 12, 31).0 - length
                    && start_minute.rem_euclid(1440) + length <= 1440
            }
            Service::Vote { left, right } => {
                self.unit_minor == 0
                    && line(left, 48)
                    && line(right, 48)
                    && left.to_lowercase() != right.to_lowercase()
            }
            Service::Order {} => self.unit_minor > 0,
            _ => self.unit_minor == 0,
        }
    }
    fn price(&self, answer: &Answer) -> Result<i64, Reason> {
        match (&self.service, answer) {
            (
                Service::Order {},
                Answer::Order {
                    quantity: n @ 1..=9,
                },
            ) => self
                .unit_minor
                .checked_mul(i64::from(*n))
                .ok_or(Reason::Invalid),
            (Service::Booking { .. }, Answer::Booking {})
            | (Service::Survey {}, Answer::Survey { .. })
            | (Service::Vote { .. }, Answer::Vote { option: 0..=1 })
            | (Service::Application {}, Answer::Application { .. }) => Ok(self.unit_minor),
            _ => Err(Reason::Invalid),
        }
    }
    fn slot(&self) -> Option<(i64, i64)> {
        if let Service::Booking {
            start_minute,
            duration_minutes,
        } = self.service
        {
            Some((start_minute, start_minute + i64::from(duration_minutes)))
        } else {
            None
        }
    }
}

impl Scope {
    fn current(&self, target: &Target) -> Result<&Page, Reason> {
        let p = self
            .pages
            .get(&target.page_id)
            .filter(|p| !p.closed)
            .ok_or(Reason::Unavailable)?;
        if &p.target == target {
            Ok(p)
        } else {
            Err(Reason::Stale)
        }
    }
    fn same_answers(&self, page: &Page, answer: &Target) -> bool {
        let form = &page.target;
        answer == form
            || self
                .first_answer_version
                .get(&form.page_id)
                .is_some_and(|v| {
                    answer.world_id == form.world_id
                        && answer.site_id == form.site_id
                        && answer.page_id == form.page_id
                        && answer.owner_id == form.owner_id
                        && (*v..form.version).contains(&answer.version)
                })
    }
    fn uses_source(&self, intent: &Intent) -> bool {
        let target = match intent {
            Intent::Publish { previous, terms } => {
                if terms.source.is_some() {
                    return true;
                }
                previous.as_ref()
            }
            Intent::Attach { .. } => return true,
            Intent::Cancel { submission_id, .. } => {
                return self
                    .entries
                    .get(submission_id)
                    .is_some_and(|e| e.terms.source.is_some());
            }
            Intent::Submit { target, .. } | Intent::Close { target } => Some(target),
        };
        target
            .and_then(|t| self.pages.get(&t.page_id))
            .is_some_and(|p| p.terms.source.is_some())
    }
    fn receipt(&self, c: &Command) -> Option<i64> {
        self.receipts.get(&c.actor)?.get(&c.request_id).copied()
    }
    fn check_slot(
        &self,
        w: &World,
        actor: u32,
        owner: u32,
        start: i64,
        end: i64,
    ) -> Result<(), Reason> {
        let day = SimTime(start);
        for id in [owner, actor] {
            if !available(w, id, day) {
                return Err(Reason::Unavailable);
            }
            let r = &w.residents[&id];
            // R6 jobs expose day totals, not clock times. Never invent shifts.
            let work = r.occupation.as_ref().map_or_else(
                || {
                    if r.profession.is_some() && day.weekday() < 5 {
                        480
                    } else {
                        0
                    }
                },
                |o| o.schedule.minutes(day),
            );
            let mut used = work
                + if r.studying.is_some() && day.weekday() < 5 {
                    150
                } else {
                    0
                };
            if let Some(b) = w.paths.get(&id).and_then(|p| p.booking.as_ref()) {
                if start < b.when.0 + 45 && b.when.0 < end {
                    return Err(Reason::Busy);
                }
                if b.when.0 / 1440 == start / 1440 {
                    used += 45;
                }
            }
            for e in self
                .entries
                .values()
                .filter(|e| e.cancelled_seq.is_none() && (e.actor == id || e.target.owner_id == id))
            {
                if let Some((a, b)) = e.terms.slot() {
                    if start < b && a < end {
                        return Err(Reason::Busy);
                    }
                    if a / 1440 == start / 1440 {
                        used += b - a;
                    }
                }
            }
            if used + end - start > 1440 {
                return Err(Reason::Busy);
            }
        }
        Ok(())
    }
}

impl Record {
    fn validate(&self, w: &World, at: SimTime) -> Result<(), Reason> {
        let c = &self.command;
        if self.payload_version != 1
            || !key(&c.world_id)
            || !key(&c.request_id)
            || !(1..MAX).contains(&c.expected_revision)
        {
            return Err(Reason::Invalid);
        }
        let empty = Scope::default();
        let scope = w.forms.0.get(&c.world_id).unwrap_or(&empty);
        if c.expected_revision != w.journal_revision
            || c.expected_minute != at.0
            || at.0 < scope.last_minute
        {
            return Err(Reason::Stale);
        }
        if !available(w, c.actor, at) {
            return Err(Reason::Unavailable);
        }
        if scope.receipt(c).is_some() {
            return Err(Reason::Conflict);
        }
        match &c.intent {
            Intent::Publish { previous, terms } => {
                if !terms.valid(at.0) {
                    return Err(Reason::Invalid);
                }
                if !source_available(w, &c.world_id, c.actor, terms, at) {
                    return Err(Reason::Unavailable);
                }
                if let Some(target) = previous {
                    let p = scope.current(target)?;
                    if p.target.owner_id != c.actor {
                        return Err(Reason::Unavailable);
                    }
                    if std::mem::discriminant(&p.terms.service)
                        != std::mem::discriminant(&terms.service)
                        || p.terms.source.as_ref().map(|s| (s.site_id, s.page_id))
                            != terms.source.as_ref().map(|s| (s.site_id, s.page_id))
                        || p.terms == *terms
                    {
                        return Err(Reason::Invalid);
                    }
                } else if scope
                    .pages
                    .values()
                    .filter(|p| p.target.owner_id == c.actor && !p.closed)
                    .count()
                    >= 32
                {
                    return Err(Reason::Limit);
                }
            }
            Intent::Attach { target, source } => {
                scope.check_attach(w, &c.world_id, c.actor, target, source, at)?;
            }
            Intent::Close { target } => {
                if scope.current(target)?.target.owner_id != c.actor {
                    return Err(Reason::Unavailable);
                }
            }
            Intent::Submit {
                target,
                answer,
                total_minor,
            } => {
                let p = scope.current(target)?;
                let owner = target.owner_id;
                if c.actor == owner
                    || !available(w, owner, at)
                    || !source_available(w, &c.world_id, owner, &p.terms, at)
                {
                    return Err(Reason::Unavailable);
                }
                if !p.terms.valid(at.0) {
                    return Err(Reason::Expired);
                }
                if p.terms.price(answer)? != *total_minor {
                    return Err(Reason::Price);
                }
                if *total_minor > 0 && w.residents[&c.actor].cash_minor < *total_minor {
                    return Err(Reason::Funds);
                }
                if scope.entries.values().any(|e| {
                    e.cancelled_seq.is_none()
                        && e.actor == c.actor
                        && scope.same_answers(p, &e.target)
                }) {
                    return Err(Reason::Duplicate);
                }
                if let Some((a, b)) = p.terms.slot() {
                    scope.check_slot(w, c.actor, owner, a, b)?;
                }
            }
            Intent::Cancel {
                target,
                submission_id,
            } => {
                let e = scope
                    .entries
                    .get(submission_id)
                    .filter(|e| e.actor == c.actor && &e.target == target)
                    .ok_or(Reason::Unavailable)?;
                if e.cancelled_seq.is_some() {
                    return Err(Reason::Duplicate);
                }
                if e.terms.slot().is_some_and(|(start, _)| start <= at.0) {
                    return Err(Reason::Expired);
                }
            }
        }
        Ok(())
    }

    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            w.journal_revision.checked_add(1) == Some(seq) && self.validate(w, at).is_ok(),
            "invalid site form at seq {seq}"
        );
        Ok(())
    }
    pub(crate) fn project(&self, w: &mut World, at: SimTime) {
        let c = &self.command;
        let seq = w.journal_revision + 1;
        let scope = w.forms.0.entry(c.world_id.clone()).or_default();
        scope
            .receipts
            .entry(c.actor)
            .or_default()
            .insert(c.request_id.clone(), seq);
        scope.last_minute = at.0;
        match &c.intent {
            Intent::Publish { previous, terms } => {
                let id = previous.as_ref().map_or(seq as u64, |p| p.page_id);
                let target = Target {
                    world_id: c.world_id.clone(),
                    site_id: id,
                    page_id: id,
                    owner_id: c.actor,
                    version: previous.as_ref().map_or(1, |p| p.version + 1),
                    published_seq: seq,
                };
                scope.first_answer_version.remove(&id);
                scope.pages.insert(
                    id,
                    Page {
                        target,
                        terms: terms.clone(),
                        at_minute: at.0,
                        closed: false,
                    },
                );
            }
            Intent::Attach { target, source } => {
                scope
                    .first_answer_version
                    .entry(target.page_id)
                    .or_insert(target.version);
                let page = scope.pages.get_mut(&target.page_id).unwrap();
                page.target.version += 1;
                page.target.published_seq = seq;
                page.terms.source = Some(source.clone());
                page.at_minute = at.0;
            }
            Intent::Close { target } => scope.pages.get_mut(&target.page_id).unwrap().closed = true,
            Intent::Submit {
                target,
                answer,
                total_minor,
            } => {
                let terms = scope.pages[&target.page_id].terms.clone();
                scope.entries.insert(
                    seq,
                    Submission {
                        submission_id: seq,
                        target: target.clone(),
                        actor: c.actor,
                        at_minute: at.0,
                        terms,
                        answer: answer.clone(),
                        total_minor: *total_minor,
                        cancelled_seq: None,
                    },
                );
            }
            Intent::Cancel { submission_id, .. } => {
                scope.entries.get_mut(submission_id).unwrap().cancelled_seq = Some(seq)
            }
        }
    }
}
