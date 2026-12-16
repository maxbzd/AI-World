//! Local, opt-in communities. One club can operate a Telegram bulletin and
//! discussion plus a Discord server with a separately granted voice room.
//! Principals are R6 residents, not invented accounts. No network or media IO.
use crate::{
    events::Event, life, model::ResidentId as Person, sim::Sim, time::SimTime as Time, world::World,
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

mod calendar;
pub(crate) use calendar::Slot;
mod engine;
pub use engine::Record;
mod view;
use calendar::*;
pub use view::Board;

pub type Id = u64; // source seq in the existing R6 journal
type Check = std::result::Result<(), &'static str>;
const DENY: &str = "unavailable";
const BUSY: &str = "calendar_conflict";
const STALE: &str = "refresh";
fn need(ok: bool) -> Check {
    if ok { Ok(()) } else { Err(DENY) }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Answer {
    Yes,
    Later,
    No,
}

/// No arbitrary operations, booleans claiming success or proposed IDs.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(
    tag = "kind",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Command {
    Found {
        channel: String,
        local: bool,
    },
    Subscribe {
        on: bool,
    },
    Invite {
        person: Person,
    },
    Join {
        accept: bool,
    },
    Moderator {
        person: Person,
        on: bool,
    },
    Voice {
        person: Person,
        on: bool,
    },
    Remove {
        person: Person,
    },
    Transfer {
        person: Person,
    },
    Draft {
        text: String,
    },
    Queue {
        draft: Id,
        release: Time,
    },
    Withdraw {
        draft: Id,
    },
    Comment {
        post: Id,
        text: String,
    },
    Hide {
        comment: Id,
    },
    Schedule {
        title: String,
        start: Time,
        minutes: i64,
        voice: bool,
    },
    Ask {
        meeting: Id,
        person: Person,
    },
    Respond {
        meeting: Id,
        answer: Answer,
    },
    Cancel {
        meeting: Id,
    },
}
impl Command {
    fn cost(&self) -> i64 {
        match self {
            Self::Draft { text } => 13 + 2 * text.chars().count().div_ceil(100) as i64,
            Self::Comment { .. } => 2,
            _ => 0, // administration; attendance charged only on actual entry
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub expected_revision: Id,
    pub now_minute: Time,
    pub request_id: String,
    pub actor: Person,
    /// None only to found a club. Use the receipt's event reference thereafter.
    pub target: Option<Id>,
    pub action: Command,
}
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: &'static str,
    pub event_refs: Vec<Id>,
    pub revision: Id,
    pub cost_minutes: i64,
    pub amount_minor: i64,
}

#[derive(Debug, Clone)]
struct Draft {
    writer: Person,
    text: String,
    release: Option<Time>,
    published: Option<(Time, Id)>,
}
#[derive(Debug, Clone)]
struct Meeting {
    title: String,
    slot: Slot,
    voice: bool,
    invited: Set<Person>,
    replies: Map<Person, Answer>,
    closed: Option<Outcome>,
}
#[derive(Debug, Clone)]
enum Outcome {
    Cancelled(Id),
    Started(Id, Set<Person>),
}
#[derive(Debug, Clone, Default)]
struct Club {
    name: String,
    city: Option<String>,
    owner: Person,
    subscribers: Set<Person>,
    invited: Map<Person, Person>,
    members: Set<Person>,
    moderators: Set<Person>,
    voice: Set<Person>,
    drafts: Map<Id, Draft>,
    comments: Map<Id, (Id, Person, String)>,
    meetings: Map<Id, Meeting>,
}
#[derive(Debug, Clone, Default)]
pub(crate) struct State {
    pub(crate) revision: Id,
    scope: String,
    enabled: bool,
    clubs: Map<Id, Club>,
    // Request IDs point to original records, never a copy of private bodies.
    done: Map<String, Id>,
    pub(crate) fingerprint: Option<u64>,
    /// Derived pending tasks, keyed by the originating command.
    due: Map<Id, (Time, Id, Job)>,
    /// Upper bound of previously resolved action chains (which can run
    /// ahead of the visible clock). Never used by the OFF scheduler.
    pub(crate) committed: Map<Person, Time>,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
enum Job {
    Release(Id),
    Decide(Id, Person),
    Start(Id),
}

fn eligible(w: &World, who: Person, t: Time) -> bool {
    w.residents
        .get(&who)
        .is_some_and(|p| !p.real && p.age(t) >= 18 && life::available(p, t))
}
fn text_ok(s: &str, n: usize) -> bool {
    !s.trim().is_empty() && s.chars().count() <= n && !s.chars().any(char::is_control)
}
fn future(t: Time, x: Time) -> bool {
    x > t && x <= t.plus_days(30) && x <= Time::from_ymd(9999, 12, 31)
}
impl Club {
    fn local(&self, w: &World, p: Person, t: Time) -> bool {
        eligible(w, p, t)
            && self.city.as_ref().is_none_or(|city| {
                let r = &w.residents[&p];
                r.away_now(t).unwrap_or(&r.city) == city
            })
    }
    fn member(&self, w: &World, p: Person, t: Time) -> bool {
        self.members.contains(&p) && self.local(w, p, t)
    }
    fn staff(&self, p: Person) -> bool {
        self.owner == p || self.moderators.contains(&p)
    }
    fn room(&self, w: &World, p: Person, t: Time, voice: bool) -> bool {
        self.member(w, p, t) && (!voice || self.voice.contains(&p))
    }
    fn invitation(&self, w: &World, p: Person, t: Time) -> bool {
        self.local(w, p, t)
            && self
                .invited
                .get(&p)
                .is_some_and(|a| self.staff(*a) && self.member(w, *a, t))
    }
}

impl Request {
    fn validate(&self, w: &World, t: Time) -> Check {
        use Command::*;
        let s = &w.communities;
        let p = self.actor;
        need(
            s.enabled
                && eligible(w, p, t)
                && self.now_minute == t
                && self.expected_revision == s.revision
                && self.world_id.len() == 32
                && self.world_id.bytes().all(|c| c.is_ascii_hexdigit())
                && !self.request_id.is_empty()
                && self.request_id.len() <= 96
                && self
                    .request_id
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b":._-".contains(&c))
                && !s.done.contains_key(&self.request_id),
        )?;
        if let Found { channel, .. } = &self.action {
            return need(self.target.is_none() && text_ok(channel, 80));
        }
        let c = s.clubs.get(&self.target.ok_or(DENY)?).ok_or(DENY)?;
        let member = |x| c.member(w, x, t);
        let staff = c.staff(p);
        let owner = c.owner == p;
        let pending = |id: &Id| {
            c.drafts
                .get(id)
                .filter(|d| d.published.is_none())
                .ok_or(DENY)
        };
        let open = |id: &Id| {
            c.meetings
                .get(id)
                .filter(|m| m.closed.is_none() && m.slot.start > t)
                .ok_or(DENY)
        };
        match &self.action {
            Subscribe { on } => return need(c.subscribers.contains(&p) != *on),
            Join { .. } => return need(c.invitation(w, p, t)),
            _ => need(member(p))?,
        }
        match &self.action {
            Invite { person: x } => need(
                staff && !c.members.contains(x) && !c.invitation(w, *x, t) && c.local(w, *x, t),
            )?,
            Moderator { person: x, on } => {
                need(owner && p != *x && member(*x) && c.moderators.contains(x) != *on)?
            }
            Voice { person: x, on } => {
                need(staff && member(*x) && (owner || !c.staff(*x)) && c.voice.contains(x) != *on)?
            }
            Remove { person: x } => need(
                (p == *x || (staff && (owner || !c.staff(*x))))
                    && *x != c.owner
                    && (c.members.contains(x) || c.invited.contains_key(x)),
            )?,
            Transfer { person: x } => need(owner && p != *x && member(*x))?,
            Draft { text } => need(staff && text_ok(text, 1000))?,
            Queue { draft, release } => {
                let d = pending(draft)?;
                need(
                    owner
                        && d.release.is_none()
                        && c.staff(d.writer)
                        && member(d.writer)
                        && future(t, *release),
                )?;
            }
            Withdraw { draft } => {
                let d = pending(draft)?;
                need(owner || d.writer == p)?
            }
            Comment { post, text } => need(
                text_ok(text, 500) && c.drafts.get(post).is_some_and(|d| d.published.is_some()),
            )?,
            Hide { comment } => need(
                c.comments
                    .get(comment)
                    .is_some_and(|(_, author, _)| staff || *author == p),
            )?,
            Schedule {
                title,
                start,
                minutes,
                voice,
            } => need(
                staff
                    && (!voice || c.voice.contains(&p))
                    && text_ok(title, 120)
                    && future(t, *start)
                    && (5..=120).contains(minutes)
                    && start.0 - t.0 >= 2
                    && start.minute_of_day() + minutes <= 1440,
            )?,
            Ask { meeting, person: x } => {
                let m = open(meeting)?;
                need(
                    staff
                        && c.room(w, p, t, m.voice)
                        && c.room(w, *x, t, m.voice)
                        && m.slot.start.0 - t.0 >= 2
                        && !m.invited.contains(x),
                )?;
            }
            Respond { meeting, answer } => {
                let m = open(meeting)?;
                need(
                    c.room(w, p, t, m.voice)
                        && m.invited.contains(&p)
                        && m.replies.get(&p) != Some(answer),
                )?;
                if *answer == Answer::Yes && !free(w, p, m.slot, None) {
                    return Err(BUSY);
                }
            }
            Cancel { meeting } => need(staff && c.room(w, p, t, open(meeting)?.voice))?,
            _ => return Err(DENY),
        }
        if self.action.cost() > 0
            && !free(
                w,
                p,
                Slot {
                    start: t,
                    minutes: self.action.cost(),
                },
                None,
            )
        {
            return Err(BUSY);
        }
        Ok(())
    }
}

impl Meeting {
    fn respond(&mut self, paths: &mut Paths, p: Person, id: Id, answer: Answer) {
        self.replies.insert(p, answer);
        if answer == Answer::Yes {
            hold(paths, p, id, self.slot)
        } else {
            release(paths, p, id)
        }
    }
    fn revoke(&mut self, paths: &mut Paths, p: Person, id: Id) {
        if self.closed.is_none() {
            self.invited.remove(&p);
            self.replies.remove(&p);
            release(paths, p, id)
        }
    }
    fn close(&mut self, paths: &mut Paths, id: Id, result: Outcome) {
        for &p in &self.invited {
            if matches!(&result,Outcome::Started(_,here) if here.contains(&p)) {
                spend(paths, p, id, self.slot, true)
            } else {
                release(paths, p, id)
            }
        }
        self.closed = Some(result)
    }
}

impl Club {
    fn demote(&mut self, p: Person) {
        self.moderators.remove(&p);
        self.invited.retain(|_, sender| *sender != p);
        self.drafts
            .retain(|_, d| d.writer != p || d.published.is_some());
    }
    fn eject(&mut self, paths: &mut Paths, p: Person, voice_only: bool) {
        if !voice_only {
            self.demote(p);
            self.members.remove(&p);
            self.invited.remove(&p);
        }
        self.voice.remove(&p);
        for (&id, m) in &mut self.meetings {
            if !voice_only || m.voice {
                m.revoke(paths, p, id);
            }
        }
    }
}

fn set(s: &mut Set<Person>, p: Person, on: bool) {
    if on {
        s.insert(p);
    } else {
        s.remove(&p);
    }
}

impl State {
    pub(crate) fn deadlines(&self) -> impl Iterator<Item = (Id, Time)> + '_ {
        self.due.iter().map(|(id, (t, ..))| (*id, *t))
    }
    fn execute(
        &mut self,
        paths: &mut Paths,
        residents: &Map<Person, crate::world::Resident>,
        seq: Id,
        r: &Request,
    ) {
        use Command::*;
        let p = r.actor;
        let t = r.now_minute;
        self.done.insert(r.request_id.clone(), seq);
        let id = r.target.unwrap_or(seq);
        let c = self.clubs.entry(id).or_default();
        if r.action.cost() > 0 {
            spend(
                paths,
                p,
                seq,
                Slot {
                    start: t,
                    minutes: r.action.cost(),
                },
                false,
            );
        }
        match &r.action {
            Found { channel, local } => {
                c.owner = p;
                c.name = channel.clone();
                c.city = local.then(|| residents[&p].city.clone());
                c.members.insert(p);
                c.voice.insert(p);
            }
            Subscribe { on } => set(&mut c.subscribers, p, *on),
            Invite { person } => {
                c.invited.insert(*person, p);
            }
            Join { accept } => {
                c.invited.remove(&p);
                set(&mut c.members, p, *accept);
            }
            Moderator { person, on } => {
                if *on {
                    c.moderators.insert(*person);
                } else {
                    c.demote(*person);
                }
            }
            Voice { person, on } => {
                if *on {
                    c.voice.insert(*person);
                } else {
                    c.eject(paths, *person, true);
                }
            }
            Remove { person } => c.eject(paths, *person, false),
            Transfer { person } => {
                // No inherited editorial approval. An old owner's queued
                // decision must not fire for the new management.
                c.demote(p);
                c.owner = *person;
                c.voice.insert(*person);
                c.moderators.remove(person);
                for d in c.drafts.values_mut() {
                    d.release = None;
                }
                self.due
                    .retain(|_, (_, target, j)| *target != id || !matches!(j, Job::Release(_)));
            }
            Draft { text } => {
                c.drafts.insert(seq, DraftRecord::new(p, text.clone()));
            }
            Queue { draft, release } => {
                c.drafts.get_mut(draft).unwrap().release = Some(*release);
                self.due.insert(seq, (*release, id, Job::Release(*draft)));
            }
            Withdraw { draft } => {
                c.drafts.remove(draft);
            }
            Comment { post, text } => {
                c.comments.insert(seq, (*post, p, text.clone()));
            }
            Hide { comment } => {
                c.comments.remove(comment);
            }
            Schedule {
                title,
                start,
                minutes,
                voice,
            } => {
                c.meetings.insert(
                    seq,
                    Meeting {
                        title: title.clone(),
                        voice: *voice,
                        slot: Slot {
                            start: *start,
                            minutes: *minutes,
                        },
                        invited: Set::new(),
                        replies: Map::new(),
                        closed: None,
                    },
                );
                self.due.insert(seq, (*start, id, Job::Start(seq)));
            }
            Ask { meeting, person } => {
                let m = c.meetings.get_mut(meeting).unwrap();
                m.invited.insert(*person);
                let delay = ((m.slot.start.0 - t.0) / 2).min(60);
                self.due.insert(
                    seq,
                    (t.plus_minutes(delay), id, Job::Decide(*meeting, *person)),
                );
            }
            Respond { meeting, answer } => c
                .meetings
                .get_mut(meeting)
                .unwrap()
                .respond(paths, p, *meeting, *answer),
            Cancel { meeting } => {
                c.meetings
                    .get_mut(meeting)
                    .unwrap()
                    .close(paths, *meeting, Outcome::Cancelled(seq))
            }
        }
        // Discard obsolete jobs; in particular a revoked and re-issued invite
        // must never inherit the reply time of an earlier grant.
        self.due.retain(|_, (_, club, job)| {
            *club != id
                || match job {
                    Job::Release(post) => c.drafts.get(post).is_some_and(|d| d.release.is_some()),
                    Job::Decide(meeting, who) => c.meetings.get(meeting).is_some_and(|m| {
                        m.closed.is_none()
                            && m.invited.contains(who)
                            && !m.replies.contains_key(who)
                    }),
                    Job::Start(meeting) => {
                        c.meetings.get(meeting).is_some_and(|m| m.closed.is_none())
                    }
                }
        });
    }
}
type DraftRecord = Draft;
impl Draft {
    fn new(writer: Person, text: String) -> Self {
        Self {
            writer,
            text,
            release: None,
            published: None,
        }
    }
}
