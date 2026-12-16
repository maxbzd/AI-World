//! Opt-in claim provenance for public R6 posts. Host-classified provenance,
//! never text inference. No reader roster, private messages or text in views.
//! Every receipt belongs to one ordinary R6 event, not a second event log.
use crate::{
    events::Event,
    life,
    model::{Delta, PostId, Primitive, ResidentId},
    rng::fnv1a,
    time::SimTime,
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

mod commit;
pub(crate) use commit::count;

const MAX_EXACT: i64 = (1_i64 << 53) - 1;
const DEPTH: usize = 32;
const LIMIT: usize = 256;
const LABEL: &str = "AI World · источники v1";

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Post,
}

/// Version 1 is immutable: corrections are new linked publications, not
/// destructive edits. Never resolve an old reference to the latest article.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Reference {
    pub world_id: String,
    pub kind: Kind,
    pub id: PostId,
    pub version: u32,
    pub source_seq: i64,
    pub author: ResidentId,
    pub at_minute: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "relation", rename_all = "snake_case", deny_unknown_fields)]
pub enum Origin {
    /// "Should this reader follow this resident?" is the actionable claim.
    Primary {
        subject: ResidentId,
        supports: bool,
    },
    /// Independently attested by the publisher; not inferred from wording.
    Witness {
        claim: Reference,
        supports: bool,
    },
    Quote {
        parent: Reference,
    },
    Retelling {
        parent: Reference,
    },
    Correction {
        parent: Reference,
        supports: bool,
    },
}

impl Origin {
    fn parent(&self) -> Option<&Reference> {
        match self {
            Self::Primary { .. } => None,
            Self::Witness { claim, .. } => Some(claim),
            Self::Quote { parent }
            | Self::Retelling { parent }
            | Self::Correction { parent, .. } => Some(parent),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    /// Attach metadata to the actor's own already committed publication.
    Attribute { origin: Origin },
    /// Explicit delivery, never implicit when a view or a feed is opened.
    Read,
    /// Only a positive and currently accessible balance can produce Follow.
    Decide,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world_id: String,
    pub actor: ResidentId,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub request_id: String,
    pub target: Reference,
    pub payload: Operation,
}

/// Trusted host, NOT request fields. Host checks the exact operation (including
/// semantics of declared sources), current public visibility and free interval.
pub struct Access<'a> {
    pub active_world: &'a str,
    pub actor: ResidentId,
    pub public: &'a dyn Fn(&Reference) -> bool,
}

pub struct Admission<'a> {
    pub viewer: Access<'a>,
    pub approves: &'a dyn Fn(&Command) -> bool,
    pub free_minutes: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub target: Reference,
    pub origin: Origin,
    pub attributed_seq: i64,
    pub attributed_minute: i64,
    pub claim: PostId,
    pub root: PostId,
    pub edition: PostId,
    pub supports: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Choice {
    Unread,
    Verify,
    Decline,
    Follow,
}

/// A stance, NOT truth or a calibrated probability. In particular an absent
/// score denotes no delivery, not a 50/50 tie between two contrary sources.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Opinion {
    pub choice: Choice,
    pub index: Option<u8>,
    pub for_count: u32,
    pub against_count: u32,
    /// Only the best delivery per root, addressed by read event seq.
    pub source_refs: Vec<i64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Committed,
    WrongScope,
    Denied,
    Invalid,
    Stale,
    Busy,
    Conflict,
    NoChange,
    Unavailable,
}

