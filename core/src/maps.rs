//! Public *branch* cards. No geocoding, accounts, clock or secondary journal.
//! The registered office, jobs and visual room allocation are not moved by a listing.
use crate::{
    events::Event,
    pack::Pack,
    sim::Sim,
    time::SimTime,
    world::{Business, World},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;

const LAST: i64 = 9_007_199_254_740_991;
const MAX_COMMANDS: usize = 25_000;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Hours {
    pub start: u16,
    pub end: u16,
}
impl Hours {
    pub fn open(&self, minute: u16) -> bool {
        if self.start < self.end {
            (self.start..self.end).contains(&minute)
        } else {
            minute >= self.start || minute < self.end
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Listing {
    pub district: String,
    pub hours: Option<Hours>,
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Publish { listing: Listing },
    Suggest { listing: Listing },
    Decide { proposal: i64, accept: bool },
    Withdraw { proposal: i64 },
    // An opinion about this location, not a verified purchase or an engine reputation.
    Rate { stars: u8 },
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub business: u32,
    pub version: i64,
    pub actor: u32,
    pub action: Action,
}
#[derive(Debug, Clone, Default)]
pub struct Places {
    cards: BTreeMap<u32, Card>,
    receipts: BTreeMap<(String, String), i64>,
}
#[derive(Debug, Clone)]
struct Card {
    owner: u32,
    city: String,
    office: String,
    founded: i64,
    version: i64,
    listing: Listing,
    source: Option<i64>,
    pending: BTreeMap<u32, (i64, Listing)>,
    opinions: BTreeMap<u32, (i64, u8)>,
}
impl Card {
    fn fresh(b: &Business) -> Self {
        Self {
            owner: b.owner,
            city: b.city.clone(),
            office: b.district.clone(),
            founded: b.founded.0,
            version: 0,
            listing: Listing {
                district: b.district.clone(),
                hours: None,
            },
            source: None,
            pending: BTreeMap::new(),
            opinions: BTreeMap::new(),
        }
    }
    fn current(&self, b: &Business) -> bool {
        self.owner == b.owner
            && self.city == b.city
            && self.office == b.district
            && self.founded == b.founded.0
    }
    fn publish(&mut self, seq: i64, listing: Listing) {
        if listing.district != self.listing.district {
            self.opinions.clear();
        }
        self.pending.clear();
        self.listing = listing;
        self.source = Some(seq);
    }
}

fn business(w: &World, id: u32) -> Result<&Business> {
    w.businesses
        .get(&id)
        .filter(|b| {
            b.id == id
                && b.open
                && b.closed.is_none()
                && w.residents
                    .get(&b.owner)
                    .is_some_and(|r| r.alive && !r.real)
        })
        .context("Точка недоступна")
}
fn local(w: &World, b: &Business, id: u32, now: SimTime) -> bool {
    w.residents.get(&id).is_some_and(|r| {
        r.alive && !r.real && r.age(now) >= 18 && (r.city == b.city || b.owner == id)
    })
}
fn district(pack: &Pack, b: &Business, area: &str) -> bool {
    pack.city(&b.city)
        .is_some_and(|c| c.districts.iter().any(|d| d == area))
}
fn lookup<'a>(w: &'a World, b: &Business) -> Option<&'a Card> {
    w.maps.cards.get(&b.id).filter(|x| x.current(b))
}
fn key(r: &Request) -> (String, String) {
    (r.world_id.clone(), r.request_id.clone())
}
fn valid_id(x: &str) -> bool {
    (1..=96).contains(&x.len())
        && x.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_:".contains(&b))
}

// Check a new command against historical facts before either append or replay.
pub(crate) fn validate(w: &World, pack: &Pack, t: SimTime, seq: i64, r: &Request) -> Result<()> {
    ensure!(
        valid_id(&r.world_id) && valid_id(&r.request_id),
        "Неверный ключ"
    );
    ensure!(
        (1..=LAST).contains(&seq) && r.expected_revision == seq - 1 && t.0 == r.expected_minute,
        "Снимок устарел"
    );
    ensure!(
        w.maps.receipts.len() < MAX_COMMANDS && !w.maps.receipts.contains_key(&key(r)),
        "Повтор записи или предел карты"
    );
    let b = business(w, r.business)?;
    ensure!(
        local(w, b, r.actor, t),
        "Нужен взрослый местный житель или владелец"
    );
    let initial = Card::fresh(b);
    let card = lookup(w, b).unwrap_or(&initial);
    ensure!(r.version == card.version, "Карточка изменилась");
    let owner = b.owner == r.actor;
    match &r.action {
        Action::Publish { listing } | Action::Suggest { listing } => {
            ensure!(
                owner == matches!(r.action, Action::Publish { .. }),
                "Только владелец меняет карточку"
            );
            ensure!(
                district(pack, b, &listing.district),
                "Нет района в этом городе"
            );
            if let Some(h) = &listing.hours {
                ensure!(
                    h.start < 1440
                        && h.end <= 1440
                        && h.start != h.end
                        && (h.end != 1440 || h.start == 0),
                    "Проверьте часы работы"
                );
            }
            ensure!(
                listing != &card.listing
                    && !card
                        .pending
                        .get(&r.actor)
                        .is_some_and(|(_, l)| l == listing),
                "Нет изменений"
            );
            ensure!(
                owner || card.pending.contains_key(&r.actor) || card.pending.len() < 32,
                "Много предложений"
            );
        }
        Action::Decide { proposal, .. } => {
            ensure!(
                owner && card.pending.values().any(|(s, _)| s == proposal),
                "Поправка недоступна владельцу"
            );
        }
        Action::Withdraw { proposal } => {
            ensure!(
                card.pending
                    .get(&r.actor)
                    .is_some_and(|(s, _)| s == proposal),
                "Нет своей поправки"
            );
        }
        Action::Rate { stars } => {
            ensure!(
                !owner
                    && *stars <= 5
                    && card.opinions.get(&r.actor).map_or(0, |(_, s)| *s) != *stars,
                "Нужна новая оценка от другого жителя"
            );
        }
    }
    Ok(())
}

impl Places {
    pub(crate) fn apply(&mut self, b: &Business, r: &Request) {
        let seq = r.expected_revision + 1;
        let card = self.cards.entry(b.id).or_insert_with(|| Card::fresh(b));
        if !card.current(b) {
            *card = Card::fresh(b);
        }
        card.version = seq;
        match &r.action {
            Action::Publish { listing } => card.publish(seq, listing.clone()),
            Action::Suggest { listing } => {
                card.pending.insert(r.actor, (seq, listing.clone()));
            }
            Action::Withdraw { .. } => {
                card.pending.remove(&r.actor);
            }
            Action::Decide { proposal, accept } => {
                if let Some((&id, (_, listing))) =
                    card.pending.iter().find(|(_, v)| v.0 == *proposal)
                {
                    if *accept {
                        card.publish(seq, listing.clone());
                    } else {
                        card.pending.remove(&id);
                    }
                }
            }
            Action::Rate { stars } => {
                if *stars == 0 {
                    card.opinions.remove(&r.actor);
                } else {
                    card.opinions.insert(r.actor, (seq, *stars));
                }
            }
        }
        self.receipts.insert(key(r), seq);
    }
}

/// Do not resolve a view, act, or confirm an old request against a different
/// clock or a journal advanced behind the current desktop projection.
pub fn revision(sim: &Sim) -> Result<i64> {
    let n = sim.store.map_revision()?;
    let minute = sim
        .store
        .meta_get("now")?
        .context("Нет времени мира")?
        .parse::<i64>()?;
    ensure!(
        n == sim.world.journal_revision && minute == sim.world.now.0,
        "Мир изменился"
    );
    ensure!(
        sim.store.meta_get("studio")?.as_deref() != Some("pending"),
        "Мир ещё не запущен"
    );
    Ok(n)
}

pub fn execute(sim: &mut Sim, world_id: &str, r: Request) -> Result<Value> {
    ensure!(world_id == r.world_id, "Открыт другой мир");
    let receipt = |seq: i64, replayed: bool| {
        json!({"accepted":true,"reason":if replayed{"replayed"}else{"applied"},
        "world_id":world_id,"event_refs":[seq],"revision":seq,"cost_minutes":0,"amount_minor":0})
    };
    let tx = sim.store.map_transaction()?;
    let head = revision(sim)?;
    if let Some(&seq) = sim.world.maps.receipts.get(&key(&r)) {
        let saved: String = tx.query_row(
            "SELECT payload FROM events WHERE seq=?1 AND kind='map_v1' AND t=?2",
            [seq, r.expected_minute],
            |row| row.get(0),
        )?;
        let event: Event = serde_json::from_str(&saved)?;
        ensure!(
            matches!(event,Event::MapV1{entry} if *entry==r),
            "Ключ уже занят"
        );
        return Ok(receipt(seq, true));
    }
    let now = sim.world.now;
    let seq = head.checked_add(1).context("Предел журнала")?;
    validate(&sim.world, &sim.pack, now, seq, &r)?;
    let event = Event::MapV1 { entry: Box::new(r) };
    ensure!(
        sim.store.append(now, &event)? == seq,
        "Изменилась граница журнала"
    );
    tx.commit()?;
    sim.stats.events += 1;
    sim.world.apply(now, &event);
    Ok(receipt(seq, false))
}

pub fn snapshot(sim: &Sim, world_id: &str, city: &str) -> Result<Value> {
    let w = &sim.world;
    let cfg = sim.pack.city(city).context("Город не найден")?;
    let minute = w.now.minute_of_day() as u16;
    let mut points = Vec::new();
    for b in w
        .businesses
        .values()
        .filter(|b| b.city == city && business(w, b.id).is_ok())
    {
        let initial = Card::fresh(b);
        let c = lookup(w, b).unwrap_or(&initial);
        let known = district(&sim.pack, b, &c.listing.district);
        points.push(json!({"business":b.id,"version":c.version,"name":b.name,
            "category":crate::i18n::archetype_ru(&b.archetype),
            "district":known.then_some(&c.listing.district),
            "source_seq":c.source,"hours":c.listing.hours,
            "open_now":c.listing.hours.as_ref().map(|h|h.open(minute)),
            "reviews":{"count":c.opinions.len(),"sum":c.opinions.values().map(|(_,s)|u64::from(*s)).sum::<u64>()}}));
        ensure!(points.len() <= 2500, "Слишком много точек для карты");
    }
    Ok(
        json!({"world_id":world_id,"revision":revision(sim)?,"now_minute":w.now.0,
        "date":w.now.date_string(),"city":city,"districts":cfg.districts,"points":points}),
    )
}

// Separate local operator view, never handed to the public viewer or index.
pub fn desk(sim: &Sim, world_id: &str, id: u32) -> Result<Value> {
    let w = &sim.world;
    let b = business(w, id)?;
    let initial = Card::fresh(b);
    let c = lookup(w, b).unwrap_or(&initial);
    let residents: Vec<_> = w
        .residents
        .keys()
        .filter(|&&id| id != b.owner && local(w, b, id, w.now))
        .take(500)
        .collect();
    let pending: Vec<_> = c
        .pending
        .iter()
        .map(|(id, (seq, l))| json!({"actor":id,"seq":seq,"listing":l}))
        .collect();
    Ok(
        json!({"world_id":world_id,"revision":revision(sim)?,"now_minute":w.now.0,
        "business":id,"version":c.version,"residents":residents,"owner":b.owner,"pending":pending}),
    )
}
