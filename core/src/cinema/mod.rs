//! Owner-operated cinema in an offline R6 world. No network, media player
//! or additional clock. The only source of progress is the world's journal.
mod command;
mod projection;
mod session;

use crate::{life, time::SimTime, world::World};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub use projection::{Card, Catalog, Desk};
pub use session::{Access, Outcome, Session};

const MAX_SEQ: i64 = (1i64 << 53) - 1;
type Id = i64;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Youtube,
    Netflix,
    Independent,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Window {
    pub premiere: SimTime,
    pub until: SimTime,
    /// Payment on completion. No deposit or interim payout.
    pub price_minor: i64,
}

/// The first episode allocates a series id from its own event number. Names
/// are display data, never keys. Series remain on the original author's channel.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Chapter {
    pub series_id: Option<Id>,
    pub series_title: String,
    pub season: u16,
    pub episode: u16,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub title_id: Id,
    pub service: Service,
    pub license_seq: Id,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Release {
        work_id: u32,
        minutes: i64,
        chapter: Option<Chapter>,
        service: Service,
        window: Window,
    },
    /// A new window changes its own permit, not the film identity.
    License {
        title_id: Id,
        service: Service,
        previous: Option<Id>,
        window: Option<Window>,
    },
    Start {
        link: Link,
        minutes: i64,
        quoted_minor: i64,
    },
    Confirm {
        start_seq: Id,
    },
    Cancel {
        start_seq: Id,
    },
    Review {
        link: Link,
        stars: u8,
        text: String,
    },
    RemoveReview {
        title_id: Id,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: SimTime,
    pub request_id: String,
    pub action: Action,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub seq: Id,
    pub link: Link,
    pub author: u32,
    pub work_id: u32,
    pub position: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub completed: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
    receipt: Receipt,
}

#[derive(Clone, Debug, Serialize)]
struct Grant {
    seq: Id,
    window: Option<Window>,
}
#[derive(Clone, Debug, Serialize)]
struct Title {
    author: u32,
    work_id: u32,
    minutes: i64,
    chapter: Option<Chapter>,
    grants: BTreeMap<Service, Grant>,
    reviews: BTreeMap<u32, (u8, String, Link)>,
    positions: BTreeMap<u32, i64>,
    completed_on: BTreeMap<u32, Link>,
    paid_months: std::collections::BTreeSet<SimTime>,
}
#[derive(Clone, Debug, Serialize)]
struct Pending {
    seq: Id,
    link: Link,
    end: SimTime,
    minutes: i64,
}
#[derive(Clone, Debug, Default, Serialize)]
pub struct Cinema {
    titles: BTreeMap<Id, Title>,
    pending: BTreeMap<u32, Pending>,
    // Receipt pointers only. Retry compares the original request in SQLite.
    requests: BTreeMap<String, Id>,
}

impl Cinema {
    pub(crate) fn digest(&self, original: u64) -> u64 {
        if self.titles.is_empty() {
            return original;
        }
        crate::rng::mix(
            original,
            crate::rng::fnv1a(&serde_json::to_vec(self).expect("cinema projection")),
        )
    }

    /// A month with actual tickets on a film cannot also produce R6's
    /// estimated takings for that film. This is journal state, not an env flag.
    pub(crate) fn replaces(&self, actor: u32, work: u32, month_start: SimTime) -> bool {
        self.titles
            .values()
            .any(|t| t.author == actor && t.work_id == work && t.paid_months.contains(&month_start))
    }
}

pub(crate) fn check(world: &World, seq: i64, at: SimTime, ev: &crate::events::Event) -> Result<()> {
    use crate::events::Event;
    match ev {
        Event::CinemaV1 { record } => {
            ensure!(
                record.payload_version == 1 && record.request.expected_minute == at,
                "invalid cinema header"
            );
            ensure!(
                command::plan(world, &record.request, seq, at)? == record.receipt,
                "invalid cinema receipt"
            );
        }
        Event::WorkMonthly {
            id,
            work,
            income_minor,
            ..
        } if *income_minor > 0 => {
            ensure!(
                !world.cinema.replaces(*id, *work, at),
                "cinema: duplicate monthly income"
            );
        }
        _ => {}
    }
    Ok(())
}

/// Pure fold. Both saved and raw Sim loaders validate the command against
/// the prefix before applying. Live commands append and commit first.
pub(crate) fn apply(w: &mut World, now: SimTime, record: &Record) {
    let req = &record.request;
    let who = req.actor;
    let rc = &record.receipt;
    let c = &mut w.cinema;
    c.requests.insert(req.request_id.clone(), rc.seq);
    match &req.action {
        Action::Release {
            work_id,
            minutes,
            chapter,
            service,
            window,
        } => {
            let mut chapter = chapter.clone();
            if let Some(ch) = &mut chapter {
                ch.series_id.get_or_insert(rc.seq);
            }
            let grant = Grant {
                seq: rc.seq,
                window: Some(window.clone()),
            };
            c.titles.insert(
                rc.seq,
                Title {
                    author: who,
                    work_id: *work_id,
                    minutes: *minutes,
                    chapter,
                    grants: BTreeMap::from([(*service, grant)]),
                    reviews: BTreeMap::new(),
                    positions: BTreeMap::new(),
                    completed_on: BTreeMap::new(),
                    paid_months: Default::default(),
                },
            );
        }
        Action::License {
            title_id,
            service,
            window,
            ..
        } => {
            c.titles.get_mut(title_id).unwrap().grants.insert(
                *service,
                Grant {
                    seq: rc.seq,
                    window: window.clone(),
                },
            );
        }
        Action::Start { link, minutes, .. } => {
            c.pending.insert(
                who,
                Pending {
                    seq: rc.seq,
                    link: *link,
                    end: now.plus_minutes(*minutes),
                    minutes: *minutes,
                },
            );
            w.paths.entry(who).or_default().apply(
                now,
                &life::Change::Session {
                    entry: life::Entry {
                        at: now,
                        activity: "series".into(),
                        subject: String::new(),
                        minutes: *minutes,
                        note: "Сеанс в игровом кинотеатре".into(),
                        change: 0.,
                    },
                    skill: None,
                    strain: 0.,
                    social: 0.,
                },
            );
        }
        Action::Confirm { .. } => {
            c.pending.remove(&who);
            let movie = c.titles.get_mut(&rc.link.title_id).unwrap();
            movie.positions.insert(who, rc.position);
            if rc.completed {
                movie.completed_on.insert(who, rc.link);
            }
            if rc.amount_minor > 0 {
                movie.paid_months.insert(now.next_monthly(1, 0));
                w.residents.get_mut(&who).unwrap().cash_minor -= rc.amount_minor;
                let author = w.residents.get_mut(&rc.author).unwrap();
                author.cash_minor += rc.amount_minor;
                author.life.peak_cash = author.life.peak_cash.max(author.cash_minor);
                author
                    .works
                    .iter_mut()
                    .find(|x| x.id == rc.work_id)
                    .unwrap()
                    .income_minor += rc.amount_minor;
            }
        }
        Action::Cancel { .. } => {
            c.pending.remove(&who);
        }
        Action::Review { link, stars, text } => {
            c.titles
                .get_mut(&link.title_id)
                .unwrap()
                .reviews
                .insert(who, (*stars, text.clone(), *link));
        }
        Action::RemoveReview { title_id } => {
            c.titles.get_mut(title_id).unwrap().reviews.remove(&who);
        }
    }
}