type Check<T> = Result<T, Reason>;

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ResultInfo {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub followed: Option<ResidentId>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Effect {
    // Detect accidental replacement of an existing public body on replay
    // without retaining or returning the full body in a reader projection.
    post_fingerprint: Option<u64>,
    cost_minutes: i64,
    source_refs: Vec<i64>,
    followed: Option<ResidentId>,
    link: Option<Link>,
    opinion: Option<Opinion>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    payload_version: u16,
    command: Command,
    effect: Effect,
}

/// Only pointers and resolved metadata, no copies of text or account records.
#[derive(Clone, Debug, Default)]
pub struct State {
    pub(crate) revision: i64,
    /// Bounded to the native post window. Used only to verify *new* origins.
    recent: BTreeMap<PostId, i64>,
    world_id: Option<String>,
    last_minute: i64,
    papers: BTreeMap<PostId, Link>,
    readers: BTreeMap<ResidentId, Reader>,
    requests: BTreeMap<String, (i64, u64)>,
}

#[derive(Clone, Debug, Default, Serialize)]
struct Reader {
    until: i64,
    // claim -> delivered post -> (actual read seq, paid interval end)
    seen: BTreeMap<PostId, BTreeMap<PostId, (i64, i64)>>,
    considered: BTreeMap<PostId, Vec<i64>>,
}

fn key(s: &str, request: bool) -> bool {
    (1..=96).contains(&s.len())
        && !matches!(s, "." | "..")
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b) || request && b == b':')
}

impl State {
    pub fn revision(&self) -> i64 {
        self.revision
    }
    pub(crate) fn count(&self) -> u64 {
        self.requests.len() as u64
    }

    pub(crate) fn fingerprint(&self) -> Option<u64> {
        (!self.requests.is_empty()).then(|| {
            fnv1a(
                &serde_json::to_vec(&(
                    &self.world_id,
                    self.last_minute,
                    &self.papers,
                    &self.readers,
                    &self.requests,
                ))
                .expect("source state"),
            )
        })
    }

    /// Internal publisher helper. This never creates a release or a read.
    fn address(
        &self,
        w: &World,
        world: &str,
        author: u32,
        id: PostId,
        at: SimTime,
    ) -> Check<Reference> {
        if !key(world, false) || self.world_id.as_deref().is_some_and(|s| s != world) {
            return Err(Reason::WrongScope);
        }
        let p = w
            .posts
            .iter()
            .find(|p| p.id == id && p.author == author && p.at <= at)
            .ok_or(Reason::Unavailable)?;
        Ok(Reference {
            world_id: world.into(),
            kind: Kind::Post,
            id,
            version: 1,
            source_seq: *self.recent.get(&id).ok_or(Reason::Unavailable)?,
            author,
            at_minute: p.at.0,
        })
    }

