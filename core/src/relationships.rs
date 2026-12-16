//! Adapted from lab/world-v5/48-relationships/policy.rs. This is not a demographic model.
//! An opt-in, per-world policy. All traits are generated,
//! stable through a fork and independent of the public dossier and job.
use crate::{
    events::Event,
    model::{Delta, Marital, Primitive, ResolvedAction, Sex},
    rng::Rng,
    studio::Founder,
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub const KEY: &str = "relationships.v1";
pub(crate) const REQUIRED: &str = "relationships.required";
mod common;
pub use common::{Activity, Suggestion, attended};
// Audit-only reason, never included in a ResidentView or a refusal message.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NotReady {
    Pause,
    Contacts,
    Time,
    Preference,
    Trust,
}

pub const DECLINED: &str = "сейчас лучше остаться друзьями";

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Frequency {
    Off,
    Rare,
    Regular,
    Occasional,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Options {
    pub different_only: bool,
    pub frequency: Frequency,
    pub activities: bool,
    pub express: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Interest {
    Alone,
    Women,
    Men,
    Either,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Choice {
    pub interest: Interest,
    wait_days: i64,
    threshold: u8,
}

impl Choice {
    pub fn likes(self, sex: Sex) -> bool {
        match self.interest {
            Interest::Alone => false,
            Interest::Women => sex == Sex::Female,
            Interest::Men => sex == Sex::Male,
            Interest::Either => true,
        }
    }
    fn warm(self, d: f32) -> bool {
        d.is_finite() && d >= self.threshold as f32 / 100.
    }
}

// A refusal is not a failed friendship. Only romantic overtures go on pause.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize)]
pub struct Track {
    pub first: i64,
    pub last: i64,
    pub dates: u32,
    pub pause_until: i64,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct State {
    pub options: Option<Options>, // Missing key: exact legacy behavior.
    pub origin: u64,
    contacts: BTreeMap<(u32, u32), Track>,
    sessions: BTreeMap<(u32, u32, Activity), common::Sessions>,
}

pub fn key(a: u32, b: u32) -> (u32, u32) {
    (a.min(b), a.max(b))
}

pub fn exchanges(action: &ResolvedAction) -> BTreeSet<(u32, u32)> {
    let mut directions = BTreeSet::new();
    if action.ok {
        for (id, d) in &action.effects {
            if let Delta::Relation { with, d } = d {
                if id != with && *d >= 0.04 && d.is_finite() {
                    directions.insert((*id, *with));
                }
            }
        }
    }
    directions
        .iter()
        .copied()
        .filter(|(a, b)| a < b && directions.contains(&(*b, *a)))
        .collect()
}

impl State {
    pub fn choice(&self, id: u32) -> Choice {
        let mut rng = Rng::keyed(self.origin, &[0x48_6964, id.into()]);
        // Design weights, not claims about people. No matching quota or search for a spare.
        let interest = match rng.range(0, 8) {
            0 => Interest::Alone,
            1 | 2 => Interest::Women,
            3 | 4 => Interest::Men,
            _ => Interest::Either,
        };
        Choice {
            interest,
            wait_days: rng.range(7, 22),
            threshold: rng.range(8, 17) as u8,
        }
    }
    pub fn track(&self, a: u32, b: u32) -> Track {
        self.contacts.get(&key(a, b)).copied().unwrap_or_default()
    }
    fn rest(&mut self, a: u32, b: u32, until: i64, clear: bool) {
        let tr = self.contacts.entry(key(a, b)).or_default();
        let pause = tr.pause_until.max(until);
        if clear {
            *tr = Track::default();
        }
        tr.pause_until = pause;
    }
    fn splits(&mut self, day: i64, effects: &[(u32, Delta)]) {
        for (a, d) in effects {
            if let Delta::Uncouple { with } = d {
                self.rest(*a, *with, day + 45, true);
            }
        }
    }
    pub fn observe(&mut self, at: SimTime, event: &Event) {
        if let Event::WorldCreated { seed, .. } = event {
            self.origin = *seed;
        }
        if self.options.is_none() {
            return;
        }
        let day = at.0.div_euclid(MIN_PER_DAY);
        match event {
            Event::Effects { effects, .. } => self.splits(day, effects),
            Event::ActionResolved { id, actions, .. } => {
                for action in actions {
                    self.observe_session(*id, day, action);
                    for pair in exchanges(action) {
                        let tr = self.contacts.entry(pair).or_default();
                        if tr.dates == 0 || day > tr.last {
                            if tr.dates == 0 {
                                tr.first = day;
                            }
                            tr.dates += 1;
                            tr.last = day;
                        }
                    }
                    if let Primitive::Date { who } | Primitive::Propose { who } = action.primitive {
                        if refused(action) {
                            self.rest(*id, who, day + 30, false);
                        }
                    }
                    self.splits(day, &action.effects);
                }
            }
            _ => {}
        }
    }
    fn permits(&self, a: Sex, b: Sex) -> bool {
        self.options
            .is_some_and(|o| o.frequency != Frequency::Off && (!o.different_only || a != b))
    }
    // A personal, daily disposition to initiate. Never gate the recipient's
    // answer by whether they feel like *initiating* that day. Keyed rather
    // than drawn per attempt, so a retry or reopening cannot reroll it.
    fn initiates_today(&self, id: u32, at: SimTime) -> bool {
        if !self
            .options
            .is_some_and(|o| o.frequency == Frequency::Occasional)
        {
            return true;
        }
        let day = at.0.div_euclid(MIN_PER_DAY);
        Rng::keyed(self.origin, &[0x76_6964, u64::from(id), day as u64]).range(0, 3) == 0
    }
    fn ready(&self, me: &Resident, other: &Resident, at: SimTime) -> bool {
        self.obstacle(me, other, at).is_none()
    }
    pub fn obstacle(&self, me: &Resident, other: &Resident, at: SimTime) -> Option<NotReady> {
        let tr = self.track(me.id, other.id);
        let day = at.0.div_euclid(MIN_PER_DAY);
        let c = self.choice(me.id);
        let delay = if self.options.is_some_and(|o| o.frequency == Frequency::Rare) {
            3
        } else {
            1
        };
        if day < tr.pause_until {
            Some(NotReady::Pause)
        } else if tr.dates < 2 || tr.last > day || day - tr.last > 90 {
            Some(NotReady::Contacts)
        } else if day < tr.first + c.wait_days * delay {
            Some(NotReady::Time)
        } else if !c.likes(other.sex) {
            Some(NotReady::Preference)
        } else if !warm(c, me, other) {
            Some(NotReady::Trust)
        } else {
            None
        }
    }
    // An already shared backstory can substitute for elapsed simulation time
    // only with two explicit positive directions; no automatic creation of links.
    pub fn founding(
        &self,
        a: &Founder,
        b: &Founder,
        at: SimTime,
        prior: Option<&Resident>,
        scores: [u8; 6],
    ) -> bool {
        let c = self.choice(a.id);
        let [like, trust, respect, jealousy, attachment, hurt] = scores.map(f32::from);
        let quality = (like + trust + respect + attachment - 200. - jealousy - hurt) / 200.;
        let Event::Born { born, .. } = a.birth(at, prior) else {
            return false;
        };
        a.id != b.id
            && a.age >= 18
            && calendar_adult(born, at)
            && !a.real
            && a.city == b.city
            && self.permits(a.sex, b.sex)
            && c.likes(b.sex)
            && like > 50.
            && trust > 50.
            && attachment > 50.
            && c.warm(quality)
    }
}

pub fn refused(action: &ResolvedAction) -> bool {
    !action.ok
        && (action.note == DECLINED
            || action.note.ends_with(" politely declined")
            || action.note.ends_with(" was not ready"))
}

fn warm(c: Choice, me: &Resident, other: &Resident) -> bool {
    c.warm(me.relations.get(&other.id).copied().unwrap_or_default())
}

fn calendar_adult(born: SimTime, at: SimTime) -> bool {
    let (year, m, d) = born.ymd();
    at.ymd() >= (year + 18, m, d)
}

fn available(r: &Resident, at: SimTime) -> bool {
    r.alive
        && !r.real
        && r.age(at) >= 18
        && calendar_adult(r.born, at)
        && r.away_now(at).is_none()
        && !r.deployed
        && !r.jail_until.is_some_and(|t| t > at)
}

fn ancestors(w: &World, id: u32) -> Option<BTreeSet<u32>> {
    let mut pending = vec![id];
    let mut seen = BTreeSet::new();
    while let Some(i) = pending.pop() {
        if seen.insert(i) {
            let r = w.residents.get(&i)?;
            for parent in [r.mother, r.father].into_iter().flatten() {
                if w.residents.get(&parent)?.born >= r.born {
                    return None;
                }
                pending.push(parent);
            }
        }
    }
    Some(seen)
}

pub fn safe(w: &World, a: &Resident, b: &Resident, at: SimTime) -> bool {
    a.id != b.id
        && available(a, at)
        && available(b, at)
        && a.city == b.city
        && ancestors(w, a.id)
            .zip(ancestors(w, b.id))
            .is_some_and(|(x, y)| x.is_disjoint(&y))
}

fn free(r: &Resident) -> bool {
    r.partner.is_none() && !r.marital.paired()
}

// Offline suggestions know the caller's wishes, NOT the other person's choice.
pub fn candidates(
    w: &World,
    me: &Resident,
    nearby: &[crate::mind::NearbyView],
    at: SimTime,
) -> Option<Vec<u32>> {
    w.relationships.options?;
    if !w.relationships.initiates_today(me.id, at) {
        return Some(Vec::new());
    }
    Some(
        nearby
            .iter()
            .filter_map(|n| {
                let other = w.residents.get(&n.id)?;
                (free(me)
                    && free(other)
                    && w.relationships.permits(me.sex, other.sex)
                    && w.relationships.ready(me, other, at)
                    && safe(w, me, other, at))
                .then_some(n.id)
            })
            .collect(),
    )
}

// The judge runs this on current state for every source of a request, then
// applies R6's normal checks, costs and fallible acceptance. No "yes" emitted here.
pub fn gate(
    w: &World,
    me: &Resident,
    p: &Primitive,
    at: SimTime,
    batch: &mut bool,
) -> Result<(), &'static str> {
    let state = &w.relationships;
    if state.options.is_none() {
        return Ok(());
    }
    let invite = matches!(p, Primitive::Date { .. });
    let who = match p {
        Primitive::Date { who } | Primitive::Propose { who } => Some(*who),
        Primitive::Breakup => me.partner,
        _ => return Ok(()),
    };
    if std::mem::replace(batch, true) {
        return Err("один шаг отношений за ход");
    }
    let b = who
        .and_then(|id| w.residents.get(&id))
        .ok_or("нет второго участника")?;
    if matches!(p, Primitive::Breakup) {
        return if b.partner == Some(me.id) && b.id != me.id {
            Ok(())
        } else {
            Err("нет взаимной связи")
        };
    }
    if !safe(w, me, b, at) {
        return Err("связь недоступна");
    }
    if invite {
        if !free(me)
            || !free(b)
            || !state.permits(me.sex, b.sex)
            || !state.initiates_today(me.id, at)
            || w.residents
                .values()
                .any(|r| r.alive && (r.partner == Some(me.id) || r.partner == Some(b.id)))
        {
            return Err("нельзя начать роман");
        }
        if !state.ready(me, b, at) {
            return Err("пока нет намерения");
        }
        if !state.ready(b, me, at) {
            return Err(DECLINED);
        }
    } else {
        // Existing partnerships are never filtered by new-world switches.
        if me.partner != Some(b.id)
            || b.partner != Some(me.id)
            || me.marital != Marital::Dating
            || b.marital != Marital::Dating
            || me.partner_since != b.partner_since
            || !me.partner_since.is_some_and(|t| t.plus_days(90) <= at)
        {
            return Err("нет устойчивой пары");
        }
        if at.0.div_euclid(MIN_PER_DAY) < state.track(me.id, b.id).pause_until {
            return Err("пауза");
        }
        for (a, z) in [(me, b), (b, me)] {
            let c = state.choice(a.id);
            if !c.likes(z.sex) || !warm(c, a, z) {
                return Err(DECLINED);
            }
        }
    }
    Ok(())
}

// Keep the R6 acceptance draw for an identical suggestion. The mock target
// is carried by ID, not a name lookup, but the old die was keyed by text.
pub fn decision_key(w: &World, intent: &str) -> Option<u64> {
    w.relationships.options?;
    let id = intent
        .strip_prefix("ask #")?
        .strip_suffix(" out")?
        .parse::<u32>()
        .ok()?;
    Some(crate::rng::fnv1a(
        format!("ask {} out", w.residents.get(&id)?.name).as_bytes(),
    ))
}

// Load R6 as-is. Recognise the #48 laboratory key without upgrading it on read.
// Both nested option schemas are strict. A broken preference is not permission.
pub fn load(store: &crate::store::Store) -> anyhow::Result<Option<Options>> {
    let required = store.meta_get(REQUIRED)?;
    anyhow::ensure!(
        required.as_deref().is_none_or(|v| v == "1"),
        "Неизвестная версия настроек отношений"
    );
    if let Some(v) = store.meta_get(KEY)? {
        return Ok(Some(serde_json::from_str(&v)?));
    }
    anyhow::ensure!(
        required.is_none(),
        "В сохранении не хватает настроек отношений"
    );
    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct V48 {
        frequency: Frequency,
        different_only: bool,
    }
    if let Some(v) = store.meta_get("lab48.v1")? {
        let V48 {
            frequency,
            different_only,
        } = serde_json::from_str(&v)?;
        anyhow::ensure!(
            frequency != Frequency::Occasional,
            "Неизвестный режим отношений в формате лаборатории №48"
        );
        return Ok(Some(Options {
            frequency,
            different_only,
            activities: false,
            express: false,
        }));
    }
    Ok(None)
}

impl crate::sim::Sim {
    /// A paused, explicitly opted-in world. The journal is never rewritten.
    /// One SQLite transaction commits before the in-memory change.
    pub fn change_relationships(&mut self, expected: Options, next: Options) -> anyhow::Result<()> {
        let previous = self.store.meta_get(KEY)?;
        anyhow::ensure!(
            self.world.relationships.options == Some(expected)
                && load(&self.store)? == Some(expected)
                && self.store.replace_meta_if(
                    KEY,
                    previous.as_deref(),
                    &serde_json::to_string(&next)?,
                    REQUIRED
                )?,
            "Настройки мира изменились или мир занят. Откройте их ещё раз"
        );
        self.world.relationships.options = Some(next);
        Ok(())
    }
}

pub fn add_options(v: &crate::mind::ResidentView, proposed: bool, menu: &mut Vec<(String, f64)>) {
    // At most one date and one extra shared activity in the existing weighted menu.
    // The same time slots, costs, likelihood of showing up and judge still apply.
    if !proposed && let Some((who, close)) = v.express_interest {
        menu.push((
            format!("ask #{who} out"),
            0.1 + 1.6 * f64::from(close) + 0.2 * f64::from(v.traits.extraversion),
        ));
    }
    if let Some(meeting) = &v.shared_activity {
        let weight = 0.4 + 2.0 * f64::from(v.traits.extraversion);
        menu.push((meeting.intent(), weight));
    }
}
