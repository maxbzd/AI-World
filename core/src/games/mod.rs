//! Original, declarative games played by residents. The only durable record
//! is an event in R6. There is no executable user content, network or artwork.
mod journal;
mod puzzle;
mod view;

use crate::{
    life,
    time::{MIN_PER_DAY, MIN_PER_WEEK, SimTime},
    world::{Resident, World},
};
pub use journal::Access;
pub use puzzle::{Board, Verdict};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
pub use view::Reference;

type Rid = u32;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub request_id: String,
    pub world_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub actor: Rid,
    pub author: Rid,
    pub work: u32,
    pub version: u32,
    pub command: Command,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Command {
    /// The design is required even if an existing R6 Work has a title.
    Publish {
        price_minor: i64,
        tutorial: Board,
        puzzle: Board,
        jammed: Option<u8>,
    },
    /// Steam wishlist is private. A price quote never creates a reservation.
    Wish {
        enabled: bool,
    },
    Buy {
        quoted_minor: i64,
    },
    /// itch.io trial is a different, free board. It never confers a full license.
    Trial {
        moves: Vec<u8>,
    },
    Play {
        moves: Vec<u8>,
    },
    Review {
        recommend: bool,
    },
    /// Public anonymous feedback, anchored to a real experience.
    Discuss {
        message: Topic,
        parent: Option<i64>,
    },
    Repair {
        report: i64,
    },
    Withdraw,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Topic {
    Jam,
    Hint,
    Thanks,
    Investigating,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
    result: Consequence,
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Consequence {
    amount_minor: i64,
    cost_minutes: i64,
    verdict: Option<Verdict>,
    source_seq: Option<i64>,
}

#[derive(Debug, Clone, Serialize)]
struct Session {
    seq: i64,
    version: u32,
    at: i64,
    end: i64,
    verdict: Verdict,
}

#[derive(Debug, Clone, Serialize)]
struct Feedback {
    seq: i64,
    version: u32,
    parent: Option<i64>,
    message: Topic,
}

#[derive(Debug, Clone, Serialize)]
struct Rating {
    seq: i64,
    version: u32,
    recommend: bool,
    session: i64,
}

#[derive(Debug, Clone, Serialize)]
struct Page {
    id: i64,
    author: Rid,
    work: u32,
    version: u32,
    published: i64,
    price_minor: i64,
    tutorial: Board,
    puzzle: Board,
    jammed: Option<u8>,
    sold: BTreeMap<Rid, i64>,
    wishes: BTreeSet<Rid>,
    trials: BTreeMap<Rid, Session>,
    players: BTreeMap<Rid, Session>,
    reviews: BTreeMap<Rid, Rating>,
    thread: Vec<Feedback>,
    repair: Option<i64>,
    withdrawn: bool,
}
#[derive(Debug, Clone, Default, Serialize)]
pub(crate) struct Catalog {
    pages: BTreeMap<i64, Page>,
    /// Only a sequence pointer per receipt, not a second event log.
    ids: BTreeMap<String, BTreeMap<String, i64>>,
    /// Derived from real resolved steps; not part of the dormant game digest.
    #[serde(skip)]
    until: BTreeMap<Rid, i64>,
}

impl Catalog {
    pub(crate) fn observe(
        &mut self,
        id: Rid,
        t: SimTime,
        actions: &[crate::model::ResolvedAction],
    ) {
        let end = actions
            .iter()
            .fold(t.0, |m, a| m.saturating_add(a.minutes.max(0)));
        if end > t.0 {
            let until = self.until.entry(id).or_default();
            *until = (*until).max(end);
        }
    }
    fn find(&self, author: Rid, work: u32) -> Option<&Page> {
        self.pages
            .values()
            .find(|p| p.author == author && p.work == work)
    }
    pub(crate) fn managed(&self, author: Rid, work: u32) -> bool {
        self.find(author, work).is_some()
    }
    fn receipt(&self, q: &Request) -> Option<i64> {
        self.ids.get(&q.world_id)?.get(&q.request_id).copied()
    }
    pub(crate) fn is_empty(&self) -> bool {
        self.pages.is_empty()
    }
}

fn eligible(w: &World, id: Rid, t: SimTime) -> Option<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| r.alive && !r.real && r.age(t) >= 18)
}

