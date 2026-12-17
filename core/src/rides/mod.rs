//! Owner-only experiment: fictional rides on the existing R6 journal and clock.
//! The host selects actors. Commands are data; arrival can only come from the scheduler.

use crate::{
    events::Event,
    model::Delta,
    pack::Pack,
    sim::Sim,
    time::SimTime,
    world::{Resident, World},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

mod commit;
pub use commit::Receipt;
pub(crate) use commit::file_key;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Platform {
    Uber,
    Bolt,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Route {
    pub service: u32,
    pub from: String,
    pub to: String,
    pub deadline: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Quote {
    pub route: Route,
    pub platform: Platform,
    pub city: String,
    pub passenger: u32,
    pub driver: u32,
    pub start: i64,
    pub pickup: i64,
    pub arrival: i64,
    pub traffic_minutes: i64,
    pub meeting_at_risk: Option<i64>,
    pub currency: String,
    pub amount_minor: i64,
    pub fee_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    /// The local company owner opts in. The same service ID cannot silently change platform.
    Open {
        service: u32,
        platform: Platform,
    },
    Duty {
        service: u32,
        district: String,
        until: i64,
    },
    Leave,
    Book {
        quote: Quote,
        max_minor: i64,
    },
    Cancel {
        ride: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Stamp {
    pub world_id: String,
    pub expected_revision: i64,
    pub now_minute: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub stamp: Stamp,
    pub request_id: String,
    pub actor: u32,
    pub action: Action,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Paid,
    Unpaid,
    Interrupted,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Arrival {
    pub ride: i64,
    pub outcome: Outcome,
    pub late_minutes: Option<i64>,
    pub amount_minor: i64,
    pub fee_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Entry {
    Request { command: Command },
    Arrival { result: Arrival },
}

#[derive(Clone, Debug, Serialize)]
struct Duty {
    service: u32,
    district: String,
    until: i64,
}

/// A district-level observation, not a home address or a permanent move.
/// The first pickup and the start of a shift are declared by the owner.
#[derive(Clone, Debug, Serialize)]
pub struct Stop {
    pub source_seq: i64,
    pub at_minute: i64,
    pub city: String,
    pub district: String,
}

/// Active projection, not another log. Completed requests keep a key → event reference only.
#[derive(Clone, Debug, Default, Serialize)]
pub struct Index {
    pub(crate) revision: i64,
    services: BTreeMap<u32, Platform>,
    drivers: BTreeMap<u32, Duty>,
    stops: BTreeMap<u32, Stop>,
    pending: BTreeMap<i64, Quote>,
    slots: BTreeMap<u32, i64>,
    participants: std::collections::BTreeSet<u32>,
    #[serde(skip)]
    seen: BTreeMap<(String, String), i64>,
    #[serde(skip)]
    occupied_until: BTreeMap<u32, i64>,
    last_command: i64,
}

impl Index {
    pub fn revision(&self) -> i64 {
        self.revision
    }

    pub fn pending(&self) -> impl Iterator<Item = (i64, &Quote)> {
        self.pending.iter().map(|(&id, q)| (id, q))
    }

    /// Host only. Past observation, not a claim that the person is still there.
    pub fn last_stop(&self, id: u32) -> Option<&Stop> {
        self.stops.get(&id)
    }

    fn reachable(&self, id: u32, t: SimTime, city: &str, district: &str) -> Result<()> {
        if let Some(last) = self.last_stop(id)
            && last.city == city
            && last.district != district
        {
            // No instant re-dispatch from another district, including Leave + Duty.
            let minutes = if rush(SimTime(last.at_minute)) {
                40
            } else {
                24
            };
            ensure!(
                t.0 - last.at_minute >= minutes,
                "Недостаточно времени для смены района"
            );
        }
        Ok(())
    }

    pub(crate) fn participated(&self, id: u32) -> bool {
        self.participants.contains(&id)
    }

    pub fn busy(&self, id: u32, t: SimTime) -> bool {
        self.slots
            .get(&id)
            .and_then(|k| self.pending.get(k))
            .is_some_and(|q| q.start <= t.0 && t.0 < q.arrival)
    }

    pub(crate) fn digest(&self, original: u64) -> u64 {
        if self.seen.is_empty() {
            return original;
        }
        crate::rng::mix(
            original,
            crate::rng::fnv1a(&serde_json::to_vec(self).expect("ride projection")),
        )
    }

    fn occupy(&mut self, id: u32, end: i64) {
        let old = self.occupied_until.entry(id).or_default();
        *old = (*old).max(end);
    }

    pub(crate) fn observe(&mut self, t: SimTime, ev: &Event) {
        self.revision += 1;
        match ev {
            Event::ActionResolved { id, actions, .. } => {
                // A weekly plan can emit future actions before 'now'. Do not disclose them.
                let mut end = t.0;
                for action in actions {
                    end = end.saturating_add(action.minutes.max(0));
                    // A successful in-person visit occupies the other participant too.
                    // A no-show applies effects only to the traveller.
                    if let crate::model::Primitive::Meet { who, .. } = &action.primitive
                        && action.ok
                        && action.effects.iter().any(|(id, _)| id == who)
                    {
                        self.occupy(*who, end);
                    }
                }
                if end > t.0 {
                    self.occupy(*id, end);
                }
            }
            Event::Effects { effects, .. } => {
                for (id, d) in effects {
                    if let Delta::Life { record } = d
                        && matches!(
                            record.as_ref(),
                            crate::life::Change::Calendar { attended: true, .. }
                        )
                    {
                        self.occupy(*id, t.0.saturating_add(90));
                    }
                }
            }
            _ => {}
        }
    }

    fn release(&mut self, ride: i64) -> Quote {
        let q = self.pending.remove(&ride).expect("validated ride");
        self.slots.remove(&q.passenger);
        self.slots.remove(&q.driver);
        q
    }

    pub(crate) fn check_clock(&self, t: SimTime) -> Result<()> {
        ensure!(self.last_command <= t.0, "Календарь отстаёт от поездок");
        ensure!(
            self.pending.values().all(|q| q.arrival > t.0),
            "Не завершена поездка в журнале"
        );
        Ok(())
    }
}

fn present(r: &Resident, t: SimTime) -> bool {
    r.alive
        && !r.real
        && r.age(t) >= 18
        && !r.deployed
        && r.away_now(t).is_none()
        && r.jail_until.is_none_or(|until| until <= t)
}

fn free(w: &World, r: &Resident, t: SimTime, end: i64) -> bool {
    if !present(r, t)
        || w.rides.slots.contains_key(&r.id)
        || w.rides
            .occupied_until
            .get(&r.id)
            .is_some_and(|until| *until > t.0)
    {
        return false;
    }
    // Same weekday approximation as #95: if a job has no precise time, anchor at 09:00.
    let start = t.minute_of_day();
    let stop = start + (end - t.0);
    let work = r.occupation.as_ref().map_or_else(
        || {
            if t.weekday() < 5 && r.profession.is_some() {
                480
            } else {
                0
            }
        },
        |job| job.schedule.minutes(t),
    );
    let study = if r.studying.is_some() && t.weekday() < 5 {
        150
    } else {
        0
    };
    start >= 7 * 60
        && stop <= 22 * 60
        && (work + study == 0 || stop <= 540 || start >= 540 + work + study)
}

fn rush(t: SimTime) -> bool {
    matches!(t.minute_of_day(),420..=539|1020..=1139)
}

fn meeting(w: &World, id: u32, start: i64, end: i64) -> Option<i64> {
    w.paths
        .get(&id)?
        .booking
        .as_ref()
        .map(|b| b.when.0)
        .filter(|m| *m >= start && *m < end)
}

fn district(pack: Option<&Pack>, city: &str, name: &str) -> Result<()> {
    // Generic R6 projections have no pack. The full Sim checks the historical
    // district catalog on both command and replay; a projection checks shape.
    ensure!(!name.trim().is_empty() && name.len() <= 255, "Нет района");
    let Some(pack) = pack else { return Ok(()) };
    ensure!(
        pack.city(city)
            .is_some_and(|c| c.country == "UA" && c.districts.iter().any(|d| d == name)),
        "Нужен известный район города из пакета UA"
    );
    Ok(())
}

fn service(w: &World, id: u32) -> Result<&crate::world::Business> {
    w.businesses
        .get(&id)
        .filter(|b| {
            b.open
                && w.residents
                    .get(&b.owner)
                    .is_some_and(|r| !r.real && r.alive)
        })
        .context("Сервис закрыт или недоступен")
}

impl Sim {
    /// Select a pickup district, never a household address. No mutation or implicit acceptance.
    pub fn ride_quote(&self, actor: u32, route: &Route) -> Result<Quote> {
        self.ride_stamp()?;
        quote(&self.world, Some(&self.pack), self.world.now, actor, route)
    }
}

fn quote(w: &World, pack: Option<&Pack>, t: SimTime, actor: u32, route: &Route) -> Result<Quote> {
    let index = &w.rides;
    let r = w.residents.get(&actor).context("Нет пассажира")?;
    let company = service(w, route.service)?;
    let platform = *index
        .services
        .get(&route.service)
        .context("Платформа не подключена")?;
    ensure!(company.city == r.city && present(r, t), "Пассажир вне зоны");
    district(pack, &r.city, &route.from)?;
    index.reachable(actor, t, &r.city, &route.from)?;
    district(pack, &r.city, &route.to)?;
    ensure!(
        (t.0..=t.0 + 1440).contains(&route.deadline),
        "Срок должен быть в ближайшие сутки"
    );
    let cross = route.from != route.to;
    let drive = if cross { 24 } else { 10 };
    let traffic = if rush(t) {
        if cross { 16 } else { 6 }
    } else {
        0
    };
    let (wait, driver) = index
        .drivers
        .iter()
        .filter_map(|(&id, d)| {
            if d.service != route.service || actor == id {
                return None;
            }
            let driver = w.residents.get(&id)?;
            let wait = if d.district == route.from { 4 } else { 12 };
            let end = t.0 + wait + drive + traffic;
            (driver.city == r.city
                && end <= d.until
                && free(w, driver, t, end)
                && meeting(w, id, t.0, end).is_none())
            .then_some((wait, id))
        })
        .min()
        .context("Нет свободного водителя на весь интервал")?;
    let pickup = t.0 + wait;
    let arrival = pickup + drive + traffic;
    ensure!(
        arrival <= SimTime::from_ymd(9999, 12, 31).0,
        "Поездка за пределами календаря"
    );
    ensure!(free(w, r, t, arrival), "Пассажир занят");
    // Fictional tariffs; waiting is not a meter. Fee is included, rounded to nearest kopiyka.
    let (base, rate, percent) = match platform {
        Platform::Uber => (4200, 340, 18),
        Platform::Bolt => (3750, 310, 14),
    };
    let amount_minor = base + drive * rate + traffic * 75;
    Ok(Quote {
        route: route.clone(),
        platform,
        city: r.city.clone(),
        passenger: actor,
        driver,
        start: t.0,
        pickup,
        arrival,
        traffic_minutes: traffic,
        meeting_at_risk: meeting(w, actor, t.0, arrival),
        currency: "UAH".into(),
        amount_minor,
        fee_minor: (amount_minor * percent + 50) / 100,
    })
}

fn key(c: &Command) -> (String, String) {
    (c.stamp.world_id.clone(), c.request_id.clone())
}

pub(crate) fn validate(
    w: &World,
    pack: Option<&Pack>,
    t: SimTime,
    seq: i64,
    e: &Entry,
) -> Result<()> {
    ensure!(
        t >= w.start && t <= SimTime::from_ymd(9999, 12, 31),
        "Недопустимый момент поездки"
    );
    let x = &w.rides;
    ensure!(
        x.revision + 1 == seq && t.0 >= x.last_command,
        "Нарушен порядок поездок"
    );
    let Entry::Request { command: c } = e else {
        let Entry::Arrival { result } = e else {
            unreachable!()
        };
        ensure!(
            Some(result.clone()) == arrival(w, t, result.ride)?,
            "Ошибочная квитанция поездки"
        );
        return Ok(());
    };
    x.check_clock(t)?;
    ensure!(
        c.stamp.now_minute == t.0 && c.stamp.expected_revision == seq - 1,
        "Устаревший ответ, обновите мир"
    );
    ensure!(
        c.stamp.world_id.len() == 16
            && c.stamp.world_id.bytes().all(|b| b.is_ascii_hexdigit())
            && (1..=80).contains(&c.request_id.len())
            && c.request_id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b)),
        "Неверный ключ запроса"
    );
    ensure!(!x.seen.contains_key(&key(c)), "Повтор ключа в журнале");
    let actor = c.actor;
    let r = w.residents.get(&actor).context("Нет участника")?;
    match &c.action {
        Action::Open { service: id, .. } => {
            let b = service(w, *id)?;
            ensure!(
                b.owner == actor
                    && present(r, t)
                    && b.city == r.city
                    && !x.services.contains_key(id),
                "Открыть сервис может местный владелец один раз"
            );
            ensure!(
                pack.is_none_or(|p| p.world.currency == "UAH"
                    && p.city(&b.city).is_some_and(|city| city.country == "UA")),
                "Нужна расчётная зона UAH"
            );
        }
        Action::Duty {
            service: id,
            district: area,
            until,
        } => {
            let b = service(w, *id)?;
            ensure!(
                x.services.contains_key(id)
                    && b.city == r.city
                    && *until > t.0
                    && *until <= t.0 + 720
                    && free(w, r, t, t.0 + 1),
                "Недоступная смена"
            );
            district(pack, &r.city, area)?;
            x.reachable(actor, t, &r.city, area)?;
        }
        Action::Leave => {
            ensure!(
                x.drivers.contains_key(&actor) && !x.slots.contains_key(&actor),
                "Нет смены или уже есть поездка"
            );
        }
        Action::Book {
            quote: q,
            max_minor,
        } => {
            ensure!(
                q == &quote(w, pack, t, actor, &q.route)?,
                "Изменились условия, повторите поиск"
            );
            ensure!(q.amount_minor <= *max_minor, "Дороже лимита");
            ensure!(r.cash_minor >= q.amount_minor, "Недостаточно средств");
        }
        Action::Cancel { ride } => {
            let q = x.pending.get(ride).context("Нет активной поездки")?;
            ensure!(actor == q.passenger || actor == q.driver, "Чужая заявка");
            ensure!(t.0 < q.pickup, "Машина уже подана");
        }
    }
    Ok(())
}

/// Generated only from a due task. The same calculation is required on replay.
/// No hold/debit at booking. An insolvent passenger does not create a fictitious sale.
pub(crate) fn arrival(w: &World, t: SimTime, ride: i64) -> Result<Option<Arrival>> {
    let Some(q) = w.rides.pending.get(&ride) else {
        return Ok(None);
    }; // cancelled task
    ensure!(t.0 == q.arrival, "Не наступило время прибытия");
    let driver = &w.residents[&q.driver];
    let rider = &w.residents[&q.passenger];
    let firm = &w.businesses[&q.route.service];
    let outcome = if [driver, rider]
        .iter()
        .any(|r| !present(r, t) || r.city != q.city)
        || service(w, q.route.service).is_err()
        || firm.city != q.city
    {
        Outcome::Interrupted
    } else if rider.cash_minor < q.amount_minor
        || driver
            .cash_minor
            .checked_add(q.amount_minor - q.fee_minor)
            .is_none()
        || firm.cash_minor.checked_add(q.fee_minor).is_none()
    {
        Outcome::Unpaid
    } else {
        Outcome::Paid
    };
    let paid = outcome == Outcome::Paid;
    Ok(Some(Arrival {
        ride,
        outcome,
        late_minutes: (outcome != Outcome::Interrupted).then_some((t.0 - q.route.deadline).max(0)),
        amount_minor: if paid { q.amount_minor } else { 0 },
        fee_minor: if paid { q.fee_minor } else { 0 },
    }))
}

pub(crate) fn apply(w: &mut World, t: SimTime, e: &Entry) {
    let x = &mut w.rides;
    x.last_command = t.0;
    match e {
        Entry::Request { command: c } => {
            let actor = c.actor;
            x.seen.insert(key(c), x.revision);
            match &c.action {
                Action::Open { service, platform } => {
                    x.services.insert(*service, *platform);
                }
                Action::Duty {
                    service,
                    district,
                    until,
                } => {
                    x.stops.insert(
                        actor,
                        Stop {
                            source_seq: x.revision,
                            at_minute: t.0,
                            city: w.residents[&actor].city.clone(),
                            district: district.clone(),
                        },
                    );
                    x.drivers.insert(
                        actor,
                        Duty {
                            service: *service,
                            district: district.clone(),
                            until: *until,
                        },
                    );
                }
                Action::Leave => {
                    x.drivers.remove(&actor);
                }
                Action::Book { quote: q, .. } => {
                    x.stops.insert(
                        actor,
                        Stop {
                            source_seq: x.revision,
                            at_minute: t.0,
                            city: q.city.clone(),
                            district: q.route.from.clone(),
                        },
                    );
                    x.pending.insert(x.revision, q.clone());
                    for id in [q.passenger, q.driver] {
                        x.slots.insert(id, x.revision);
                        x.participants.insert(id);
                    }
                }
                Action::Cancel { ride } => {
                    x.release(*ride);
                }
            }
        }
        Entry::Arrival { result: a } => {
            let q = x.release(a.ride);
            if a.outcome != Outcome::Interrupted {
                for id in [q.passenger, q.driver] {
                    x.stops.insert(
                        id,
                        Stop {
                            source_seq: x.revision,
                            at_minute: t.0,
                            city: q.city.clone(),
                            district: q.route.to.clone(),
                        },
                    );
                    if let Some(d) = x.drivers.get_mut(&id) {
                        d.district = q.route.to.clone();
                    }
                }
            }
            if a.outcome == Outcome::Paid {
                w.residents.get_mut(&q.passenger).unwrap().cash_minor -= a.amount_minor;
                let driver = w.residents.get_mut(&q.driver).unwrap();
                driver.cash_minor += a.amount_minor - a.fee_minor;
                driver.life.peak_cash = driver.life.peak_cash.max(driver.cash_minor);
                w.businesses.get_mut(&q.route.service).unwrap().cash_minor += a.fee_minor;
            }
        }
    }
}