    /// Traversal is all-or-nothing; a dangling or revoked ancestor hides its
    /// descendants, even their IDs. No latest-version lookup or future facts.
    fn path<'s>(
        &'s self,
        target: &Reference,
        at: SimTime,
        viewer: Option<&Access<'_>>,
    ) -> Check<Vec<&'s Link>> {
        let mut out = Vec::new();
        let mut next = Some(target);
        while let Some(t) = next {
            let paper = self.papers.get(&t.id).ok_or(Reason::Denied)?;
            if out.len() >= DEPTH
                || &paper.target != t
                || paper.attributed_minute > at.0
                || t.at_minute > at.0
                || viewer.is_some_and(|v| v.active_world != t.world_id || !(v.public)(t))
            {
                return Err(Reason::Denied);
            }
            out.push(paper);
            next = paper.origin.parent();
        }
        out.reverse();
        Ok(out)
    }

    fn opinion(
        &self,
        actor: u32,
        claim: &Reference,
        at: SimTime,
        viewer: Option<&Access<'_>>,
    ) -> Check<Opinion> {
        if self.path(claim, at, viewer)?.len() != 1 {
            return Err(Reason::Invalid);
        }
        let mut best = BTreeMap::new();
        if let Some(seen) = self.readers.get(&actor).and_then(|r| r.seen.get(&claim.id)) {
            for (id, (seq, end)) in seen {
                if *end > at.0 {
                    continue;
                }
                let p = &self.papers[id];
                self.path(&p.target, at, viewer)?;
                // A belated copy of an old edition never unlearns a correction.
                let edition = self.papers[&p.edition].attributed_seq;
                let slot = best.entry(p.root).or_insert((edition, *seq, p.supports));
                if edition > slot.0 || (edition == slot.0 && *seq < slot.1) {
                    *slot = (edition, *seq, p.supports);
                }
            }
        }
        let n = best.len() as u32;
        let yes = best.values().filter(|v| v.2).count() as u32;
        let no = n - yes;
        let choice = if n == 0 {
            Choice::Unread
        } else if yes == no {
            Choice::Verify
        } else if yes > no {
            Choice::Follow
        } else {
            Choice::Decline
        };
        Ok(Opinion {
            choice,
            index: (n > 0).then_some(((yes + 1) * 100 / (n + 2)) as u8),
            for_count: yes,
            against_count: no,
            source_refs: best.into_values().map(|v| v.1).collect(),
        })
    }

    fn attribute(
        &self,
        w: &World,
        c: &Command,
        at: SimTime,
        origin: &Origin,
        viewer: Option<&Access<'_>>,
    ) -> Check<Link> {
        let t = &c.target;
        if self.address(w, &c.world_id, c.actor, t.id, at)? != *t || t.source_seq > self.revision {
            return Err(Reason::Invalid);
        }
        if self.papers.contains_key(&t.id) {
            return Err(Reason::NoChange);
        }
        let mut link = Link {
            target: t.clone(),
            origin: origin.clone(),
            attributed_seq: self.revision + 1,
            attributed_minute: at.0,
            claim: t.id,
            root: t.id,
            edition: t.id,
            supports: false,
        };
        if let Some(parent) = origin.parent() {
            let path = self.path(parent, at, viewer)?;
            if path.len() >= DEPTH
                || parent.source_seq >= t.source_seq
                || parent.at_minute > t.at_minute
            {
                return Err(Reason::Invalid);
            }
            let prior = path.last().ok_or(Reason::Invalid)?;
            if prior.attributed_seq >= t.source_seq || prior.attributed_minute > t.at_minute {
                return Err(Reason::Invalid);
            }
            link.claim = prior.claim;
            let known = self
                .readers
                .get(&c.actor)
                .and_then(|r| r.seen.get(&prior.claim));
            match origin {
                Origin::Quote { .. } | Origin::Retelling { .. } => {
                    // A public link is not evidence of exposure. A different
                    // publisher must have completed this specific read first.
                    if parent.author != c.actor
                        && !known
                            .and_then(|k| k.get(&parent.id))
                            .is_some_and(|(seq, end)| *seq < t.source_seq && *end <= t.at_minute)
                    {
                        return Err(Reason::Invalid);
                    }
                    if matches!(origin, Origin::Quote { .. }) {
                        // Literal quotation of a complete parent, not fuzzy matching.
                        let body =
                            |id| w.posts.iter().find(|p| p.id == id).map(|p| p.text.as_str());
                        let cited = body(parent.id).ok_or(Reason::Unavailable)?;
                        if cited.trim().is_empty() || !body(t.id).is_some_and(|s| s.contains(cited))
                        {
                            return Err(Reason::Invalid);
                        }
                    }
                    link.root = prior.root;
                    link.edition = prior.edition;
                    link.supports = prior.supports;
                }
                Origin::Witness { supports, .. } => {
                    // Distinct attested primary authors only. Another account
                    // or a repeated report by the same author is not a witness.
                    if prior.claim != parent.id
                        || known.is_some()
                        || self
                            .papers
                            .values()
                            .any(|p| p.claim == prior.claim && p.target.author == c.actor)
                    {
                        return Err(Reason::Invalid);
                    }
                    link.supports = *supports;
                }
                Origin::Correction { supports, .. } => {
                    if prior.edition != parent.id
                        || parent.author != c.actor
                        || *supports == prior.supports
                        || self.papers.values().any(|p| {
                            p.root == prior.root
                                && p.edition == p.target.id
                                && p.attributed_seq > prior.attributed_seq
                        })
                    {
                        return Err(Reason::Invalid);
                    }
                    link.root = prior.root;
                    link.supports = *supports;
                }
                Origin::Primary { .. } => return Err(Reason::Invalid),
            }
        } else if let Origin::Primary { subject, supports } = origin {
            if !w.residents.get(subject).is_some_and(|r| r.alive && !r.real) {
                return Err(Reason::Unavailable);
            }
            link.supports = *supports;
        }
        Ok(link)
    }

    fn plan(
        &self,
        w: &World,
        c: &Command,
        at: SimTime,
        viewer: Option<&Access<'_>>,
    ) -> Check<Effect> {
        let aid = c.actor;
        let target = &c.target;
        if c.world_id != target.world_id
            || self.world_id.as_deref().is_some_and(|s| s != c.world_id)
        {
            return Err(Reason::WrongScope);
        }
        if !key(&c.world_id, false)
            || !key(&c.request_id, true)
            || !(1..MAX_EXACT).contains(&self.revision)
            || self.requests.contains_key(&c.request_id)
        {
            return Err(Reason::Invalid);
        }
        if c.expected_revision != self.revision
            || c.expected_minute != at.0
            || at < w.start
            || at.0 < self.last_minute
        {
            return Err(Reason::Stale);
        }
        if !w
            .residents
            .get(&aid)
            .is_some_and(|r| !r.real && life::available(r, at))
        {
            return Err(Reason::Unavailable);
        }
        if viewer.is_some_and(|v| !(v.public)(target)) {
            return Err(Reason::Denied);
        }
        let mut e = Effect {
            post_fingerprint: None,
            cost_minutes: 0,
            source_refs: vec![],
            followed: None,
            link: None,
            opinion: None,
        };
        match &c.payload {
            Operation::Attribute { origin } => {
                let link = self.attribute(w, c, at, origin, viewer)?;
                let p = w
                    .posts
                    .iter()
                    .find(|p| p.id == target.id)
                    .ok_or(Reason::Unavailable)?;
                e.post_fingerprint = Some(fnv1a(
                    &serde_json::to_vec(&(&p.text, &p.topic)).expect("post"),
                ));
                e.source_refs.push(target.source_seq);
                if let Some(parent) = origin.parent() {
                    e.source_refs.push(self.papers[&parent.id].attributed_seq);
                }
                e.link = Some(link);
            }
            Operation::Read => {
                let path = self.path(target, at, viewer)?;
                let paper = path.last().ok_or(Reason::Invalid)?;
                if let Some(seen) = self
                    .readers
                    .get(&aid)
                    .and_then(|r| r.seen.get(&paper.claim))
                {
                    if seen.contains_key(&target.id) {
                        return Err(Reason::NoChange);
                    }
                    if seen.len() >= LIMIT {
                        return Err(Reason::Unavailable);
                    }
                }
                e.cost_minutes = 2;
                e.source_refs = vec![paper.attributed_seq];
            }
            Operation::Decide => {
                let op = self.opinion(aid, target, at, viewer)?;
                if op.choice == Choice::Unread {
                    return Err(if self.readers.get(&aid).is_some_and(|r| r.until > at.0) {
                        Reason::Busy
                    } else {
                        Reason::Unavailable
                    });
                }
                if self
                    .readers
                    .get(&aid)
                    .and_then(|r| r.considered.get(&target.id))
                    == Some(&op.source_refs)
                {
                    return Err(Reason::NoChange);
                }
                let Origin::Primary { subject, .. } = self.papers[&target.id].origin else {
                    return Err(Reason::Invalid);
                };
                if op.choice == Choice::Follow {
                    if subject == aid || w.residents[&aid].following.contains(&subject) {
                        return Err(Reason::NoChange);
                    }
                    if !w
                        .residents
                        .get(&subject)
                        .is_some_and(|r| r.alive && !r.real && r.followers < u32::MAX)
                    {
                        return Err(Reason::Unavailable);
                    }
                    e.followed = Some(subject);
                    e.cost_minutes = 2;
                } else {
                    e.cost_minutes = 1;
                }
                e.source_refs = op.source_refs.clone();
                e.opinion = Some(op);
            }
        }
        if e.cost_minutes > 0 {
            let end = at.0.checked_add(e.cost_minutes).ok_or(Reason::Invalid)?;
            if end > SimTime::from_ymd(9999, 12, 31).0
                || self.readers.get(&aid).is_some_and(|r| r.until > at.0)
                || w.paths
                    .get(&aid)
                    .and_then(|p| p.booking.as_ref())
                    .is_some_and(|b| b.when >= at && b.when.0 < end)
            {
                return Err(Reason::Busy);
            }
        }
        Ok(e)
    }

    pub(crate) fn observe(&mut self, ev: &Event, keep: usize) {
        self.revision += 1;
        if let Event::ActionResolved { id, actions, .. } = ev {
            for a in actions {
                if !a.ok || !matches!(&a.primitive, Primitive::Post { .. }) {
                    continue;
                }
                for (actor, d) in &a.effects {
                    if let Delta::Post { id: post, .. } = d
                        && actor == id
                    {
                        self.recent.insert(*post, self.revision);
                        if self.recent.len() > keep {
                            self.recent.pop_first();
                        }
                    }
                }
            }
        }
        let Some(r) = receipt(ev) else { return };
        let c = &r.command;
        self.world_id.get_or_insert_with(|| c.world_id.clone());
        self.requests
            .insert(c.request_id.clone(), (self.revision, fingerprint(ev)));
        self.last_minute = c.expected_minute;
        if let Some(p) = &r.effect.link {
            self.papers.insert(p.target.id, p.clone());
        }
        if r.effect.cost_minutes > 0 {
            let reader = self.readers.entry(c.actor).or_default();
            reader.until = self.last_minute + r.effect.cost_minutes;
            if c.payload == Operation::Read {
                let claim = self.papers[&c.target.id].claim;
                reader
                    .seen
                    .entry(claim)
                    .or_default()
                    .insert(c.target.id, (self.revision, reader.until));
            } else if c.payload == Operation::Decide {
                reader
                    .considered
                    .insert(c.target.id, r.effect.source_refs.clone());
            }
        }
    }
}

