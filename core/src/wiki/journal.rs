use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result as EngineResult, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// The local player chooses a resident *explicitly* via God mode. This is
/// not authentication for a network deployment. Observer actions cost nothing
/// because they cannot submit any intent at all.
#[derive(Clone, Copy)]
pub enum Access<'a> {
    Disabled,
    Observe(&'a str),
    God { world_id: &'a str, actor: u32 },
}

#[derive(Debug, Serialize, PartialEq, Eq, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Unavailable,
    Stale,
    Conflict,
    Unsupported,
    NoSource,
    Unread,
    Invalid,
    Full,
}

#[derive(Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
}

impl Outcome {
    fn new(reason: Reason, revision: i64, seq: Option<i64>) -> Self {
        Self {
            accepted: seq.is_some(),
            reason,
            event_refs: seq.into_iter().collect(),
            revision,
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
}

impl Request {
    fn fingerprint(&self) -> u64 {
        crate::rng::fnv1a(&serde_json::to_vec(self).expect("wiki request serializes"))
    }

    fn validate(&self, w: &World, at: SimTime) -> Result<(), Reason> {
        use Reason::*;
        let index = &w.wiki;
        if self.expected_minute != at.0
            || self.expected_revision != w.journal_revision
            || at.0 < index.last_minute
        {
            return Err(Stale);
        }
        if !token(&self.request_id) || !token(&self.world_id) || !active(w, self.actor, at) {
            return Err(Invalid);
        }
        if index.seen.contains_key(&self.request_id) {
            return Err(Conflict);
        }
        let retracting = matches!(self.action, Action::Close { .. } | Action::Withdraw { .. });
        if (index.seen.len() >= LIMIT && !retracting) || self.expected_revision >= MAX_ID {
            return Err(Full);
        }
        let q = Lookup {
            w,
            world_id: &self.world_id,
            at,
        };
        let current = |target: Target| -> Result<&Article, Reason> {
            let p = q.article(target.id).ok_or(Unavailable)?;
            if p.head().target != target {
                return Err(Stale);
            }
            Ok(p)
        };
        let informed = |target: Target| -> Result<&Article, Reason> {
            let p = current(target)?;
            if !index
                .notes
                .get(&self.actor)
                .and_then(|n| n.read.get(&target.id))
                .is_some_and(|i| i.target == target)
            {
                return Err(Unread);
            }
            Ok(p)
        };
        let know = |s: Source| {
            let link = q.resolve(s).ok_or(NoSource)?;
            if !q.known(self.actor, s) {
                return Err(Unread);
            }
            Ok(link)
        };
        let check_citations = |cs: &[Citation]| -> Result<(), Reason> {
            if !(1..=8).contains(&cs.len()) || !cs.iter().any(|c| !c.against) {
                return Err(NoSource);
            }
            let mut seen = BTreeSet::new();
            for c in cs {
                if !seen.insert(c.source) {
                    return Err(Invalid);
                }
                know(c.source)?;
            }
            Ok(())
        };
        match &self.action {
            Action::Dispatch { text, from } => {
                if !valid(text, 500) {
                    return Err(Invalid);
                }
                if let Some(s) = from {
                    if know(*s)?.chain.len() >= MAX_DEPTH {
                        return Err(Full);
                    }
                }
            }
            Action::Inspect { source } => {
                q.resolve(*source).ok_or(NoSource)?;
                if q.known(self.actor, *source) {
                    return Err(Conflict);
                }
            }
            Action::Write {
                target,
                title,
                body,
                reason,
                citations,
            } => {
                if !valid(title, 90) || !valid(body, 2000) || !valid(reason, 180) {
                    return Err(Invalid);
                }
                if let Some(t) = target {
                    let p = informed(*t)?;
                    if p.versions.len() >= 64 {
                        return Err(Full);
                    }
                    let v = p.head();
                    if *title == v.title && *body == v.body && *citations == v.citations {
                        return Err(Conflict);
                    }
                } else if index.articles.len() >= 128 {
                    return Err(Full);
                }
                check_citations(citations)?;
            }
            Action::Read { target } => {
                current(*target)?;
            }
            Action::Talk {
                target,
                text,
                citation,
            } => {
                let p = informed(*target)?;
                if p.comments.len() >= 128 {
                    return Err(Full);
                }
                if !valid(text, 500) {
                    return Err(Invalid);
                }
                know(citation.source)?;
            }
            Action::Revert {
                target,
                restore,
                reason,
            } => {
                let p = informed(*target)?;
                if *restore >= target.version || !valid(reason, 180) {
                    return Err(Invalid);
                }
                if p.versions.len() >= 64 {
                    return Err(Full);
                }
                let old = p.version(*restore).ok_or(Unavailable)?;
                check_citations(&old.citations)?;
            }
            Action::Close { target } => {
                // The owner may close even a page hidden by a source withdrawal.
                let p = index.articles.get(&target.id).ok_or(Unavailable)?;
                if p.closed || p.versions[0].author != self.actor || p.head().target != *target {
                    return Err(Unavailable);
                }
            }
            Action::Withdraw { source } => {
                if *source != Source::local(Kind::Dispatch, source.id)
                    || index
                        .dispatches
                        .get(&source.id)
                        .is_none_or(|d| d.author != self.actor || d.withdrawn)
                {
                    return Err(Unavailable);
                }
            }
        }
        Ok(())
    }
}

impl Record {
    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> EngineResult<()> {
        ensure!(
            self.payload_version == 1
                && self.fingerprint == self.request.fingerprint()
                && seq == w.journal_revision + 1
                && self.request.validate(w, at).is_ok(),
            "Некорректная запись энциклопедии №{seq}"
        );
        Ok(())
    }

    /// Called only after validation against the immediately preceding state.
    pub(crate) fn apply(&self, w: &mut World, t: SimTime) {
        let r = &self.request;
        let seq = w.journal_revision + 1;
        let at = t.0;
        let author = r.actor;
        match &r.action {
            Action::Dispatch { text, from } => {
                let source = Source::local(Kind::Dispatch, seq);
                w.wiki.dispatches.insert(
                    seq,
                    Dispatch {
                        author,
                        at,
                        text: text.clone(),
                        from: *from,
                        withdrawn: false,
                    },
                );
                w.wiki
                    .notes
                    .entry(author)
                    .or_default()
                    .sources
                    .insert(seq, source);
            }
            Action::Inspect { source } => {
                if source.kind == Kind::Post
                    && let Some(post) = w.posts.iter().find(|p| i64::from(p.id) == source.id)
                {
                    w.wiki
                        .pinned_posts
                        .entry(source.id)
                        .or_insert_with(|| post.clone());
                }
                w.wiki
                    .notes
                    .entry(author)
                    .or_default()
                    .sources
                    .insert(seq, *source);
            }
            Action::Read { target } => {
                let read = Lookup {
                    w,
                    at: t,
                    world_id: &r.world_id,
                }
                .opinion(author, *target, seq);
                w.wiki
                    .notes
                    .entry(author)
                    .or_default()
                    .read
                    .insert(target.id, read);
            }
            Action::Write {
                target,
                title,
                body,
                reason,
                citations,
            } => {
                let id = target.map_or(seq, |t| t.id);
                let p = w.wiki.articles.entry(id).or_default();
                let target = Target {
                    id,
                    version: p.versions.len() as u32 + 1,
                };
                p.versions.push(Edition {
                    target,
                    seq,
                    at,
                    author,
                    title: title.clone(),
                    body: body.clone(),
                    reason: reason.clone(),
                    citations: citations.clone(),
                    restored: None,
                });
            }
            Action::Talk {
                target,
                text,
                citation,
            } => {
                w.wiki
                    .articles
                    .get_mut(&target.id)
                    .unwrap()
                    .comments
                    .push(Comment {
                        target: *target,
                        seq,
                        author,
                        at,
                        text: text.clone(),
                        citation: *citation,
                    });
            }
            Action::Revert {
                target,
                restore,
                reason,
            } => {
                let p = w.wiki.articles.get_mut(&target.id).unwrap();
                let v = p.version(*restore).unwrap().clone();
                let target = Target {
                    id: target.id,
                    version: target.version + 1,
                };
                p.versions.push(Edition {
                    target,
                    seq,
                    at,
                    author,
                    reason: reason.clone(),
                    restored: Some(*restore),
                    ..v
                });
            }
            Action::Close { target } => w.wiki.articles.get_mut(&target.id).unwrap().closed = true,
            Action::Withdraw { source } => {
                w.wiki.dispatches.get_mut(&source.id).unwrap().withdrawn = true
            }
        }
        w.wiki.last_minute = at;
        w.wiki.seen.insert(r.request_id.clone(), seq);
    }
}

// Check both the journal and the simulation clock, which can advance while
// there are no new events. An obsolete second handle must never grant access.
pub(super) fn check_snapshot(w: &World, conn: &Connection) -> EngineResult<()> {
    let (seq, high, minute, pending):(i64,i64,String,bool) = conn.query_row(
        "SELECT (SELECT MAX(seq) FROM events),seq,value,EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')
         FROM sqlite_sequence,meta WHERE name='events' AND key='now'", [], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)))?;
    ensure!(
        !pending && seq == high && high == w.journal_revision && minute.parse::<i64>()? == w.now.0,
        "wiki: stale"
    );
    Ok(())
}

impl Sim {
    pub fn wiki_command(&mut self, access: Access<'_>, r: Request) -> EngineResult<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let reject = |reason| Ok(Outcome::new(reason, rev, None));
        let Access::God { world_id, actor } = access else {
            return reject(Reason::Unavailable);
        };
        if r.actor != actor || r.world_id != world_id || !active(w, actor, w.now) {
            return reject(Reason::Unavailable);
        }
        let tx = Transaction::new_unchecked(
            self.store.wiki_connection()?,
            TransactionBehavior::Immediate,
        )?;
        check_snapshot(w, &tx)?;
        if let Some(&seq) = w.wiki.seen.get(&r.request_id) {
            let data: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |r| {
                    r.get(0)
                })?;
            if !matches!(serde_json::from_str::<Event>(&data)?,Event::Wiki{record} if record.payload_version == 1 && record.fingerprint == r.fingerprint() && record.request == r)
            {
                return reject(Reason::Conflict);
            }
            return Ok(Outcome::new(Reason::Replayed, rev, Some(seq)));
        }
        if let Err(why) = r.validate(w, w.now) {
            return reject(why);
        }
        let event = Event::Wiki {
            record: Box::new(Record {
                payload_version: 1,
                fingerprint: r.fingerprint(),
                request: r,
            }),
        };
        let now = w.now;
        let seq = self.store.append(now, &event)?;
        ensure!(seq == rev + 1, "wiki: sequence mismatch");
        tx.commit()?;
        self.world.apply(now, &event);
        self.stats.events += 1;
        Ok(Outcome::new(Reason::Applied, seq, Some(seq)))
    }
}
