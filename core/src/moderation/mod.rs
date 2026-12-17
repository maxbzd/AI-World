//! Local interventions on the existing R6 club roster. A quote is a pointer,
//! never a new grant to read another club. No automatic punishment or payments.
use crate::{
    life,
    model::ResidentId as Member,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

mod read;
mod session;
pub use read::View;
pub use session::{Host, Receipt};

type Seq = i64;
type Club = u32;
type Check<T> = Result<T, &'static str>;
const DENY: &str = "unavailable";
const MAX: Seq = (1 << 53) - 1;

#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Policy {
    OriginalOnly,
    CitedWelcome,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Complaint {
    Repost,
    OffTopic,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Finding {
    Original,
    NoReposts,
    Cited,
    OnTopic,
    OutsideTopic,
}
impl Finding {
    fn removes(self) -> bool {
        matches!(self, Self::NoReposts | Self::OutsideTopic)
    }
    fn explanation(self) -> &'static str {
        match self {
            Self::Original => "Это исходная запись, а не цитата.",
            Self::NoReposts => "В этой версии правил разрешены только оригиналы.",
            Self::Cited => "Ссылка на оригинал сохранена, эта версия правил допускает цитаты.",
            Self::OnTopic => "По оценке модератора материал относится к теме клуба.",
            Self::OutsideTopic => "По оценке модератора материал не относится к теме клуба.",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Nominate {
        policy: Policy,
        moderators: Vec<Member>,
    },
    Ballot {
        proposal: Seq,
        approve: bool,
    },
    Note {
        text: String,
    },
    Quote {
        source: Seq,
    },
    Withdraw {
        item: Seq,
    },
    Personal {
        item: Seq,
        hidden: bool,
    },
    Report {
        item: Seq,
        complaint: Complaint,
    },
    Cancel {
        case: Seq,
    },
    Decide {
        case: Seq,
        finding: Finding,
    },
    Appeal {
        case: Seq,
    },
    Review {
        case: Seq,
        finding: Finding,
    },
}

impl Action {
    fn cost(&self) -> i64 {
        match self {
            Self::Ballot { .. }
            | Self::Personal { .. }
            | Self::Withdraw { .. }
            | Self::Cancel { .. } => 1,
            Self::Note { .. } | Self::Nominate { .. } => 5,
            Self::Quote { .. } | Self::Report { .. } | Self::Appeal { .. } => 3,
            Self::Decide { .. } | Self::Review { .. } => 10,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: Seq,
    pub expected_minute: i64,
    pub actor: Member,
    pub group: Club,
    pub action: Action,
}

/// Private journal payload. Never expose the journal entry as a read model.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    version: u8,
    request: Request,
    cost_minutes: i64,
    check: String,
}

#[derive(Clone, Debug)]
struct Charter {
    version: Seq,
    policy: Policy,
    moderators: Set<Member>,
}
#[derive(Clone, Debug)]
struct Proposal {
    charter: Charter,
    electors: Set<Member>,
    votes: Map<Member, bool>,
}
#[derive(Clone, Debug)]
enum Body {
    Note(String),
    Quote(Seq),
}
#[derive(Clone, Debug)]
struct Item {
    group: Club,
    at: SimTime,
    author: Member,
    body: Body,
    version: Seq,
    policy: Policy,
    audience: Set<Member>,
    withdrawn: bool,
    cases: Map<Complaint, Seq>,
}
#[derive(Clone, Copy, Debug)]
struct Ruling {
    by: Member,
    seq: Seq,
    finding: Finding,
    team: Seq,
}
#[derive(Clone, Debug)]
struct Case {
    item: Seq,
    reporter: Member,
    complaint: Complaint,
    first: Option<Ruling>,
    appeal: Option<Seq>,
    review: Option<Ruling>,
}
impl Case {
    fn removed(&self) -> bool {
        self.review
            .or(self.first)
            .is_some_and(|x| x.finding.removes())
    }
}
#[derive(Clone, Copy, Debug)]
struct Slot {
    at: SimTime,
    cost: i64,
    used: i64,
}

#[derive(Clone, Default, Debug)]
pub struct Board {
    joined_at: Map<(Club, Member), SimTime>,
    current: Map<Club, Charter>,
    proposals: Map<Club, Proposal>,
    items: Map<Seq, Item>,
    cases: Map<Seq, Case>,
    hidden: Set<(Member, Seq)>,
    receipts: Map<(String, String), (Seq, Request)>,
    slots: Map<Member, Slot>,
}

fn require(ok: bool, why: &'static str) -> Check<()> {
    if ok { Ok(()) } else { Err(why) }
}
fn token(x: &str) -> bool {
    (1..=96).contains(&x.len())
        && x.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_.:".contains(&b))
}
fn adult(w: &World, id: Member, t: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| !r.real && r.age(t) >= 18 && life::available(r, t))
}
fn member(w: &World, group: Club, id: Member, t: SimTime) -> bool {
    adult(w, id, t)
        && w.groups.get(&group).is_some_and(|g| {
            g.founded <= t
                && g.members.contains(&id)
                && w.moderation
                    .joined_at
                    .get(&(group, id))
                    .is_none_or(|at| *at <= t)
        })
}
fn electorate(w: &World, group: Club, t: SimTime) -> Set<Member> {
    w.groups[&group]
        .members
        .iter()
        .copied()
        .filter(|&x| member(w, group, x, t))
        .collect()
}

impl Board {
    /// R6 may have *recorded* an action whose scheduled time is still
    /// ahead of the saved clock. Do not grant access at journal insertion.
    pub(crate) fn joined(&mut self, group: Club, id: Member, at: SimTime) {
        self.joined_at.insert((group, id), at);
    }
    /// Rejoining is not a revival of old roles, grants or ballots.
    pub(crate) fn left(&mut self, group: Club, id: Member) {
        self.joined_at.remove(&(group, id));
        self.proposals.remove(&group);
        if let Some(c) = self.current.get_mut(&group) {
            c.moderators.remove(&id);
        }
        for (&seq, item) in &mut self.items {
            if item.group == group {
                item.audience.remove(&id);
                self.hidden.remove(&(id, seq));
                if item.author == id {
                    item.withdrawn = true;
                }
            }
        }
    }
    fn moderator(&self, group: Club, id: Member) -> bool {
        self.current
            .get(&group)
            .is_some_and(|s| s.moderators.contains(&id))
    }
    // Reviewers and participants can read a contested placement even if
    // taken down, but never override the original's access or their own mute.
    fn accessible<'a>(
        &'a self,
        w: &World,
        id: Member,
        seq: Seq,
        t: SimTime,
        reviewing: Option<Seq>,
    ) -> Option<&'a Item> {
        let item = self.items.get(&seq)?;
        if item.withdrawn
            || !member(w, item.group, id, t)
            || !item.audience.contains(&id)
            || self.hidden.contains(&(id, seq))
            || item.at > t
            // Only this case can bypass its own removal, never a
            // different case, including a dismissed earlier complaint.
            || item.cases.values().any(|&seq| Some(seq)!=reviewing && self.cases[&seq].removed())
        {
            return None;
        }
        if let Body::Quote(source) = item.body {
            // Only one hop is allowed. Never follow another quotation.
            let origin = self.items.get(&source)?;
            if !matches!(origin.body, Body::Note(_))
                || !origin.audience.contains(&item.author)
                || !member(w, origin.group, item.author, t)
                || self.accessible(w, id, source, t, None).is_none()
            {
                return None;
            }
        }
        Some(item)
    }
    fn case_for<'a>(
        &'a self,
        w: &World,
        id: Member,
        group: Club,
        case: Seq,
        t: SimTime,
    ) -> Check<(&'a Case, &'a Item)> {
        let c = self.cases.get(&case).ok_or(DENY)?;
        let item = self.accessible(w, id, c.item, t, Some(case)).ok_or(DENY)?;
        require(
            item.group == group
                && (c.reporter == id || item.author == id || self.moderator(group, id)),
            DENY,
        )?;
        Ok((c, item))
    }
    fn check_action(&self, w: &World, r: &Request, t: SimTime) -> Check<()> {
        use Action::*;
        let a = r.actor;
        let g = r.group;
        require(member(w, g, a, t), DENY)?;
        let visible = |seq| {
            self.accessible(w, a, seq, t, None)
                .filter(|x| x.group == g)
                .ok_or(DENY)
        };
        let case_for = |case| self.case_for(w, a, g, case, t);
        match &r.action {
            Nominate { moderators, .. } => {
                require(w.groups[&g].chair() == Some(a), DENY)?;
                require(
                    (2..=8).contains(&moderators.len())
                        && moderators.iter().copied().collect::<Set<_>>().len() == moderators.len()
                        && moderators.iter().all(|&m| member(w, g, m, t)),
                    "invalid_team",
                )?;
            }
            Ballot { proposal, .. } => {
                let p = self.proposals.get(&g).ok_or(DENY)?;
                require(
                    p.charter.version == *proposal
                        && p.electors == electorate(w, g, t)
                        && p.electors.contains(&a)
                        && !p.votes.contains_key(&a),
                    "stale_ballot",
                )?;
            }
            Note { text } => {
                require(self.current.contains_key(&g), "no_charter")?;
                require(
                    !text.trim().is_empty()
                        && text.len() <= 1200
                        && !text.chars().any(char::is_control),
                    "invalid_note",
                )?;
            }
            Quote { source } => {
                require(self.current.contains_key(&g), "no_charter")?;
                let x = self.accessible(w, a, *source, t, None).ok_or(DENY)?;
                require(matches!(x.body, Body::Note(_)) && x.group != g, DENY)?;
                require(
                    !self.items.values().any(|i| {
                        i.group == g
                            && i.author == a
                            && !i.withdrawn
                            && matches!(i.body,Body::Quote(id) if id==*source)
                    }),
                    "already_shared",
                )?;
            }
            Withdraw { item } => {
                let it = self.items.get(item).ok_or(DENY)?;
                require(it.group == g && it.author == a && !it.withdrawn, DENY)?;
            }
            Personal { item, hidden } => {
                if *hidden {
                    visible(*item)?;
                } else {
                    require(
                        self.hidden.contains(&(a, *item))
                            && self.items.get(item).is_some_and(|i| i.group == g),
                        DENY,
                    )?;
                }
            }
            Report { item, complaint } => {
                let x = visible(*item)?;
                require(
                    x.author != a && !x.cases.contains_key(complaint),
                    "not_reportable",
                )?;
            }
            Cancel { case } => {
                let (c, _) = case_for(*case)?;
                require(c.reporter == a && c.first.is_none(), DENY)?;
            }
            Appeal { case } => {
                let (c, item) = case_for(*case)?;
                let first = c.first.ok_or(DENY)?;
                let appellant = if first.finding.removes() {
                    item.author
                } else {
                    c.reporter
                };
                require(a == appellant && c.appeal.is_none(), DENY)?;
            }
            Decide { case, finding } | Review { case, finding } => {
                let (c, item) = case_for(*case)?;
                require(self.moderator(g, a), DENY)?;
                let source_author = match item.body {
                    Body::Note(_) => None,
                    Body::Quote(src) => Some(self.items[&src].author),
                };
                require(
                    c.reporter != a
                        && item.author != a
                        && source_author != Some(a)
                        && !c.first.is_some_and(|x| x.by == a),
                    "recuse",
                )?;
                let right_stage = match r.action {
                    Decide { .. } => c.first.is_none(),
                    _ => c.first.is_some() && c.appeal.is_some() && c.review.is_none(),
                };
                require(right_stage, "wrong_stage")?;
                let valid = match (c.complaint, &item.body, item.policy) {
                    (Complaint::OffTopic, _, _) => {
                        matches!(finding, Finding::OnTopic | Finding::OutsideTopic)
                    }
                    (Complaint::Repost, Body::Note(_), _) => *finding == Finding::Original,
                    (Complaint::Repost, Body::Quote(_), Policy::OriginalOnly) => {
                        *finding == Finding::NoReposts
                    }
                    (Complaint::Repost, Body::Quote(_), Policy::CitedWelcome) => {
                        *finding == Finding::Cited
                    }
                };
                require(valid, "explanation_mismatch")?;
            }
        }
        Ok(())
    }
    fn used(&self, a: Member, t: SimTime) -> i64 {
        self.slots
            .get(&a)
            .filter(|s| s.at.0 / MIN_PER_DAY == t.0 / MIN_PER_DAY)
            .map_or(0, |s| s.used)
    }
    fn check_budget(&self, w: &World, a: Member, t: SimTime, cost: i64) -> Check<()> {
        require(self.used(a, t) + cost <= 60, "daily_limit")?;
        require(t.minute_of_day() + cost <= MIN_PER_DAY, "day_boundary")?;
        if let Some(p) = w.paths.get(&a) {
            require(
                !p.booking
                    .as_ref()
                    .is_some_and(|b| b.when >= t && b.when < t.plus_minutes(cost)),
                "booked",
            )?;
            if let Some(last) = p.last_session.filter(|last| t.0 - last.0 < MIN_PER_DAY) {
                require(
                    self.slots
                        .get(&a)
                        .is_some_and(|s| s.at == last && t >= last.plus_minutes(s.cost)),
                    "busy",
                )?;
            }
        }
        Ok(())
    }
}