fn fingerprint(ev: &Event) -> u64 {
    fnv1a(&serde_json::to_vec(ev).expect("source receipt"))
}

fn marker(d: &Delta) -> Option<&Receipt> {
    if let Delta::SourceReceipt { record } = d {
        Some(record)
    } else {
        None
    }
}
pub(crate) fn receipt(ev: &Event) -> Option<&Receipt> {
    match ev {
        Event::Effects { effects, .. } => effects.iter().find_map(|(_, d)| marker(d)),
        Event::ActionResolved { actions, .. } => actions
            .iter()
            .flat_map(|a| &a.effects)
            .find_map(|(_, d)| marker(d)),
        _ => None,
    }
}

/// Rebuild the decision from the historical prefix, not from the last
/// edition, today's rights, popularity, generated prose or a later delivery.
pub(crate) fn check(w: &World, seq: i64, at: SimTime, ev: &Event) -> anyhow::Result<()> {
    use anyhow::ensure;
    let Some(r) = receipt(ev) else {
        // An ordinary intent can contain any text, even our label. Missing
        // receipts are detected by the transactional watermark, not a string.
        return Ok(());
    };
    let c = &r.command;
    let expected = w
        .sources
        .plan(w, c, at, None)
        .map_err(|why| anyhow::anyhow!("Источник №{seq}: {why:?}"))?;
    ensure!(
        r.payload_version == 1 && seq == c.expected_revision + 1 && expected == r.effect,
        "Подмена источника №{seq}"
    );
    let actor = c.actor;
    match ev {
        Event::Effects { id, cause, effects } => ensure!(
            *id == actor
                && cause == LABEL
                && expected.followed.is_none()
                && matches!(effects.as_slice(),[(who,Delta::SourceReceipt{..})] if *who==actor),
            "Недопустимый результат №{seq}"
        ),
        Event::ActionResolved {
            id,
            intent,
            actions,
        } => {
            let [a] = actions.as_slice() else {
                anyhow::bail!("Постороннее действие №{seq}")
            };
            let target = expected
                .followed
                .ok_or_else(|| anyhow::anyhow!("Подписка не подтверждена №{seq}"))?;
            ensure!(
                *id == actor
                    && intent == LABEL
                    && a.ok
                    && a.minutes == 2
                    && a.price.is_none()
                    && a.follow_origin.is_none()
                    && a.primitive == Primitive::Follow { who: target }
                    && matches!(a.effects.as_slice(),[(who,Delta::Follow{target:t}),(owner,Delta::SourceReceipt{..})]
                    if *t==target && *who==actor && *owner==actor),
                "Подмена подписки №{seq}"
            );
        }
        _ => anyhow::bail!("Неизвестное событие №{seq}"),
    }
    Ok(())
}
