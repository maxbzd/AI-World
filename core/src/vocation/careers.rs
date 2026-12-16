//! Optional, offline commissions. Unlike Society's unsecured interview, these
//! reserve a client's cash up front. Never parse an untrusted brief as an order.
use super::*;
use crate::{events::Event, store::Store};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub const UNPAID: &str = "публикует без заработка";
pub const SWITCH: &str = "Перейти на творческие заказы";
const KEEP_JOB: &str = "сохранить основную работу";
const DEADLINE: i64 = 21;
const BUFFER: i64 = 200_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Mode {
    Off,
    One,
    Two,
}

pub(crate) fn mode(store: &Store) -> Result<Mode> {
    Ok(
        match store
            .meta_get("vocation.careers")?
            .or_else(|| std::env::var("AIWORLD_CAREERS").ok())
            .as_deref()
        {
            Some("one") => Mode::One,
            Some("two") => Mode::Two,
            _ => Mode::Off,
        },
    )
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Terms {
    pub client: ResidentId,
    pub worker: ResidentId,
    pub field: String,
    pub sample: SimTime,
    pub request: String,
    pub fee: i64,
    pub target: u8,
    pub on_site: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub enum Step {
    Offer { terms: Terms },
    Agree,
    Deliver { quality: u8 },
    Accept,
    Cancel { reason: String },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Record {
    pub order: u64,
    pub step: Step,
    pub movement: Option<(ResidentId, i64)>,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub enum Stage {
    Offered,
    Working,
    Delivered(u8),
}

#[derive(Clone, Debug, Serialize)]
pub struct Order {
    pub terms: Terms,
    pub at: SimTime,
    pub stage: Stage,
}

impl Order {
    fn due(&self) -> SimTime {
        self.at.plus_days(DEADLINE)
    }
    fn includes(&self, id: ResidentId) -> bool {
        self.terms.client == id || self.terms.worker == id
    }
}

#[derive(Clone, Debug, Serialize)]
struct Payment {
    field: String,
    at: SimTime,
    client: ResidentId,
    fee: i64,
}

/// Small projection. Receipts and reasons for closed orders stay in the event log.
/// Only active reservations, totals and a bounded set of recent payments are indexed.
#[derive(Default, Clone, Debug, Serialize)]
pub struct Book {
    last: u64,
    pub active: BTreeMap<u64, Order>,
    pub earned: BTreeMap<ResidentId, i64>,
    recent: BTreeMap<ResidentId, Vec<Payment>>,
    used: BTreeMap<ResidentId, SimTime>,
    requested: BTreeMap<ResidentId, SimTime>,
}

impl Book {
    pub(crate) fn empty(&self) -> bool {
        self.last == 0
    }
    fn busy(&self, id: ResidentId) -> bool {
        self.active.values().any(|o| o.includes(id))
    }
    pub(super) fn working(&self, id: ResidentId) -> usize {
        self.active
            .values()
            .filter(|o| o.terms.worker == id && o.stage != Stage::Offered)
            .count()
    }
    // Money is derived once from the recorded agreement. A stale step, wrong
    // party, premature acceptance or second close cannot produce a wallet change.
    pub(crate) fn apply(
        &mut self,
        t: SimTime,
        actor: ResidentId,
        record: &Record,
        people: &BTreeMap<ResidentId, Resident>,
    ) -> Option<(ResidentId, i64)> {
        let id = record.order;
        let terms = match &record.step {
            Step::Offer { terms } => terms,
            _ => &self.active.get(&id)?.terms,
        };
        if record.movement != movement(&record.step, terms) {
            return None;
        }
        if let Step::Offer { terms: f } = &record.step {
            if self.last.checked_add(1) != Some(id)
                || f.client != actor
                || f.client == f.worker
                || !people.contains_key(&f.worker)
                || !(1..=100_000).contains(&f.fee)
                || people.get(&actor)?.cash_minor < f.fee
                || f.sample >= t
                || f.target > 100
                || self.busy(f.worker)
                || self.busy(actor)
                || self.used.get(&f.worker).is_some_and(|s| *s >= f.sample)
            {
                return None;
            }
            self.last = id;
            self.active.insert(
                id,
                Order {
                    terms: f.clone(),
                    at: t,
                    stage: Stage::Offered,
                },
            );
            self.used.insert(f.worker, f.sample);
            self.requested.insert(actor, t);
            return Some((actor, -f.fee));
        }
        let o = self.active.get_mut(&id)?;
        let f = &o.terms;
        let live = t > o.at && t < o.due();
        match record.step {
            Step::Agree if live && actor == f.worker && o.stage == Stage::Offered => {
                o.stage = Stage::Working;
                o.at = t;
            }
            Step::Deliver { quality }
                if live && actor == f.worker && o.stage == Stage::Working && quality <= 100 =>
            {
                o.stage = Stage::Delivered(quality);
                o.at = t;
            }
            Step::Accept
                if live
                    && actor == f.client
                    && matches!(o.stage,Stage::Delivered(q) if q>=f.target) =>
            {
                let due = (f.worker, f.fee);
                *self.earned.entry(f.worker).or_default() += f.fee;
                let receipts = self.recent.entry(f.worker).or_default();
                if receipts.len() == 8 {
                    receipts.remove(0);
                }
                receipts.push(Payment {
                    at: t,
                    client: f.client,
                    fee: f.fee,
                    field: f.field.clone(),
                });
                self.active.remove(&id);
                return Some(due);
            }
            Step::Cancel { .. } if o.includes(actor) => {
                let refund = (f.client, f.fee);
                self.active.remove(&id);
                return Some(refund);
            }
            _ => {}
        }
        None
    }

    // The timestamp is the actual deadline, even if the next resident acts later.
    // Deactivation returns the existing reserve; closed history is never re-priced.
    pub(crate) fn refunds(
        &self,
        mode: Mode,
        now: SimTime,
        until: SimTime,
    ) -> Vec<(SimTime, Event)> {
        let mut events = Vec::new();
        for (&order, o) in &self.active {
            let (at, why) = if mode == Mode::Off {
                // Already committed optional actions can occur after the displayed
                // clock. Never date the refund earlier than the signed reservation.
                if o.at > until {
                    continue;
                }
                (now.max(o.at), "режим выключен")
            } else if o.due() <= until {
                (o.due(), "срок истёк")
            } else {
                continue;
            };
            let f = &o.terms;
            let cause = format!("Заказ №{order}: {why}. Возврат {} ₴", f.fee / 100);
            let effects = vec![
                (
                    f.client,
                    delta(order, Step::Cancel { reason: why.into() }, f),
                ),
                (
                    f.client,
                    Delta::Remember {
                        text: cause.clone(),
                    },
                ),
                (
                    f.worker,
                    Delta::Remember {
                        text: cause.clone(),
                    },
                ),
            ];
            events.push((
                at,
                Event::Effects {
                    id: f.client,
                    cause,
                    effects,
                },
            ));
        }
        events.sort_by_key(|(at, _)| *at);
        events
    }
}

fn movement(step: &Step, f: &Terms) -> Option<(ResidentId, i64)> {
    match step {
        Step::Offer { .. } => Some((f.client, f.fee.checked_neg()?)),
        Step::Accept => Some((f.worker, f.fee)),
        Step::Cancel { .. } => Some((f.client, f.fee)),
        _ => None,
    }
}

fn delta(order: u64, step: Step, f: &Terms) -> Delta {
    let movement = movement(&step, f);
    Delta::Career {
        record: Box::new(Record {
            order,
            step,
            movement,
        }),
    }
}

/// Supported interests are facts from the card, not substrings of a job title.
pub(super) fn hobby(r: &Resident) -> Option<&'static str> {
    r.portrait
        .as_ref()?
        .daily_life
        .hobbies
        .iter()
        .find_map(|h| match h.as_str() {
            CHANNEL => Some("writing"),
            "позирование для фото" | "фотография города" => {
                Some("photo")
            }
            "игра на гитаре" => Some("music"),
            "любительский театр" => Some("acting"),
            "вокал" => Some("singing"),
            _ => None,
        })
}

fn has(r: &Resident, s: &str) -> bool {
    r.portrait
        .as_ref()
        .is_some_and(|p| p.daily_life.hobbies.iter().any(|h| h == s))
}

pub(super) fn city_photography(r: &Resident) -> bool {
    has(r, "фотография города")
}

pub fn creative(key: &str) -> bool {
    Track::for_key(key) != Track::Workshop
}

pub fn in_cohort(w: &World, r: &Resident, t: SimTime) -> bool {
    !r.real
        && r.alive
        && r.age(t) >= 18
        && (hobby(r).is_some()
            || (r.occupation.is_some() || r.profession.as_deref() == Some("journalist"))
                && creative(job_field(w, r)))
}

pub fn budget(r: &Resident, start: SimTime) -> i64 {
    minutes_left(r, start)
}

pub(crate) fn unpaid(r: &Resident) -> bool {
    habit(r, UNPAID)
}

fn eligible_party(r: &Resident, t: SimTime) -> bool {
    !r.real && r.age(t) >= 18 && life::available(r, t) && r.away_now(t).is_none()
}

fn owns_slot(w: &World, r: &Resident, t: SimTime) -> bool {
    !w.careers.busy(r.id)
        && (!w.society.has_orders(r.id) || w.society.view(w, r.id, t, false).orders.is_empty())
}

/// Demand comes from an observable activity or a specific interest. A local
/// casting is not a stock photograph; commissioned recordings can travel.
fn request(w: &World, c: &Resident, p: &Resident, key: &str, t: SimTime) -> Option<&'static str> {
    let family = c.partner.is_some() || !c.children.is_empty();
    let publishes = channel(c)
        || w.posts
            .iter()
            .rev()
            .any(|post| post.author == c.id && post.at <= t && post.at >= t.plus_days(-45));
    let club = w.groups.values().any(|g| g.members.contains(&c.id));
    match Track::for_key(key) {
        Track::Channel if publishes => Some("Заметка о районе для следующего выпуска"),
        Track::Channel if family => Some("Короткая семейная история для альбома"),
        Track::Channel if club => Some("Анонс встречи сообщества"),
        Track::Shoot
            if key == "photo" && has(p, "фотография города") && (family || publishes || club) =>
        {
            Some("Три вида района для альбома")
        }
        Track::Shoot if c.city == p.city && (has(c, "фотография города") || publishes || club) => {
            Some("Пробная съёмка в двух образах для фотосерии")
        }
        Track::Stage if family => Some("Запись поздравления для близких"),
        Track::Stage
            if club || publishes || has(c, "старые винилы") || has(c, "игра на гитаре") =>
        {
            Some("Короткая запись для вечера со знакомыми")
        }
        _ => None,
    }
}

fn offer(w: &World, c: &Resident, t: SimTime, mode: Mode) -> Option<Terms> {
    if mode == Mode::Off
        || c.cash_minor < BUFFER + 25_000
        || !owns_slot(w, c, t)
        || w.careers
            .requested
            .get(&c.id)
            .is_some_and(|at| t < at.plus_days(30))
        || c.bankrupt_until.is_some_and(|end| end > t)
        || !Rng::keyed(w.seed, &[0x67C0, c.id.into(), t.0 as u64]).chance(0.28)
    {
        return None;
    }
    let target = (30. + 20. * c.traits.conscientiousness).round() as u8;
    c.relations
        .iter()
        .filter_map(|(&id, &trust)| {
            let p = w.residents.get(&id)?;
            if id == c.id
                || !trust.is_finite()
                || trust <= 0.05
                || !eligible_party(p, t)
                || !owns_slot(w, p, t)
                || unpaid(p)
            {
                return None;
            }
            let history = &w.paths.get(&id)?.history;
            let evidence = history.iter().rev().filter(|e| {
                e.at < t
                    && e.at >= t.plus_days(-90)
                    && matches!(e.activity.as_str(), RESULT | HOBBY_RESULT)
                    && creative(&e.subject)
            });
            for entry in evidence.clone() {
                if w.careers.used.get(&id).is_some_and(|at| entry.at <= *at) {
                    continue;
                }
                let key = &entry.subject;
                let examples = evidence.clone().filter(|e| e.subject == *key).count();
                if mode == Mode::Two && examples < 2 {
                    continue;
                }
                let Some(brief) = request(w, c, p, key, t) else {
                    continue;
                };
                let skill = life::effective(w, p, key, t);
                if !skill.is_finite() || skill < 18. {
                    continue;
                }
                let fee = 25_000 + 500 * (skill as i64 / 5) + 2_500 * examples.min(4) as i64;
                if c.cash_minor - fee < BUFFER {
                    continue;
                }
                let rank = (skill + trust * 20. + examples.min(4) as f32 * 5.) as i32;
                return Some((
                    rank,
                    Terms {
                        client: c.id,
                        worker: id,
                        field: key.clone(),
                        sample: entry.at,
                        request: brief.into(),
                        on_site: Track::for_key(key) == Track::Shoot
                            && !(key == "photo" && city_photography(p)),
                        fee,
                        target,
                    },
                ));
            }
            None
        })
        .max_by_key(|(rank, _)| *rank)
        .map(|(_, f)| f)
}

fn delivery(w: &World, p: &Resident, f: &Terms, t: SimTime) -> Option<(u8, ResolvedAction)> {
    let skill = life::effective(w, p, &f.field, t);
    if !skill.is_finite() {
        return None;
    }
    let choice = Choice {
        activity: "practice".into(),
        subject: f.field.clone(),
        ..Default::default()
    };
    let mut a = ResolvedAction::new(choice.primitive());
    life::resolve(w, p, t, p.cash_minor, &choice, &mut a);
    if !a.ok {
        return None;
    }
    let variation =
        Rng::keyed(w.seed, &[0x67D0, t.0 as u64, p.id.into(), f.client.into()]).range(-8, 9);
    let score =
        0.62 * skill + 20. * p.traits.conscientiousness + 0.18 * p.body.energy + variation as f32;
    Some((score.round().clamp(0., 100.) as u8, a))
}

fn session(id: ResidentId, t: SimTime, key: &str, activity: &str, note: &str) -> ResolvedAction {
    // An internal receipt, never an additional player or model command.
    let choice = Choice {
        activity: "career".into(),
        subject: key.into(),
        ..Default::default()
    };
    let mut a = ResolvedAction::new(choice.primitive());
    a.ok = true;
    a.note = note.into();
    a.minutes = 15;
    a.effects.push((
        id,
        life::delta(Change::Session {
            entry: Entry {
                at: t,
                activity: activity.into(),
                subject: key.into(),
                minutes: a.minutes,
                note: note.into(),
                change: 0.,
            },
            skill: None,
            strain: 0.5,
            social: 0.,
        }),
    ));
    a
}

fn consider_switch(w: &World, r: &Resident, t: SimTime) -> Option<ResolvedAction> {
    if r.employer.is_some()
        || orders_main(r)
        || r.studying.is_some()
        || protect_evenings(r)
        || unpaid(r)
        || habit(r, KEEP_JOB)
        || r.bankrupt_until.is_some_and(|end| end > t)
        || r.cash_minor < BUFFER
        || !owns_slot(w, r, t)
        || w.businesses.values().any(|b| b.open && b.owner == r.id)
        || matches!(
            r.profession.as_deref(),
            Some("student" | "pensioner" | "entrepreneur")
        )
    {
        return None;
    }
    let wants = r.portrait.as_ref().is_some_and(|p| {
        p.goals
            .long_term
            .iter()
            .any(|g| g == "перейти на творческие заказы")
    });
    if !(wants || r.wage_minor == 0 && r.traits.openness > 0.6) {
        return None;
    }
    let receipts = w.careers.recent.get(&r.id)?;
    let latest = receipts.last()?;
    let field = &latest.field;
    let recent: Vec<_> = receipts
        .iter()
        .filter(|p| p.field == *field && p.at >= t.plus_days(-90) && p.at < t)
        .collect();
    if recent.len() < 3
        || recent[0].at.plus_days(42) > latest.at
        || recent.iter().all(|p| p.client == latest.client)
        || recent.iter().map(|p| p.fee).sum::<i64>() < r.wage_minor.saturating_mul(3)
        || life::effective(w, r, field, t) < 40.
    {
        return None;
    }
    let title = match field.as_str() {
        "photo" if has(r, "фотография города") => "Фотограф",
        "photo" | "dance" => "Фотомодель",
        "music" => "Музыкант",
        "singing" => "Вокалист",
        "acting" => "Актёр",
        "writing" | "journalism" | "video" => "Автор канала",
        _ => return None,
    };
    let note = format!(
        "{SWITCH} · {title}: {} оплат за 90 дней, без оклада",
        recent.len()
    );
    let mut a = session(r.id, t, field, SWITCH, &note);
    a.effects.push((
        r.id,
        Delta::ResumeTrade {
            title: title.into(),
            field: field.clone(),
        },
    ));
    Some(a)
}

pub(super) fn tick(
    w: &World,
    r: &Resident,
    t: SimTime,
    mode: Mode,
) -> Option<(String, ResolvedAction)> {
    if mode == Mode::Off || !eligible_party(r, t) {
        return None;
    }
    let id = r.id;
    let mut work = None;
    let (order, terms, step, label, reason) =
        if let Some((&order, o)) = w.careers.active.iter().find(|(_, o)| o.includes(id)) {
            if t <= o.at || t >= o.due() {
                return None;
            }
            let f = &o.terms;
            let p = &w.residents[&f.worker];
            let c = &w.residents[&f.client];
            let cancel = |reason: &str| {
                (
                    Step::Cancel {
                        reason: reason.into(),
                    },
                    "Возврат",
                    reason.to_string(),
                )
            };
            let (step, label, reason) =
                if f.on_site && c.city != p.city && !matches!(o.stage, Stage::Delivered(_)) {
                    cancel("После переезда очная съёмка невозможна")
                } else if !eligible_party(c, t) || !eligible_party(p, t) || unpaid(p) {
                    cancel("Участник недоступен или отказался от заработка")
                } else {
                    match o.stage {
                        Stage::Offered if id == f.worker => {
                            if protect_evenings(p) {
                                cancel("Оставить вечер свободным")
                            } else if f.fee < 30_000 && p.traits.openness < 0.5 {
                                cancel("Не устраивает цена")
                            } else {
                                (
                                    Step::Agree,
                                    "Согласие",
                                    format!("Цена принята, на работу {DEADLINE} дн."),
                                )
                            }
                        }
                        Stage::Working if id == f.worker => {
                            let (quality, a) = delivery(w, p, f, t)?;
                            work = Some(a);
                            (
                                Step::Deliver { quality },
                                "Сдача",
                                format!("Качество {quality}/100, нужно {}", f.target),
                            )
                        }
                        Stage::Delivered(q) if id == f.client => {
                            if q < f.target {
                                cancel("Качество ниже оговорённого")
                            } else {
                                (
                                    Step::Accept,
                                    "Приёмка и оплата",
                                    format!("Качество {q} ≥ {}", f.target),
                                )
                            }
                        }
                        _ => return None,
                    }
                };
            (order, f.clone(), step, label, reason)
        } else {
            if let Some(a) = consider_switch(w, r, t) {
                return Some((SWITCH.into(), a));
            }
            let terms = offer(w, r, t, mode)?;
            let why = format!(
                "Пример от {}, порог {}/100, ответ за {DEADLINE} дн.",
                terms.sample.date_string(),
                terms.target
            );
            (
                w.careers.last.checked_add(1)?,
                terms.clone(),
                Step::Offer { terms },
                "Предложение и резерв",
                why,
            )
        };
    let peer = if id == terms.client {
        terms.worker
    } else {
        terms.client
    };
    let note = format!(
        "Заказ №{order} · #{} → #{} · {} · {label} {} ₴. {reason}",
        terms.client,
        terms.worker,
        terms.request,
        terms.fee / 100
    );
    let mut a = if let Some(mut a) = work {
        for (_, d) in &mut a.effects {
            if let Delta::Life { record } = d
                && let Change::Session { entry, .. } = record.as_mut()
            {
                entry.activity = label.into();
                entry.note = note.clone();
            }
        }
        a.note = note.clone();
        a
    } else {
        session(id, t, &terms.field, label, &note)
    };
    a.effects.push((id, delta(order, step, &terms)));
    a.effects.push((peer, Delta::Remember { text: note }));
    Some((label.into(), a))
}

#[cfg(test)]
mod tests;