fn slot(w: &World, r: &Resident, t: SimTime, len: i64) -> bool {
    let end = t.plus_minutes(len);
    let job = r.occupation.as_ref().map_or_else(
        || {
            if t.weekday() < 5 && r.profession.is_some() {
                480
            } else {
                0
            }
        },
        |o| o.schedule.minutes(t),
    );
    let study = if t.weekday() < 5 && r.studying.is_some() {
        150
    } else {
        0
    };
    // The base schedule supplies minutes, not the start of a shift. Allocate
    // work/study first, then reserve the same daily optional activity as R6.
    if !life::available(r, t)
        || r.body.energy < 24.0
        || t.minute_of_day() < 480 + job + study
        || t.minute_of_day() + len > 22 * 60
        || w.games.until.get(&r.id).is_some_and(|u| *u > t.0)
        || t.next_periodic(crate::sim::weekly_phase(r.id), MIN_PER_WEEK) < end
        || r.wake_at.is_some_and(|x| x >= t && x < end)
        || w.agendas
            .get(&r.id)
            .is_some_and(|a| a.active.iter().any(|p| p.due >= t && p.due < end))
    {
        return false;
    }
    !w.paths.get(&r.id).is_some_and(|p| {
        p.fatigue > 80.
            || p.pending.is_some()
            || p.last_session.is_some_and(|x| t.0 - x.0 < MIN_PER_DAY)
            || p.booking
                .as_ref()
                .is_some_and(|b| b.when >= t.plus_minutes(-120) && b.when < end)
    })
}

fn token(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|x| x.is_ascii_alphanumeric() || b".-_:/".contains(&x))
}
fn session(p: &Page, actor: Rid, t: SimTime) -> Result<&Session, &'static str> {
    p.players
        .get(&actor)
        .filter(|s| s.version == p.version && s.end <= t.0)
        .ok_or("play_current_version_first")
}

impl Request {
    fn plan(&self, w: &World, t: SimTime) -> Result<Consequence, &'static str> {
        use Command::*;
        if !token(&self.request_id)
            || !token(&self.world_id)
            || self.expected_revision != w.journal_revision
            || self.expected_minute != t.0
            || !(1..(1i64 << 53) - 1).contains(&self.expected_revision)
        {
            return Err("stale_or_invalid");
        }
        let author = eligible(w, self.author, t).ok_or("unavailable")?;
        let me = eligible(w, self.actor, t)
            .filter(|r| life::available(r, t))
            .ok_or("unavailable")?;
        let art = author
            .works
            .iter()
            .find(|a| a.id == self.work && a.kind == "game" && a.published.is_some_and(|x| x <= t))
            .ok_or("not_published_game")?;
        let page = w.games.find(self.author, self.work);
        let mut result = Consequence::default();
        let owner = self.actor == self.author;
        if let Publish {
            price_minor,
            tutorial,
            puzzle,
            jammed,
        } = &self.command
        {
            if page.is_some()
                || !owner
                || self.version != 0
                || !(1..=1_000_000_000).contains(price_minor)
                || !tutorial.valid()
                || !puzzle.valid()
                || tutorial == puzzle
                || jammed.is_some_and(|v| v >= 3 || !puzzle.needs(v))
            {
                return Err("invalid_release");
            }
            return Ok(result);
        }
        let p = page
            .filter(|p| !p.withdrawn && p.version == self.version)
            .ok_or("unavailable")?;
        let paid = p.sold.get(&self.actor);
        result.source_seq = Some(p.repair.unwrap_or(p.id));
        match &self.command {
            Publish { .. } => unreachable!(),
            Withdraw if owner => {}
            Wish { enabled }
                if !owner && paid.is_none() && *enabled != p.wishes.contains(&self.actor) => {}
            Buy { quoted_minor } if !owner && paid.is_none() => {
                if *quoted_minor != p.price_minor {
                    return Err("price_changed");
                }
                if me.cash_minor < p.price_minor {
                    return Err("insufficient_funds");
                }
                author
                    .cash_minor
                    .checked_add(p.price_minor)
                    .ok_or("overflow")?;
                art.income_minor
                    .checked_add(p.price_minor)
                    .ok_or("overflow")?;
                result.amount_minor = p.price_minor;
            }
            Trial { moves } | Play { moves } if !owner => {
                let demo = matches!(self.command, Trial { .. });
                let (minutes, board, jam) = if demo {
                    (10, &p.tutorial, None)
                } else {
                    result.source_seq = Some(*paid.ok_or("no_license")?);
                    (30, &p.puzzle, p.jammed)
                };
                let verdict = board.run(moves, jam)?;
                if !slot(w, me, t, minutes) {
                    return Err("busy");
                }
                result.cost_minutes = minutes;
                result.verdict = Some(verdict);
            }
            Review { recommend } => {
                let s = session(p, self.actor, t)?;
                if p.reviews
                    .get(&self.actor)
                    .is_some_and(|x| x.session == s.seq && x.recommend == *recommend)
                {
                    return Err("unchanged");
                }
                result.source_seq = Some(s.seq);
            }
            Discuss { message, parent } => {
                if p.thread.len() >= 512 {
                    return Err("thread_full");
                }
                if let Some(parent) = parent {
                    if !p.thread.iter().any(|x| x.seq == *parent) {
                        return Err("unknown_parent");
                    }
                }
                if owner {
                    if parent.is_none() || *message != Topic::Investigating {
                        return Err("owner_reply_only");
                    }
                    result.source_seq = *parent;
                } else {
                    let s = session(p, self.actor, t)?;
                    if matches!(message, Topic::Investigating)
                        || (*message == Topic::Jam && s.verdict != Verdict::Jammed)
                    {
                        return Err("unsupported_report");
                    }
                    result.source_seq = Some(s.seq);
                }
            }
            Repair { report } if owner && p.jammed.is_some() => {
                if !p
                    .thread
                    .iter()
                    .any(|x| x.seq == *report && x.version == p.version && x.message == Topic::Jam)
                {
                    return Err("unknown_report");
                }
                result.source_seq = Some(*report);
            }
            _ => return Err("not_allowed"),
        }
        Ok(result)
    }
}

