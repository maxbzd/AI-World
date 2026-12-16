//! Opt-in, fictional communities. Only a host may choose the save and resident;
//! a resident is not a social account. All mutations are single R6 events.
use crate::{
    life::{self, Change},
    model::{Delta, ResidentId},
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

mod read;
mod session;
pub use read::{Query, Sort};
pub use session::{Receipt, Session};

type Id = u64;
type Check<T> = Result<T, &'static str>;
const MAX: Id = (1 << 53) - 1;
const UNAVAILABLE: &str = "unavailable";
const PRACTICE: u32 = 30;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Reddit,
    Local,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Open,
    Archived,
    Closed,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Method {
    Line,
    Sum,
}

/// Price per unit and a single delivery charge. This is a question, not
/// an order. The first bound also caps work for the second proof method.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Batch {
    pub units: u32,
    pub unit_minor: u32,
    pub delivery_minor: u32,
}
impl Batch {
    fn valid(self) -> bool {
        (1..=1000).contains(&self.units) && self.unit_minor > 0
    }
    fn total(self, method: Method) -> Id {
        let unit = Id::from(self.unit_minor);
        let goods = match method {
            Method::Line => unit * Id::from(self.units),
            Method::Sum => (0..self.units).map(|_| unit).sum(),
        };
        goods + Id::from(self.delivery_minor)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Rules {
    pub text: String,
    pub voting: bool,
    pub members_only: bool,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Create {
        service: Service,
        title: String,
        rules: Rules,
    },
    Rules {
        section: Id,
        rules: Rules,
    },
    Moderator {
        section: Id,
        resident: ResidentId,
        grant: bool,
    },
    Invite {
        section: Id,
        resident: ResidentId,
    },
    Respond {
        section: Id,
        invitation: Id,
        accept: bool,
    },
    Revoke {
        section: Id,
        resident: ResidentId,
    },
    Ask {
        section: Id,
        text: String,
        batch: Option<Batch>,
    },
    Reply {
        parent: Id,
        text: String,
        total_minor: Option<Id>,
    },
    Vote {
        target: Id,
        value: i8,
    },
    Accept {
        thread: Id,
        reply: Option<Id>,
    },
    Moderate {
        thread: Id,
        status: Status,
    },
    Verify {
        reply: Id,
        method: Method,
    },
}
impl Action {
    fn cost(&self) -> u32 {
        match self {
            Self::Verify { .. } => PRACTICE,
            Self::Create { .. } | Self::Ask { .. } => 10,
            Self::Rules { .. } | Self::Reply { .. } => 5,
            Self::Vote { .. } => 1,
            _ => 2,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: Id,
    pub expected_minute: i64,
    pub actor: ResidentId,
    pub payload: Action,
}

/// Private to the journal. Public cards are recomputed under today's rules.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    version: u8,
    request: Request,
    at: SimTime,
    cost_minutes: u32,
    proof: Option<Proof>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Proof {
    computed_minor: Id,
    agrees: bool,
    practice: Change,
}

#[derive(Clone, Debug)]
struct Section {
    service: Service,
    title: String,
    owner: ResidentId,
    rules: Rules,
    revision: Id,
    moderators: BTreeSet<ResidentId>,
    members: BTreeSet<ResidentId>,
    invitations: BTreeMap<ResidentId, Id>,
    removed: BTreeSet<ResidentId>,
}
impl Section {
    fn moderates(&self, actor: ResidentId) -> bool {
        actor == self.owner || self.moderators.contains(&actor)
    }
    fn reads(&self, actor: Option<ResidentId>) -> bool {
        if actor.is_some_and(|id| self.removed.contains(&id)) {
            return false;
        }
        !self.rules.members_only || actor.is_some_and(|id| self.members.contains(&id))
    }
}

#[derive(Clone, Debug)]
struct Post {
    section: Id,
    author: ResidentId,
    text: String,
    thread: Id,
    at: SimTime,
    parent: Option<Id>,
    depth: u8,
    total_minor: Option<Id>,
    votes: BTreeMap<ResidentId, i8>,
    score: i64,
}
#[derive(Clone, Debug)]
struct Thread {
    batch: Option<Batch>,
    accepted: Option<Id>,
    status: Status,
    replies: BTreeSet<Id>,
}
#[derive(Clone, Copy, Debug)]
struct Slot {
    at: SimTime,
    cost: u32,
    used: u32,
    practice: bool,
}

/// Rebuilt by folding the single world journal; no second event store.
#[derive(Clone, Debug, Default)]
pub struct Forums {
    sections: BTreeMap<Id, Section>,
    posts: BTreeMap<Id, Post>,
    threads: BTreeMap<Id, Thread>,
    checked: BTreeMap<(ResidentId, Id), Id>,
    receipts: BTreeMap<(String, String), Id>,
    latest: BTreeMap<ResidentId, Slot>,
}

fn require(ok: bool, why: &'static str) -> Check<()> {
    if ok { Ok(()) } else { Err(why) }
}
fn text_valid(text: &str, max: usize) -> bool {
    !text.trim().is_empty() && text.len() <= max && !text.chars().any(char::is_control)
}
fn token(text: &str) -> bool {
    (1..=128).contains(&text.len())
        && text
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-:".contains(&b))
}
fn available(w: &World, id: ResidentId, at: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(at) >= 18 && life::available(r, at))
}

impl Forums {
    fn today(&self, actor: ResidentId, at: SimTime) -> u32 {
        self.latest
            .get(&actor)
            .filter(|s| s.at.0 / MIN_PER_DAY == at.0 / MIN_PER_DAY)
            .map_or(0, |s| s.used)
    }
    fn section(&self, id: Id, actor: Option<ResidentId>) -> Check<&Section> {
        self.sections
            .get(&id)
            .filter(|s| s.reads(actor))
            .ok_or(UNAVAILABLE)
    }
    fn post(&self, id: Id, actor: Option<ResidentId>, mode: Status) -> Check<&Post> {
        let p = self.posts.get(&id).ok_or(UNAVAILABLE)?;
        self.section(p.section, actor)?;
        require(
            mode != Status::Closed && self.threads[&p.thread].status == mode,
            UNAVAILABLE,
        )?;
        Ok(p)
    }
    fn check(&self, w: &World, r: &Request, at: SimTime) -> Check<Option<Proof>> {
        use Action::*;
        let id = r.actor;
        let viewer = Some(id);
        let member = |s| self.section(s, viewer);
        let post = |p| self.post(p, viewer, Status::Open);
        let root = |p| {
            post(p).and_then(|x| {
                if x.parent.is_none() {
                    Ok(x)
                } else {
                    Err(UNAVAILABLE)
                }
            })
        };
        let can_invite = |s: &Section, who| {
            s.moderates(id) && who != s.owner && who != id && (id == s.owner || !s.moderates(who))
        };
        match &r.payload {
            Create {
                rules,
                title,
                service,
            } => {
                require(
                    text_valid(title, 160)
                        && text_valid(&rules.text, 1000)
                        && (!rules.voting || *service == Service::Reddit),
                    "invalid_section",
                )?;
            }
            Rules { section, rules } => {
                let s = member(*section)?;
                require(s.owner == id, UNAVAILABLE)?;
                require(
                    text_valid(&rules.text, 1000) && *rules != s.rules
                    && (!rules.voting || s.service == Service::Reddit)
                    // A new rule cannot publish old private discussions.
                    && (!s.rules.members_only || rules.members_only),
                    "invalid_rules",
                )?;
            }
            Moderator {
                section,
                resident,
                grant,
            } => {
                let s = member(*section)?;
                require(
                    s.owner == id && *resident != id && s.members.contains(resident),
                    UNAVAILABLE,
                )?;
                require(s.moderators.contains(resident) != *grant, "role_unchanged")?;
            }
            Invite { section, resident } => {
                let s = member(*section)?;
                require(
                    can_invite(s, *resident) && available(w, *resident, at),
                    UNAVAILABLE,
                )?;
                require(
                    !s.members.contains(resident) && !s.invitations.contains_key(resident),
                    "already_invited",
                )?;
            }
            Respond {
                section,
                invitation,
                ..
            } => {
                require(
                    self.sections
                        .get(section)
                        .is_some_and(|s| s.invitations.get(&id) == Some(invitation)),
                    UNAVAILABLE,
                )?;
            }
            Revoke { section, resident } => {
                let s = member(*section)?;
                require(
                    can_invite(s, *resident)
                        && (s.members.contains(resident) || s.invitations.contains_key(resident)),
                    UNAVAILABLE,
                )?;
            }
            Ask {
                section,
                text,
                batch,
            } => {
                member(*section)?;
                require(
                    text_valid(text, 2400) && batch.is_none_or(Batch::valid),
                    "invalid_question",
                )?;
            }
            Reply {
                parent,
                text,
                total_minor,
            } => {
                let p = post(*parent)?;
                require(p.depth < 16, "depth_limit")?;
                require(
                    text_valid(text, 2400)
                        && total_minor
                            .is_none_or(|v| v <= MAX && self.threads[&p.thread].batch.is_some()),
                    "invalid_reply",
                )?;
            }
            Vote { target, value } => {
                let p = post(*target)?;
                let s = member(p.section)?;
                require(
                    s.service == Service::Reddit && s.rules.voting,
                    "voting_disabled",
                )?;
                require(
                    p.author != id
                        && (-1..=1).contains(value)
                        && p.votes.get(&id).copied().unwrap_or(0) != *value,
                    "invalid_vote",
                )?;
            }
            Accept { thread, reply } => {
                let p = root(*thread)?;
                require(p.author == id, UNAVAILABLE)?;
                if let Some(reply) = reply {
                    let answer = post(*reply)?;
                    require(
                        answer.thread == *thread && answer.author != id,
                        "invalid_answer",
                    )?;
                }
                require(
                    self.threads[thread].accepted != *reply,
                    "acceptance_unchanged",
                )?;
            }
            Moderate { thread, status } => {
                let p = self
                    .posts
                    .get(thread)
                    .filter(|p| p.parent.is_none())
                    .ok_or(UNAVAILABLE)?;
                require(member(p.section)?.moderates(id), UNAVAILABLE)?;
                let old = self.threads[thread].status;
                require(old != Status::Closed && old != *status, UNAVAILABLE)?;
            }
            Verify { reply, method } => {
                let p = post(*reply)?;
                require(p.author != id && p.parent.is_some(), UNAVAILABLE)?;
                let total = p.total_minor.ok_or("no_claim")?;
                let batch = self.threads[&p.thread].batch.ok_or("no_exercise")?;
                require(!self.checked.contains_key(&(id, *reply)), "already_checked")?;
                let computed_minor = batch.total(*method);
                let agrees = total == computed_minor;
                let skill = if agrees { "pricing" } else { "evidence" };
                let Delta::Life { record } =
                    life::experience(w, &w.residents[&id], at, skill, "practice", PRACTICE.into())
                else {
                    return Err("practice_unavailable");
                };
                return Ok(Some(Proof {
                    computed_minor,
                    agrees,
                    practice: *record,
                }));
            }
        }
        Ok(None)
    }
}

impl Record {
    fn seq(&self) -> Id {
        self.request.expected_revision + 1
    }
    fn make(w: &World, r: &Request, at: SimTime, seq: Id) -> Check<Self> {
        let f = &w.forums;
        require(
            at >= w.start && seq <= MAX && r.expected_revision.checked_add(1) == Some(seq),
            "stale_revision",
        )?;
        require(r.expected_minute == at.0, "stale_minute")?;
        require(token(&r.world_id) && token(&r.request_id), "invalid_scope")?;
        require(
            !f.receipts
                .contains_key(&(r.world_id.clone(), r.request_id.clone())),
            "request_conflict",
        )?;
        require(available(w, r.actor, at), UNAVAILABLE)?;
        let cost_minutes = r.payload.cost();
        let proof = f.check(w, r, at)?;
        require(f.today(r.actor, at) + cost_minutes <= 120, "daily_limit")?;
        if let Some(p) = w.paths.get(&r.actor) {
            require(
                !p.booking
                    .as_ref()
                    .is_some_and(|b| b.when >= at && b.when < at.plus_minutes(cost_minutes.into())),
                "booked",
            )?;
            if let Some(last) = p.last_session.filter(|t| at.0 - t.0 < MIN_PER_DAY) {
                // Short posts may share the resident's leisure day, not
                // overlap a meeting, another action or a practice session.
                require(
                    f.latest.get(&r.actor).is_some_and(|slot| {
                        slot.at == last
                            && !slot.practice
                            && at >= last.plus_minutes(slot.cost.into())
                    }),
                    "busy",
                )?;
            }
        }
        Ok(Self {
            version: 1,
            request: r.clone(),
            at,
            cost_minutes,
            proof,
        })
    }
    pub(crate) fn validate(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        let expected =
            Self::make(w, &self.request, at, seq.try_into()?).map_err(anyhow::Error::msg)?;
        anyhow::ensure!(self == &expected, "Неверная квитанция форума №{seq}");
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, at: SimTime) {
        use Action::*;
        let r = &self.request;
        if r.expected_revision >= MAX || self.validate(w, self.seq() as i64, at).is_err() {
            return;
        }
        let seq = self.seq();
        let id = r.actor;
        let f = &mut w.forums;
        f.receipts
            .insert((r.world_id.clone(), r.request_id.clone()), seq);
        f.latest.insert(
            id,
            Slot {
                at,
                cost: self.cost_minutes,
                used: f.today(id, at) + self.cost_minutes,
                practice: self.proof.is_some(),
            },
        );
        let path = w.paths.entry(id).or_default();
        path.apply(
            at,
            self.proof.as_ref().map_or(&Change::Busy, |p| &p.practice),
        );
        match &r.payload {
            Create {
                service,
                title,
                rules,
            } => {
                f.sections.insert(
                    seq,
                    Section {
                        service: *service,
                        title: title.clone(),
                        owner: id,
                        rules: rules.clone(),
                        revision: seq,
                        moderators: BTreeSet::new(),
                        members: BTreeSet::from([id]),
                        invitations: BTreeMap::new(),
                        removed: BTreeSet::new(),
                    },
                );
            }
            Rules { section, rules } => {
                let s = f.sections.get_mut(section).unwrap();
                s.rules = rules.clone();
                s.revision = seq;
            }
            Moderator {
                section,
                resident,
                grant,
            } => {
                let mods = &mut f.sections.get_mut(section).unwrap().moderators;
                if *grant {
                    mods.insert(*resident);
                } else {
                    mods.remove(resident);
                }
            }
            Invite { section, resident } => {
                f.sections
                    .get_mut(section)
                    .unwrap()
                    .invitations
                    .insert(*resident, seq);
            }
            Respond {
                section, accept, ..
            } => {
                let s = f.sections.get_mut(section).unwrap();
                s.invitations.remove(&id);
                if *accept {
                    s.members.insert(id);
                    s.removed.remove(&id);
                }
            }
            Revoke { section, resident } => {
                let s = f.sections.get_mut(section).unwrap();
                s.invitations.remove(resident);
                s.moderators.remove(resident);
                s.members.remove(resident);
                s.removed.insert(*resident);
            }
            Ask {
                section,
                text,
                batch,
            } => {
                f.posts.insert(
                    seq,
                    Post {
                        section: *section,
                        author: id,
                        text: text.clone(),
                        thread: seq,
                        at,
                        parent: None,
                        depth: 0,
                        total_minor: None,
                        votes: BTreeMap::new(),
                        score: 0,
                    },
                );
                f.threads.insert(
                    seq,
                    Thread {
                        batch: *batch,
                        accepted: None,
                        status: Status::Open,
                        replies: BTreeSet::new(),
                    },
                );
            }
            Reply {
                parent,
                text,
                total_minor,
            } => {
                let prev = &f.posts[parent];
                let thread = prev.thread;
                f.posts.insert(
                    seq,
                    Post {
                        section: prev.section,
                        author: id,
                        text: text.clone(),
                        thread,
                        at,
                        parent: Some(*parent),
                        depth: prev.depth + 1,
                        total_minor: *total_minor,
                        votes: BTreeMap::new(),
                        score: 0,
                    },
                );
                f.threads.get_mut(&thread).unwrap().replies.insert(seq);
            }
            Vote { target, value } => {
                let p = f.posts.get_mut(target).unwrap();
                let old = p.votes.remove(&id).unwrap_or(0);
                if *value != 0 {
                    p.votes.insert(id, *value);
                }
                p.score += i64::from(*value - old);
            }
            Accept { thread, reply } => f.threads.get_mut(thread).unwrap().accepted = *reply,
            Moderate { thread, status } => f.threads.get_mut(thread).unwrap().status = *status,
            Verify { reply, .. } => {
                f.checked.insert((id, *reply), seq);
            }
        }
    }
}
