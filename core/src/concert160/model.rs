//! Concerts use the game's residents, minor units, world minutes and resolved actions.
//! The reserve is money already removed from wallets, never an independently spendable currency.
use crate::{
    events::Event,
    model::{Activity, Delta, Primitive, ResolvedAction, Stat, WorkSchedule},
    time::SimTime,
    world::{Resident, World},
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
pub type Fx = Vec<(u32, Delta)>;

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub enum Service {
    Eventbrite,
    Ticketmaster,
}
#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Enable,
    Disable,
    Publish {
        service: Service,
        title: String,
        venue: String,
        artist: u32,
        start: i64,
        minutes: i64,
        capacity: u16,
        price_minor: i64,
        work: Option<u32>,
    },
    ConfirmSet {
        concert: u32,
    },
    Invite {
        concert: u32,
        friend: u32,
    },
    Buy {
        concert: u32,
    },
    Plan {
        concert: u32,
    },
    Return {
        concert: u32,
    },
    Postpone {
        concert: u32,
        start: i64,
    },
    Cancel {
        concert: u32,
    },
}
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Sale,
    Live,
    Finished,
    Cancelled,
}
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Seat {
    Registered,
    Planned,
    Inside,
    Attended,
    Absent,
    Returned,
}
#[derive(Debug, Serialize, Deserialize)]
pub struct Ticket {
    pub seat: Seat,
    pub version: u32,
    pub refund: i64,
}
#[derive(Debug, Serialize, Deserialize)]
pub struct Concert {
    pub service: Service,
    pub title: String,
    pub venue: String,
    pub city: String,
    pub district: String,
    pub host: u32,
    pub artist: u32,
    pub work: Option<u32>,
    pub start: i64,
    pub minutes: i64,
    pub capacity: u16,
    pub price: i64,
    pub version: u32,
    pub confirmed: bool,
    pub phase: Phase,
    pub invites: BTreeMap<u32, BTreeSet<u32>>,
    pub tickets: BTreeMap<u32, Ticket>,
    pub reserve: i64,
    pub artist_income: i64,
    pub host_income: i64,
}
#[derive(Debug, Serialize, Deserialize)]
pub struct Receipt {
    pub actor: u32,
    pub body: String,
    pub seq: i64,
}
#[derive(Default, Debug, Serialize, Deserialize)]
pub struct Board {
    pub enabled: bool,
    pub concerts: BTreeMap<u32, Concert>,
    pub receipts: BTreeMap<String, Receipt>,
}
fn txt(s: &str, n: usize) -> bool {
    !s.trim().is_empty() && s.chars().count() <= n && !s.chars().any(char::is_control)
}
fn valid_start(now: i64, s: i64, m: i64) -> bool {
    s > now && s <= now.saturating_add(366 * 1440) && s <= SimTime::from_ymd(9999, 12, 31).0 - m
}
fn resident(w: &World, id: u32) -> Result<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| r.alive)
        .ok_or_else(|| anyhow::anyhow!("Житель недоступен"))
}
fn text_delta(id: u32, n: &str) -> (u32, Delta) {
    (id, Delta::Remember { text: n.into() })
}
fn cash(f: &mut Fx, id: u32, amount: i64) {
    if amount != 0 {
        f.push((id, Delta::Cash { amount }));
    }
}
fn available(w: &World, id: u32, c: &Concert) -> Result<()> {
    let r = resident(w, id)?;
    ensure!(
        r.city == c.city
            && !r.away.as_ref().is_some_and(|(_, until)| until.0 > c.start)
            && !r.deployed
            && !r.jail_until.is_some_and(|t| t.0 > c.start),
        "Житель не в городе или недоступен"
    );
    let sched = r
        .occupation
        .as_ref()
        .map(|o| o.schedule)
        .unwrap_or_else(|| {
            if r.employer.is_some()
                || !matches!(
                    r.profession.as_deref(),
                    None | Some("unemployed" | "pensioner" | "freelancer")
                )
            {
                WorkSchedule::FullTime
            } else {
                WorkSchedule::Freelance
            }
        });
    ensure!(
        !(c.start..c.start + c.minutes).any(|m| {
            let t = SimTime(m);
            (540..540 + sched.minutes(t)).contains(&t.minute_of_day())
        }),
        "Конфликт с рабочей сменой"
    );
    ensure!(
        !w.paths
            .get(&id)
            .and_then(|p| p.booking.as_ref())
            .is_some_and(
                |b| b.when.0 < c.start + c.minutes && b.when.0.saturating_add(60) > c.start
            ),
        "Время занято личной встречей"
    );
    Ok(())
}
fn present(w: &World, id: u32, c: &Concert) -> bool {
    available(w, id, c).is_ok()
        && w.residents
            .get(&id)
            .is_some_and(|r| r.district == c.district)
}
impl Concert {
    pub fn sold(&self) -> usize {
        self.tickets
            .values()
            .filter(|t| t.seat != Seat::Returned)
            .count()
    }
    pub fn takes(&self, a: u32) -> bool {
        self.host == a
            || (self.artist == a && self.confirmed)
            || self
                .tickets
                .get(&a)
                .is_some_and(|t| matches!(t.seat, Seat::Planned | Seat::Inside))
    }
    fn refund_all(&mut self, f: &mut Fx) {
        for (&a, t) in &mut self.tickets {
            if t.seat != Seat::Returned {
                cash(f, a, self.price);
                self.reserve -= self.price;
                t.refund = self.price;
                t.seat = Seat::Returned;
            }
        }
        cash(f, self.host, self.reserve);
        self.host_income += self.reserve;
        self.reserve = 0;
        self.phase = Phase::Cancelled;
        self.confirmed = false;
    }
}
impl Board {
    fn conflict(&self, a: u32, cid: u32, start: i64, end: i64) -> bool {
        self.concerts.iter().any(|(&id, c)| {
            id != cid
                && matches!(c.phase, Phase::Sale | Phase::Live)
                && c.start < end
                && c.start + c.minutes > start
                && c.takes(a)
        })
    }
    pub fn apply(&mut self, w: &World, actor: u32, op: &Op) -> Result<Fx> {
        let me = resident(w, actor)?;
        let now = w.now.0;
        let mut fx = vec![];
        match op {
            Op::Enable => {
                ensure!(!self.enabled, "Уже включено");
                self.enabled = true;
                return Ok(fx);
            }
            Op::Disable => {
                ensure!(self.enabled, "Уже выключено");
                ensure!(
                    !self
                        .concerts
                        .values()
                        .any(|c| matches!(c.phase, Phase::Sale | Phase::Live)),
                    "Сначала отмените или завершите концерты"
                );
                self.enabled = false;
                return Ok(fx);
            }
            _ => {}
        }
        ensure!(self.enabled, "Афиша выключена");
        if let Op::Publish {
            service,
            title,
            venue,
            artist,
            start,
            minutes,
            capacity,
            price_minor,
            work,
        } = op
        {
            ensure!(
                txt(title, 100)
                    && txt(venue, 80)
                    && (5..=240).contains(minutes)
                    && valid_start(now, *start, *minutes)
                    && (1..=512).contains(capacity)
                    && (0..=100_000_000).contains(price_minor),
                "Недопустимые условия"
            );
            ensure!(
                self.concerts.len() < 1024 && *artist != actor,
                "Проверьте организатора и исполнителя"
            );
            let artist_r = resident(w, *artist)?;
            if let Some(id) = work {
                ensure!(
                    artist_r.works.iter().any(|a| a.id == *id
                        && a.published.is_some()
                        && matches!(a.kind.as_str(), "song" | "album")),
                    "Нет изданной песни или альбома исполнителя"
                );
            }
            let c = Concert {
                service: *service,
                title: title.trim().into(),
                venue: venue.trim().into(),
                city: me.city.clone(),
                district: me.district.clone(),
                host: actor,
                artist: *artist,
                work: *work,
                start: *start,
                minutes: *minutes,
                capacity: *capacity,
                price: *price_minor,
                version: 1,
                confirmed: false,
                phase: Phase::Sale,
                invites: Default::default(),
                tickets: Default::default(),
                reserve: 0,
                artist_income: 0,
                host_income: 0,
            };
            available(w, actor, &c)?;
            ensure!(
                !self.conflict(actor, 0, c.start, c.start + c.minutes)
                    && !self.concerts.values().any(|p| matches!(
                        p.phase,
                        Phase::Sale | Phase::Live
                    ) && p.city == c.city
                        && p.district == c.district
                        && p.start < c.start + c.minutes
                        && c.start < p.start + p.minutes),
                "Организатор или площадка заняты"
            );
            self.concerts.insert(self.concerts.len() as u32 + 1, c);
            return Ok(fx);
        }
        let id = match op {
            Op::ConfirmSet { concert }
            | Op::Invite { concert, .. }
            | Op::Buy { concert }
            | Op::Plan { concert }
            | Op::Return { concert }
            | Op::Postpone { concert, .. }
            | Op::Cancel { concert } => *concert,
            _ => unreachable!(),
        };
        let c = self
            .concerts
            .get(&id)
            .ok_or_else(|| anyhow::anyhow!("Концерт не найден"))?;
        ensure!(c.phase == Phase::Sale && now < c.start, "Продажи закрыты");
        if matches!(op, Op::ConfirmSet { .. } | Op::Plan { .. }) {
            available(w, actor, c)?;
            ensure!(
                !self.conflict(actor, id, c.start, c.start + c.minutes),
                "Время занято другим концертом"
            );
        }
        if let Op::Postpone { start, .. } = op {
            ensure!(
                actor == c.host && *start > c.start && valid_start(now, *start, c.minutes),
                "Недопустимый перенос"
            );
            ensure!(
                !self.conflict(actor, id, *start, *start + c.minutes)
                    && !self.concerts.iter().any(|(&i, p)| i != id
                        && matches!(p.phase, Phase::Sale | Phase::Live)
                        && p.city == c.city
                        && p.district == c.district
                        && p.start < *start + c.minutes
                        && *start < p.start + p.minutes),
                "Новое время занято"
            );
        }
        let c = self.concerts.get_mut(&id).unwrap();
        match op {
            Op::ConfirmSet { .. } => {
                ensure!(
                    actor == c.artist && !c.confirmed,
                    "Нет неподтверждённого выступления"
                );
                c.confirmed = true
            }
            Op::Invite { friend, .. } => {
                resident(w, *friend)?;
                ensure!(
                    actor != *friend
                        && (actor == c.host
                            || c.tickets
                                .get(&actor)
                                .is_some_and(|t| t.seat != Seat::Returned)),
                    "Приглашать может организатор или владелец билета"
                );
                let from = c.invites.entry(*friend).or_default();
                ensure!(from.insert(actor), "Уже приглашён");
            }
            Op::Buy { .. } => {
                ensure!(
                    actor != c.host && actor != c.artist && c.confirmed,
                    "Исполнитель ещё не подтвердил концерт или билет не нужен"
                );
                ensure!(!c.tickets.contains_key(&actor), "Билет уже оформлялся");
                ensure!(c.sold() < c.capacity as usize, "Все места проданы");
                ensure!(me.cash_minor >= c.price, "Недостаточно игровых средств");
                cash(&mut fx, actor, -c.price);
                c.reserve += c.price;
                c.tickets.insert(
                    actor,
                    Ticket {
                        seat: Seat::Registered,
                        version: c.version,
                        refund: 0,
                    },
                );
            }
            Op::Plan { .. } => {
                let t = c
                    .tickets
                    .get_mut(&actor)
                    .ok_or_else(|| anyhow::anyhow!("Нужен билет"))?;
                ensure!(
                    c.confirmed && t.seat == Seat::Registered,
                    "Нужен действующий билет и подтверждённый концерт"
                );
                t.seat = Seat::Planned;
            }
            Op::Return { .. } => {
                let t = c
                    .tickets
                    .get_mut(&actor)
                    .ok_or_else(|| anyhow::anyhow!("Нет билета"))?;
                ensure!(
                    matches!(t.seat, Seat::Registered | Seat::Planned),
                    "Возврат уже выполнен"
                );
                let amount = if t.version < c.version {
                    c.price
                } else {
                    c.price * 80 / 100
                };
                cash(&mut fx, actor, amount);
                t.refund = amount;
                t.seat = Seat::Returned;
                c.reserve -= amount;
            }
            Op::Postpone { start, .. } => {
                c.start = *start;
                available(w, actor, c)?;
                c.version += 1;
                c.confirmed = false;
                for t in c.tickets.values_mut() {
                    if t.seat == Seat::Planned {
                        t.seat = Seat::Registered
                    }
                }
            }
            Op::Cancel { .. } => {
                ensure!(actor == c.host, "Только организатор");
                c.refund_all(&mut fx)
            }
            _ => unreachable!(),
        };
        Ok(fx)
    }
    pub fn next(&self) -> Option<i64> {
        self.enabled
            .then(|| {
                self.concerts
                    .values()
                    .filter_map(|c| match c.phase {
                        Phase::Sale => Some(c.start),
                        Phase::Live => Some(c.start + c.minutes),
                        _ => None,
                    })
                    .min()
            })
            .flatten()
    }
    pub fn busy_until(&self, id: u32, at: i64) -> Option<i64> {
        self.concerts
            .values()
            .find(|c| {
                c.phase == Phase::Live
                    && c.start <= at
                    && at < c.start + c.minutes
                    && (c.host == id
                        || c.artist == id
                        || c.tickets.get(&id).is_some_and(|t| t.seat == Seat::Inside))
            })
            .map(|c| c.start + c.minutes)
    }
    pub fn tick(
        &mut self,
        w: &World,
        at: i64,
        blocked: &BTreeMap<u32, Vec<(i64, i64)>>,
    ) -> Result<Vec<(i64, Event)>> {
        let mut events = vec![];
        for c in self.concerts.values_mut() {
            if c.phase == Phase::Sale && c.start == at {
                let mut cash_fx = vec![];
                let can_enter = |a: u32| {
                    present(w, a, c)
                        && !blocked.get(&a).is_some_and(|xs| {
                            xs.iter()
                                .any(|&(start, end)| start < c.start + c.minutes && end > c.start)
                        })
                };
                if !c.confirmed || !can_enter(c.host) || !can_enter(c.artist) {
                    c.refund_all(&mut cash_fx);
                    events.push((
                        at,
                        Event::Effects {
                            id: c.host,
                            cause: "Концерт отменён".into(),
                            effects: cash_fx,
                        },
                    ));
                    continue;
                }
                let arrived: BTreeSet<_> = c
                    .tickets
                    .iter()
                    .filter_map(|(&a, t)| (t.seat == Seat::Planned && can_enter(a)).then_some(a))
                    .collect();
                for (&a, t) in &mut c.tickets {
                    t.seat = match t.seat {
                        Seat::Returned => Seat::Returned,
                        _ if arrived.contains(&a) => Seat::Inside,
                        _ => Seat::Absent,
                    };
                }
                c.phase = Phase::Live;
            }
            if c.phase == Phase::Live && c.start + c.minutes == at {
                let mut fx = vec![];
                let artist_share = c.reserve / 2;
                let host_share = c.reserve - artist_share;
                cash(&mut fx, c.artist, artist_share);
                cash(&mut fx, c.host, host_share);
                c.artist_income += artist_share;
                c.host_income += host_share;
                c.reserve = 0;
                let mut people = BTreeSet::from([c.host, c.artist]);
                for (&a, t) in &mut c.tickets {
                    if t.seat == Seat::Inside {
                        people.insert(a);
                        t.seat = Seat::Attended
                    }
                }
                for &a in &people {
                    let mut action = ResolvedAction::new(Primitive::SpendTime {
                        activity: Activity::Socialize,
                        minutes: c.minutes,
                    });
                    action.ok = true;
                    action.minutes = c.minutes;
                    action.note = if a == c.artist {
                        "Сыгран концерт"
                    } else if a == c.host {
                        "Проведён концерт"
                    } else {
                        "Посещён концерт"
                    }
                    .into();
                    action.effects.push((
                        a,
                        Delta::Stat {
                            stat: if a == c.artist {
                                Stat::Skill
                            } else {
                                Stat::Mood
                            },
                            d: 0.5,
                        },
                    ));
                    if let Some(inv) = c.invites.get(&a) {
                        for &friend in inv.intersection(&people) {
                            action.effects.push((
                                a,
                                Delta::Relation {
                                    with: friend,
                                    d: 0.02,
                                },
                            ));
                            action
                                .effects
                                .push((friend, Delta::Relation { with: a, d: 0.02 }));
                        }
                    }
                    events.push((
                        c.start,
                        Event::ActionResolved {
                            id: a,
                            intent: "Концерт".into(),
                            actions: vec![action],
                        },
                    ));
                }
                fx.push(text_delta(c.artist, "Завершено выступление"));
                events.push((
                    at,
                    Event::Effects {
                        id: c.host,
                        cause: "Расчёт концерта".into(),
                        effects: fx,
                    },
                ));
                c.phase = Phase::Finished;
            }
        }
        Ok(events)
    }
}