impl Record {
    pub(crate) fn check(&self, w: &World, seq: i64, t: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            self.payload_version == 1
                && seq == w.journal_revision + 1
                && w.games.receipt(&self.request).is_none()
                && self.request.plan(w, t).ok().as_ref() == Some(&self.result),
            "games: inconsistent record at {seq}"
        );
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, t: SimTime) {
        use Command::*;
        let q = &self.request;
        let seq = w.journal_revision + 1;
        w.games
            .ids
            .entry(q.world_id.clone())
            .or_default()
            .insert(q.request_id.clone(), seq);
        if let Publish {
            price_minor,
            tutorial,
            puzzle,
            jammed,
        } = q.command
        {
            w.games.pages.insert(
                seq,
                Page {
                    id: seq,
                    author: q.author,
                    work: q.work,
                    version: 1,
                    published: t.0,
                    price_minor,
                    tutorial,
                    puzzle,
                    jammed,
                    sold: BTreeMap::new(),
                    wishes: BTreeSet::new(),
                    trials: BTreeMap::new(),
                    players: BTreeMap::new(),
                    reviews: BTreeMap::new(),
                    thread: vec![],
                    repair: None,
                    withdrawn: false,
                },
            );
            return;
        }
        let Some(p) = w
            .games
            .pages
            .values_mut()
            .find(|p| p.author == q.author && p.work == q.work)
        else {
            return;
        };
        match &q.command {
            Publish { .. } => unreachable!(),
            Wish { enabled: true } => {
                p.wishes.insert(q.actor);
            }
            Wish { enabled: false } => {
                p.wishes.remove(&q.actor);
            }
            Buy { .. } => {
                p.sold.insert(q.actor, seq);
                p.wishes.remove(&q.actor);
                let price = self.result.amount_minor;
                if let Some(r) = w.residents.get_mut(&q.actor) {
                    r.cash_minor -= price;
                }
                if let Some(r) = w.residents.get_mut(&q.author) {
                    r.cash_minor += price;
                    r.life.peak_cash = r.life.peak_cash.max(r.cash_minor);
                    if let Some(work) = r.works.iter_mut().find(|x| x.id == q.work) {
                        work.income_minor += price;
                    }
                }
            }
            Trial { .. } | Play { .. } => {
                let Some(verdict) = self.result.verdict else {
                    return;
                };
                let d = self.result.cost_minutes;
                let s = Session {
                    seq,
                    version: p.version,
                    at: t.0,
                    end: t.0 + d,
                    verdict,
                };
                let trial = matches!(q.command, Trial { .. });
                if trial {
                    p.trials.insert(q.actor, s);
                } else {
                    p.players.insert(q.actor, s);
                }
                w.paths.entry(q.actor).or_default().apply(
                    t,
                    &life::Change::Session {
                        entry: life::Entry {
                            at: t,
                            activity: "game".into(),
                            subject: "leisure".into(),
                            note: if trial {
                                "Пробная партия".into()
                            } else {
                                "Игра".into()
                            },
                            change: 0.,
                            minutes: d,
                        },
                        skill: None,
                        strain: 1.,
                        social: 0.,
                    },
                );
            }
            Review { recommend } => {
                p.reviews.insert(
                    q.actor,
                    Rating {
                        seq,
                        version: p.version,
                        recommend: *recommend,
                        session: self.result.source_seq.unwrap_or_default(),
                    },
                );
            }
            Discuss { message, parent } => p.thread.push(Feedback {
                seq,
                version: p.version,
                message: *message,
                parent: *parent,
            }),
            Repair { .. } => {
                p.version += 1;
                p.repair = Some(seq);
                p.jammed = None;
            }
            Withdraw => p.withdrawn = true,
        }
    }
}

/// A managed title must never acquire a second estimated monthly payment,
/// including through a corrupted old simulation/replay mix.
pub(crate) fn check_event(
    w: &World,
    seq: i64,
    t: SimTime,
    event: &crate::events::Event,
) -> anyhow::Result<()> {
    use crate::events::Event;
    match event {
        Event::GameV1 { record } => record.check(w, seq, t)?,
        Event::WorkMonthly {
            id,
            work,
            income_minor,
            ..
        } if *income_minor != 0 => {
            anyhow::ensure!(
                !w.games.managed(*id, *work),
                "games: duplicate work income at {seq}"
            );
        }
        _ => {}
    }
    Ok(())
}
