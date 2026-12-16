//! One time-limited change per Desktop fork. The ordered event stream is authoritative.
//! 'meta' holds a checked index for the worlds menu, never a second source of prices.
use crate::{
    events::Event,
    pack::{Pack, Route},
    sim::Sim,
    time::SimTime,
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::borrow::Cow;

pub const KEY: &str = "world_transit";

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Terms {
    pub city: String,
    pub percent: i32,
    pub days: i64,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(tag = "action", rename_all = "snake_case", deny_unknown_fields)]
pub enum Change {
    Start { terms: Terms },
    Cancel,
    Expire,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct State {
    format: u8,
    terms: Terms,
    start: SimTime,
    #[serde(default)]
    stopped: Option<SimTime>,
}

impl State {
    pub fn active(&self) -> bool {
        self.stopped.is_none()
    }

    pub fn deadline(&self) -> SimTime {
        self.start.plus_days(self.terms.days)
    }

    fn applies(&self, road: &Route, at: SimTime) -> bool {
        self.start <= at
            && at < self.stopped.unwrap_or_else(|| self.deadline())
            && (self.terms.city == road.from || self.terms.city == road.to)
    }
}

fn bounds(start: SimTime, terms: &Terms) -> Result<()> {
    ensure!(
        (1..=90).contains(&terms.days)
            && (0..=SimTime::from_ymd(9999, 12, 31).0).contains(&start.0)
            && start.plus_days(terms.days) <= SimTime::from_ymd(9999, 12, 31),
        "Срок действия: 1–90 суток в пределах календаря"
    );
    ensure!(
        (-80..=300).contains(&terms.percent) && terms.percent != 0,
        "Изменение: от −80 до +300%, кроме нуля"
    );
    Ok(())
}

pub fn decode(text: &str) -> Result<State> {
    let s: State = serde_json::from_str(text)
        .context("Повреждён или не поддерживается формат ветки с маршрутами")?;
    ensure!(
        s.format == 1,
        "Не поддерживается формат маршрутов v{}",
        s.format
    );
    bounds(s.start, &s.terms)?;
    ensure!(
        s.stopped.is_none_or(|t| s.start <= t && t <= s.deadline()),
        "Неверная дата отмены"
    );
    Ok(s)
}

impl Pack {
    /// Route lookup with the same first-match semantics as R6. Never compound prices.
    /// A turn can resolve a later intent beyond the expiry minute even before the
    /// simulation clock reaches it: price by the actual intent time, not chunk start.
    pub fn route_at(&self, a: &str, b: &str, at: SimTime) -> Option<Cow<'_, Route>> {
        let base = self.route(a, b)?;
        let Some(s) = self.transit.as_ref().filter(|s| s.applies(base, at)) else {
            return Some(Cow::Borrowed(base));
        };
        let mut road = base.clone();
        let factor = f64::from(100 + s.terms.percent) / 100.;
        road.hours *= factor;
        road.price_uah_2019 *= factor;
        Some(Cow::Owned(road))
    }

    pub(crate) fn transition(&self, at: SimTime, change: &Change) -> Result<State> {
        if let Change::Start { terms } = change {
            ensure!(
                self.transit.is_none(),
                "Эта ветка уже содержит историю маршрутов"
            );
            bounds(at, terms)?;
            ensure!(
                self.city(&terms.city).is_some()
                    && self
                        .migration
                        .routes
                        .iter()
                        .any(|r| r.from == terms.city || r.to == terms.city),
                "Нет прямых маршрутов для выбранного города"
            );
            return Ok(State {
                format: 1,
                terms: terms.clone(),
                start: at,
                stopped: None,
            });
        }
        let mut next = self
            .transit
            .clone()
            .context("Нет начала изменения маршрутов")?;
        let deadline = next.deadline();
        ensure!(
            next.active()
                && at >= next.start
                && match change {
                    Change::Cancel => at < deadline,
                    Change::Expire => at == deadline,
                    _ => false,
                },
            "Неверная граница действия маршрутов"
        );
        next.stopped = Some(at);
        Ok(next)
    }
}

pub(crate) fn offline_seed(request: &crate::mind::ReflectRequest) -> u64 {
    let mut original = None;
    for (i, dest) in request.view.destinations.iter().enumerate() {
        if let Some(summary) = &dest.pre_transit_summary {
            let req = original.get_or_insert_with(|| request.clone());
            req.view.destinations[i].summary.clone_from(summary);
        }
    }
    let bytes = serde_json::to_vec(original.as_ref().unwrap_or(request)).unwrap();
    crate::rng::fnv1a(&bytes)
}

impl Sim {
    pub fn transit(&self) -> Option<&State> {
        self.pack.transit.as_ref()
    }

    pub(crate) fn check_transit(&self, index: Option<State>) -> Result<()> {
        ensure!(
            self.pack.transit == index
                && index
                    .as_ref()
                    .is_none_or(|s| !s.active() || self.world.now < s.deadline()),
            "Журнал маршрутов не совпадает с сохранением или временем игры"
        );
        Ok(())
    }

    // A second client may hold an earlier projection. Check the durable clock and
    // law in the SAME SQLite transaction as a stop/start or the next run segment.
    pub(crate) fn check_transit_writer(&self) -> Result<()> {
        let saved = self.store.meta_get(KEY)?.map(|v| decode(&v)).transpose()?;
        let now = self
            .store
            .meta_get("now")?
            .and_then(|v| v.parse::<i64>().ok());
        ensure!(
            self.transit() == saved.as_ref() && now == Some(self.world.now.0),
            "Ветка изменилась в другом окне. Заново откройте мир."
        );
        Ok(())
    }

    // Attach only while constructing a new, unpublished copy (never to the source).
    pub fn start_transit(&mut self, terms: Terms) -> Result<()> {
        ensure!(
            self.store.meta_get("studio")?.as_deref() != Some("pending"),
            "Сначала подтвердите состав жителей"
        );
        self.write_transit(self.world.now, Change::Start { terms }, false)
    }

    pub fn cancel_transit(&mut self) -> Result<()> {
        let law = self.transit().context("Это обычный мир")?;
        if law.stopped.is_some_and(|t| t < law.deadline()) {
            return Ok(()); // Safe to retry a lost response. Never write a second cancellation.
        }
        self.write_transit(self.world.now, Change::Cancel, false)
    }

    pub(crate) fn expire_transit(&mut self, until: SimTime) -> Result<()> {
        if let Some(s) = self
            .transit()
            .filter(|s| s.active() && until >= s.deadline())
        {
            self.write_transit(s.deadline(), Change::Expire, true)?;
            self.stats.events += 1;
        }
        Ok(())
    }

    // A scheduled expiry belongs to the current simulation transaction; standalone
    // changes own their transaction. Publish the in-memory projection only on success.
    fn write_transit(&mut self, at: SimTime, change: Change, in_run: bool) -> Result<()> {
        let next = self.pack.transition(at, &change)?;
        if !in_run {
            self.store.begin()?;
        }
        let result: Result<()> = (|| {
            if !in_run {
                self.check_transit_writer()?;
            }
            self.store.append(at, &Event::TransitV1 { change })?;
            self.store.meta_set(KEY, &serde_json::to_string(&next)?)?;
            if !in_run {
                self.store.commit()?;
            }
            Ok(())
        })();
        if let Err(e) = result {
            if !in_run {
                self.store.rollback()?;
            }
            return Err(e);
        }
        self.pack.transit = Some(next);
        Ok(())
    }
}
