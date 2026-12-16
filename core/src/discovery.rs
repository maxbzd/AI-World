//! Independent, event-sourced review of published research. Only Action is resident input.
//! The judge resolves uncertainty once; the log (not the view) includes latent validity.
use crate::{
    initiatives::{Stage, Track},
    life,
    model::{Delta, ResidentId, Stat},
    rng::Rng,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// Opt-in web discovery; unrelated to the research review ledger below.
pub mod web;

const MAX_SOURCES: usize = 4;
const MAX_BPS: u32 = 250;
type Result<T> = std::result::Result<T, &'static str>;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Domain {
    Transit,
    Acoustics,
    Energy,
    Education,
}

impl Domain {
    fn skill(self) -> &'static str {
        match self {
            Self::Transit => "transport",
            Self::Acoustics => "music",
            Self::Energy => "engineering",
            Self::Education => "teaching",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Method {
    Replicate,
    Critique,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Register {
        id: u32,
        domain: Domain,
        #[serde(default)]
        sources: Vec<u32>,
        opposes: Option<u32>,
    },
    Review {
        id: u32,
        method: Method,
    },
    Withdraw {
        id: u32,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Observation {
    Supports,
    Contradicts,
    Inconclusive,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Paper {
    pub id: u32,
    pub published: SimTime,
    pub owner: ResidentId,
    pub partner: Option<ResidentId>,
    pub domain: Domain,
    pub sources: Vec<u32>,
    pub opposes: Option<u32>,
    // Common provenance through a non-research initiative is not independent work.
    pub origin: Option<u32>,
    /// Contributors along non-research links. They cannot review their own
    /// underlying work, but do not gain withdrawal rights over a derivative.
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub via_authors: BTreeSet<ResidentId>,
}

impl Paper {
    fn from_world(
        w: &World,
        at: SimTime,
        who: ResidentId,
        id: u32,
        domain: Domain,
        sources: &[u32],
        opposes: Option<u32>,
    ) -> Result<Self> {
        if sources.len() > MAX_SOURCES {
            return Err("Слишком много источников");
        }
        let card = |key| {
            w.initiatives
                .items
                .get(&key)
                .map(|i| &i.card)
                .filter(|c| {
                    c.id == key
                        && c.stage == Stage::Published
                        && c.created <= c.updated
                        && c.updated <= at
                })
                .ok_or("Нет доступной опубликованной работы")
        };
        let c = card(id)?;
        if c.track != Track::Research || who != c.owner {
            return Err("Нужна собственная публикация research");
        }
        let mut paper = Paper {
            id,
            owner: who,
            partner: c.partner,
            published: c.updated,
            domain,
            sources: sources.to_vec(),
            opposes,
            origin: None,
            via_authors: BTreeSet::new(),
        };
        // The caller cannot erase a parent by leaving 'sources' empty. Follow
        // intermediate works of other tracks to the nearest research ancestor.
        let mut seen = BTreeSet::from([id]);
        let mut child = c;
        while let Some(parent) = child.parent {
            if !seen.insert(parent) {
                return Err("Цикл в истории работ");
            }
            let src = card(parent)?;
            if src.updated > child.created {
                return Err("Источник появился после замысла");
            }
            if src.track == Track::Research {
                if !paper.sources.contains(&parent) {
                    paper.sources.push(parent);
                }
                break;
            }
            paper.via_authors.insert(src.owner);
            paper.via_authors.extend(src.partner);
            if src.parent.is_none() {
                paper.origin = Some(parent);
            }
            child = src;
        }
        paper.sources.sort_unstable();
        Ok(paper)
    }

    fn team(&self) -> impl Iterator<Item = ResidentId> {
        std::iter::once(self.owner).chain(self.partner)
    }

    fn primary(&self) -> bool {
        self.sources.is_empty() && self.origin.is_none() && self.opposes.is_none()
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
enum Change {
    Registered {
        paper: Paper,
        sound: bool,
    },
    Reviewed {
        id: u32,
        method: Method,
        result: Observation,
    },
    Withdrawn {
        id: u32,
    },
}

/// Trusted output of the judge. Persist with the world debits in one transaction.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Event {
    at: SimTime,
    who: ResidentId,
    change: Change,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Cost {
    pub minutes: i64,
    pub minor: i64,
    pub energy: u8,
}

impl Event {
    pub fn cost(&self) -> Cost {
        let (minutes, minor) = match self.change {
            Change::Registered { .. } => (30, 2_000),
            Change::Reviewed {
                method: Method::Replicate,
                ..
            } => (120, 12_000),
            Change::Reviewed {
                method: Method::Critique,
                ..
            } => (60, 4_000),
            Change::Withdrawn { .. } => (10, 0),
        };
        Cost {
            minutes,
            minor,
            energy: (minutes / 10) as u8,
        }
    }

    pub fn debits(&self) -> Vec<(ResidentId, Delta)> {
        let cost = self.cost();
        let mut deltas = vec![(
            self.who,
            Delta::Stat {
                stat: Stat::Energy,
                d: -f32::from(cost.energy),
            },
        )];
        if cost.minor > 0 {
            deltas.push((
                self.who,
                Delta::Cash {
                    amount: -cost.minor,
                },
            ));
        }
        deltas
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Unverified,
    Confirmed,
    Disputed,
    Refuted,
    NeedsReview,
    Withdrawn,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Finding {
    pub paper: Paper,
    pub registered: SimTime,
    pub withdrawn: Option<SimTime>,
    pub supporting: u32,
    pub contrary: u32,
    pub inconclusive: u32,
    pub my_review: Option<(SimTime, Method, Observation)>,
    pub status: Status,
    pub bonus_bps: u32,
}

impl Finding {
    fn direct_status(&self) -> Status {
        let margin = i64::from(self.supporting) - i64::from(self.contrary);
        if self.withdrawn.is_some() {
            Status::Withdrawn
        } else if margin >= 2 {
            Status::Confirmed
        } else if margin <= -2 {
            Status::Refuted
        } else if self.contrary > 0 {
            Status::Disputed
        } else {
            Status::Unverified
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
pub struct View {
    pub findings: BTreeMap<u32, Finding>,
}

impl View {
    /// Use only the strongest active technique per domain. Never sum findings.
    pub fn bonus_bps(&self, domain: Domain) -> u32 {
        self.findings
            .values()
            .filter(|f| f.paper.domain == domain)
            .map(|f| f.bonus_bps)
            .max()
            .unwrap_or_default()
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Node {
    paper: Paper,
    sound: bool,
    withdrawn: bool,
    roots: BTreeSet<u32>,
    authors: BTreeSet<ResidentId>,
    synthesis: bool,
}

/// Research-only alternatives for the offline selector. They cannot set the
/// verdict or bypass validation. A trial is scoped to a single simulation run;
/// neither the save file nor other simulations inherit its policy.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub enum ReviewPolicy {
    #[default]
    Stock,
    Balanced,
    Count,
    Marginal,
}

impl ReviewPolicy {
    /// Run the normal scheduler and judge with this selection policy. Keep
    /// experimental settings outside the trusted log, even on error or unwind.
    pub fn simulate(
        self,
        sim: &mut crate::sim::Sim,
        until: SimTime,
    ) -> anyhow::Result<crate::sim::RunStats> {
        struct Restore<'a>(&'a mut crate::sim::Sim, ReviewPolicy);
        impl Drop for Restore<'_> {
            fn drop(&mut self) {
                self.0.world.discovery.review_policy = self.1;
            }
        }
        let old = std::mem::replace(&mut sim.world.discovery.review_policy, self);
        let run = Restore(sim, old);
        run.0.run_until(until)
    }
}

// Persist only events. Never trust a serialized graph, a cached vote count or a bonus.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
#[serde(transparent)]
pub struct Discovery {
    events: Vec<Event>,
    #[serde(skip)]
    pub(crate) review_policy: ReviewPolicy,
    #[serde(skip)]
    nodes: BTreeMap<u32, Node>,
    // An origin outside research must never become a second, unlinked research node.
    #[serde(skip)]
    external_origins: BTreeSet<u32>,
    // Authorship or one check excludes the resident from checking the same roots.
    #[serde(skip)]
    involved: BTreeMap<ResidentId, BTreeSet<u32>>,
    #[serde(skip)]
    last: BTreeMap<ResidentId, SimTime>,
}

impl<'de> Deserialize<'de> for Discovery {
    fn deserialize<D: serde::Deserializer<'de>>(
        deserializer: D,
    ) -> std::result::Result<Self, D::Error> {
        Self::replay(Vec::<Event>::deserialize(deserializer)?).map_err(serde::de::Error::custom)
    }
}

impl Discovery {
    pub fn events(&self) -> &[Event] {
        &self.events
    }

    pub fn replay(events: impl IntoIterator<Item = Event>) -> Result<Self> {
        let mut book = Self::default();
        for event in events {
            book.record(event)?;
        }
        Ok(book)
    }

    fn get(&self, id: u32) -> Result<&Node> {
        self.nodes
            .get(&id)
            .filter(|n| !n.withdrawn)
            .ok_or("Нет действующей публикации")
    }

    /// Resolve against the current world, including the judge's remaining time budget.
    /// This is a pure operation. Only the judge sees the proposed event.
    pub fn validate(
        &self,
        w: &World,
        who: ResidentId,
        minutes_left: i64,
        action: &Action,
    ) -> Result<Event> {
        self.validate_at(w, w.now, who, minutes_left, action)
    }

    pub(crate) fn validate_at(&self, w: &World, at: SimTime, who: ResidentId,
        minutes_left: i64, action: &Action) -> Result<Event> {
        if at < w.start {
            return Err("Дата раньше начала мира");
        }
        let r = w
            .residents
            .get(&who)
            .filter(|r| {
                r.id == who
                    && at.0.checked_sub(r.born.0).is_some()
                    && life::available(r, at)
                    && r.age(at) >= 18
            })
            .ok_or("Нужен доступный взрослый участник")?;
        let skill = |key| {
            // Skill::current decays previous experience, but cannot reconstruct
            // a snapshot from before the most recent training session.
            if w.paths
                .get(&who)
                .and_then(|p| p.skills.get(key))
                .is_some_and(|s| s.at > at || at.0.checked_sub(s.at.0).is_none())
            {
                return Err("Навык недоступен на эту дату");
            }
            let level = life::effective(w, r, key, at);
            if level >= 25. {
                Ok(level as u32)
            } else {
                Err("Недостаточно опыта")
            }
        };
        let change = match *action {
            Action::Register {
                id,
                domain,
                ref sources,
                opposes,
            } => {
                skill(domain.skill())?;
                let paper = Paper::from_world(w, at, who, id, domain, sources, opposes)?;
                let sound = match opposes {
                    Some(other) => !self.get(other)?.sound,
                    None => Rng::keyed(w.seed, &[0x51c1, id.into()]).range(0, 100) < 65,
                };
                Change::Registered { paper, sound }
            }
            Action::Review { id, method } => {
                let node = self.get(id)?;
                let (task, inconclusive) = match method {
                    Method::Replicate => ("testing", 10),
                    Method::Critique => ("evidence", 20),
                };
                let level = skill(task)?.min(skill(node.paper.domain.skill())?);
                // Same draw across retries, dates and methods. No second chance by
                // rewording an attempt. Even an expert can be wrong.
                let roll = Rng::keyed(w.seed, &[0x51c2, id.into(), who.into()]).range(0, 100);
                let result = if roll < inconclusive {
                    Observation::Inconclusive
                } else if (roll < 65 + i64::from(level / 4)) == node.sound {
                    Observation::Supports
                } else {
                    Observation::Contradicts
                };
                Change::Reviewed { id, method, result }
            }
            Action::Withdraw { id } => Change::Withdrawn { id },
        };
        let event = Event { at, who, change };
        self.check(&event)?;
        let cost = event.cost();
        if cost.minutes > minutes_left
            || cost.minor > r.cash_minor.max(0)
            || !r.body.energy.is_finite()
            || r.body.energy < 10. + f32::from(cost.energy)
        {
            return Err("Недостаточно времени, денег или сил");
        }
        Ok(event)
    }

    // Rechecked on replay and on commit: no future references, duplicate events,
    // self-confirmation, or ancestry changes between validation and recording.
    fn check(&self, e: &Event) -> Result<()> {
        if self.events.last().is_some_and(|last| last.at > e.at) {
            return Err("Нарушен порядок событий");
        }
        if self
            .last
            .get(&e.who)
            .is_some_and(|t| e.at.0.saturating_sub(t.0) < MIN_PER_DAY)
        {
            return Err("Не чаще одного действия в сутки");
        }
        let independent = |who, n: &Node| {
            !n.authors.contains(&who)
                && self
                    .involved
                    .get(&who)
                    .is_none_or(|roots| n.roots.is_disjoint(roots))
        };
        match &e.change {
            Change::Registered { paper: p, sound } => {
                if p.owner != e.who
                    || p.partner == Some(e.who)
                    || p.published > e.at
                    || self.nodes.contains_key(&p.id)
                    || self.external_origins.contains(&p.id)
                    || p.origin
                        .is_some_and(|id| id == p.id || self.nodes.contains_key(&id))
                    || (!p.via_authors.is_empty() && p.origin.is_none() && p.sources.is_empty())
                {
                    return Err("Некорректная или повторная публикация");
                }
                // Edges only to existing immutable nodes make insertion order topological.
                if p.sources.len() > MAX_SOURCES || p.sources.windows(2).any(|s| s[0] >= s[1]) {
                    return Err("Нужны разные упорядоченные источники");
                }
                for &source in &p.sources {
                    if source == p.id || self.get(source)?.paper.published > p.published {
                        return Err("Цикл или источник из будущего");
                    }
                }
                if let Some(other) = p.opposes {
                    let n = self.get(other)?;
                    if !n.paper.primary()
                        || *sound == n.sound
                        || !p.sources.is_empty()
                        || p.origin.is_some()
                        || p.domain != n.paper.domain
                        || n.paper.published > p.published
                        || !p.team().all(|author| independent(author, n))
                    {
                        return Err("Нужна независимая альтернатива в той же области");
                    }
                }
            }
            Change::Reviewed { id, .. } => {
                if !independent(e.who, self.get(*id)?) {
                    return Err("Нужен новый независимый проверяющий");
                }
            }
            Change::Withdrawn { id } => {
                if !self.get(*id)?.paper.team().any(|a| a == e.who) {
                    return Err("Отзыв доступен только авторам");
                }
            }
        }
        Ok(())
    }

    /// Fold one trusted event without consulting the current world, models or RNG.
    pub fn record(&mut self, event: Event) -> Result<()> {
        self.check(&event)?;
        match &event.change {
            Change::Registered { paper: p, sound } => {
                let mut roots = BTreeSet::new();
                let mut authors = BTreeSet::new();
                let mut synthesis = p.sources.len() >= 2;
                for source in &p.sources {
                    let parent = &self.nodes[source];
                    synthesis &=
                        roots.is_disjoint(&parent.roots) && authors.is_disjoint(&parent.authors);
                    roots.extend(&parent.roots);
                    authors.extend(&parent.authors);
                }
                if let Some(origin) = p.origin {
                    roots.insert(origin);
                    self.external_origins.insert(origin);
                }
                if roots.is_empty() {
                    // Opposite answers to one question are not two independent inputs.
                    roots.insert(p.opposes.unwrap_or(p.id));
                }
                authors.extend(&p.via_authors);
                for author in p.team() {
                    authors.insert(author);
                    self.involved.entry(author).or_default().extend(&roots);
                }
                self.nodes.insert(
                    p.id,
                    Node {
                        paper: p.clone(),
                        sound: *sound,
                        withdrawn: false,
                        roots,
                        authors,
                        synthesis,
                    },
                );
            }
            Change::Reviewed { id, .. } => {
                self.involved
                    .entry(event.who)
                    .or_default()
                    .extend(&self.nodes[id].roots);
            }
            Change::Withdrawn { id } => self.nodes.get_mut(id).unwrap().withdrawn = true,
        }
        self.last.insert(event.who, event.at);
        self.events.push(event);
        Ok(())
    }

    /// Public state as it was at 'at', plus only this resident's private review.
    pub fn view(&self, who: ResidentId, at: SimTime) -> View {
        let mut view = View::default();
        let findings = &mut view.findings;
        let mut order = Vec::new();
        for e in self.events.iter().take_while(|e| e.at <= at) {
            match &e.change {
                Change::Registered { paper, .. } => {
                    order.push(paper.id);
                    findings.insert(
                        paper.id,
                        Finding {
                            paper: paper.clone(),
                            registered: e.at,
                            withdrawn: None,
                            supporting: 0,
                            contrary: 0,
                            inconclusive: 0,
                            my_review: None,
                            status: Status::Unverified,
                            bonus_bps: 0,
                        },
                    );
                }
                Change::Reviewed { id, method, result } => {
                    let f = findings.get_mut(id).unwrap();
                    match result {
                        Observation::Supports => f.supporting += 1,
                        Observation::Contradicts => f.contrary += 1,
                        Observation::Inconclusive => f.inconclusive += 1,
                    }
                    if e.who == who {
                        f.my_review = Some((e.at, *method, *result));
                    }
                }
                Change::Withdrawn { id } => findings.get_mut(id).unwrap().withdrawn = Some(e.at),
            }
        }
        for f in findings.values_mut() {
            f.status = f.direct_status();
        }
        // Competition is evaluated simultaneously, before the dependency cascade.
        let mut disputed = BTreeSet::new();
        for (&id, f) in findings.iter() {
            if let Some(other) = f.paper.opposes {
                if f.status == Status::Confirmed {
                    disputed.insert(other);
                }
                if findings[&other].status == Status::Confirmed {
                    disputed.insert(id);
                }
            }
        }
        for id in order {
            let needs_review = findings[&id]
                .paper
                .sources
                .iter()
                .any(|s| findings[s].status != Status::Confirmed);
            let f = findings.get_mut(&id).unwrap();
            if matches!(f.status, Status::Withdrawn | Status::Refuted) {
                continue;
            }
            if needs_review {
                f.status = Status::NeedsReview;
            } else if disputed.contains(&id) {
                f.status = Status::Disputed;
            } else if f.status == Status::Confirmed && self.nodes[&id].synthesis {
                f.bonus_bps = (f.supporting - f.contrary).saturating_mul(50).min(MAX_BPS);
            }
        }
        view
    }
}