impl Record {
    fn make(w: &World, seq: Seq, t: SimTime, r: &Request) -> Check<Self> {
        require(
            (2..=MAX).contains(&seq)
                && r.expected_revision == seq - 1
                && r.expected_minute == t.0
                && t >= w.start
                && t <= SimTime::from_ymd(9999, 12, 31),
            "stale_revision",
        )?;
        require(token(&r.request_id) && token(&r.world_id), "invalid_id")?;
        let b = &w.moderation;
        require(
            !b.receipts
                .contains_key(&(r.world_id.clone(), r.request_id.clone())),
            "request_conflict",
        )?;
        b.check_action(w, r, t)?;
        let cost = r.action.cost();
        b.check_budget(w, r.actor, t, cost)?;
        // Detect damaged inputs; this is a checksum, not authentication.
        let bytes = serde_json::to_vec(&(w.seed, seq, r)).map_err(|_| "invalid_input")?;
        let check = format!("{:016x}", crate::rng::fnv1a(&bytes));
        Ok(Self {
            version: 1,
            request: r.clone(),
            cost_minutes: cost,
            check,
        })
    }
    pub(crate) fn validate(&self, w: &World, seq: Seq, t: SimTime) -> anyhow::Result<()> {
        let expected = Self::make(w, seq, t, &self.request).map_err(anyhow::Error::msg)?;
        anyhow::ensure!(*self == expected, "invalid moderation receipt #{seq}");
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, t: SimTime) {
        use Action::*;
        let r = &self.request;
        let Some(seq) = r.expected_revision.checked_add(1) else {
            return;
        };
        if self.validate(w, seq, t).is_err() {
            return;
        }
        let a = r.actor;
        let g = r.group;
        let audience = electorate(w, g, t);
        let b = &mut w.moderation;
        b.receipts
            .insert((r.world_id.clone(), r.request_id.clone()), (seq, r.clone()));
        b.slots.insert(
            a,
            Slot {
                at: t,
                cost: self.cost_minutes,
                used: b.used(a, t) + self.cost_minutes,
            },
        );
        w.paths.entry(a).or_default().apply(t, &life::Change::Busy);
        match &r.action {
            Nominate { policy, moderators } => {
                let charter = Charter {
                    version: seq,
                    policy: *policy,
                    moderators: moderators.iter().copied().collect(),
                };
                b.proposals.insert(
                    g,
                    Proposal {
                        charter,
                        electors: audience,
                        votes: Map::new(),
                    },
                );
            }
            Ballot { approve, .. } => {
                let p = b.proposals.get_mut(&g).unwrap();
                p.votes.insert(a, *approve);
                let yes = p.votes.values().filter(|&&v| v).count();
                if yes > p.electors.len() / 2 {
                    b.current.insert(g, p.charter.clone());
                    b.proposals.remove(&g);
                } else if (p.votes.len() - yes) * 2 >= p.electors.len() {
                    b.proposals.remove(&g);
                }
            }
            Note { .. } | Quote { .. } => {
                let c = &b.current[&g];
                let body = match &r.action {
                    Note { text } => Body::Note(text.clone()),
                    Quote { source } => Body::Quote(*source),
                    _ => unreachable!(),
                };
                b.items.insert(
                    seq,
                    Item {
                        group: g,
                        at: t,
                        author: a,
                        body,
                        version: c.version,
                        policy: c.policy,
                        audience,
                        withdrawn: false,
                        cases: Map::new(),
                    },
                );
            }
            Withdraw { item } => b.items.get_mut(item).unwrap().withdrawn = true,
            Personal { item, hidden } => {
                if *hidden {
                    b.hidden.insert((a, *item));
                } else {
                    b.hidden.remove(&(a, *item));
                }
            }
            Report { item, complaint } => {
                b.items.get_mut(item).unwrap().cases.insert(*complaint, seq);
                b.cases.insert(
                    seq,
                    Case {
                        item: *item,
                        reporter: a,
                        complaint: *complaint,
                        first: None,
                        appeal: None,
                        review: None,
                    },
                );
            }
            Cancel { case } => {
                let c = b.cases.remove(case).unwrap();
                b.items.get_mut(&c.item).unwrap().cases.remove(&c.complaint);
            }
            Decide { case, finding } | Review { case, finding } => {
                let ruling = Ruling {
                    by: a,
                    seq,
                    finding: *finding,
                    team: b.current[&g].version,
                };
                let c = b.cases.get_mut(case).unwrap();
                if c.first.is_some() {
                    c.review = Some(ruling);
                } else {
                    c.first = Some(ruling);
                }
            }
            Appeal { case } => b.cases.get_mut(case).unwrap().appeal = Some(seq),
        }
    }
}
