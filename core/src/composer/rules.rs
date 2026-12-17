use super::*;
use crate::{
    events::Event,
    life,
    model::{Delta, WorkSchedule},
    rng::fnv1a,
    time::MIN_PER_DAY,
    world::Resident,
};
use anyhow::{Result, bail, ensure};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

pub(super) type Decision<T> = Result<T, &'static str>;

fn label(s: &str, max: usize) -> bool {
    !s.is_empty()
        && s.trim() == s
        && s.chars().count() <= max
        && s.chars()
            .all(|c| c.is_alphanumeric() || " -.,:!?«»’'".contains(c))
}
fn key(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 48
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
}
impl Spec {
    pub fn validate(&self) -> Decision<()> {
        if !label(&self.name, 64)
            || !(1..=8).contains(&self.slots.len())
            || !(1..=8).contains(&self.routes.len())
        {
            return Err("InvalidShape");
        }
        let mut slots = Map::new();
        for slot in &self.slots {
            if !key(&slot.role)
                || !(1..=100).contains(&slot.limit)
                || slots.insert(&slot.role, slot).is_some()
            {
                return Err("InvalidRole");
            }
        }
        let mut keys = Set::new();
        let mut referenced = Set::new();
        for r in &self.routes {
            if !key(&r.key)
                || !keys.insert(&r.key)
                || !slots.contains_key(&r.for_role)
                || r.needs.is_empty()
                || r.needs.len() > slots.len()
            {
                return Err("InvalidRoute");
            }
            let w = &r.window;
            if w.weekdays.is_empty()
                || w.weekdays.len() > 7
                || w.weekdays.iter().any(|&d| d > 6)
                || w.weekdays.iter().collect::<Set<_>>().len() != w.weekdays.len()
                || w.from < 420
                || w.until > 1380
                || i64::from(w.from) + r.output.minutes() > i64::from(w.until)
            {
                return Err("InvalidWindow");
            }
            match &r.output {
                Output::Language { code }
                    if !matches!(
                        code.as_str(),
                        "en" | "de" | "pl" | "uk" | "fr" | "es" | "it" | "pt"
                    ) =>
                {
                    return Err("UnsupportedLanguage");
                }
                Output::Plan { goal, next, days }
                    if !label(goal, 90) || !label(next, 90) || !(1..=365).contains(days) =>
                {
                    return Err("InvalidPlan");
                }
                _ => {}
            }
            let mut seen = Set::new();
            let mut minimum = 0;
            let mut founders = 0;
            for n in &r.needs {
                let slot = *slots.get(&n.role).ok_or("UnknownRole")?;
                if !seen.insert(&n.role) || n.people == 0 || n.units == 0 {
                    return Err("InvalidNeed");
                }
                let people = n.people.max(n.units.div_ceil(slot.limit));
                if people > 64 {
                    return Err("ImpossibleQuorum");
                }
                minimum += people;
                if slot.founder_only {
                    founders += people;
                }
                referenced.insert(&n.role);
            }
            if !seen.contains(&r.for_role) || minimum > 64 || founders > 1 {
                return Err("ImpossibleQuorum");
            }
        }
        if referenced.len() != self.slots.len() {
            return Err("UnusedRole");
        }
        Ok(())
    }
}

#[derive(Clone, Debug)]
pub(super) struct Pledge {
    pub role: String,
    pub units: u16,
    pub seq: i64,
}
#[derive(Clone, Debug)]
pub(super) struct Scheme {
    pub owner: u32,
    pub spec: Spec,
    pub target: Target,
    pub source: Option<Pin>,
    pub closed: bool,
    pub pledges: Map<u32, Pledge>,
    pub used: Set<u32>,
}
#[derive(Default, Clone)]
pub(crate) struct Book {
    pub(super) catalog: Map<i64, Scheme>,
    pub(super) history: Map<(u32, String), Record>,
    last_use: Map<u32, SimTime>,
    /// Only populated while an owner is inspecting or issuing commands.
    pub(super) inspect: Option<(u32, i64)>,
    used_minutes: i64,
    next_conflict: Option<i64>,
    pending: Option<(u32, SimTime, Output, u64)>,
    last_at: Option<SimTime>,
}
pub(super) struct Effect {
    pub output: Output,
    pub sources: Vec<i64>,
}
pub(super) fn person(w: &World, id: u32, t: SimTime) -> Decision<&Resident> {
    w.residents
        .get(&id)
        .filter(|p| life::available(p, t) && p.age(t) >= 18 && !p.real)
        .ok_or("Unavailable")
}
fn city(p: &Resident, t: SimTime) -> &str {
    p.away_now(t).unwrap_or(&p.city)
}

pub(super) struct Context<'a> {
    pub w: &'a World,
    pub t: SimTime,
    // None only for validated historical replay, which cannot query today's
    // rights. Witnesses in old records refer to their exact pledge events.
    pub host: Option<&'a dyn Host>,
}
impl Context<'_> {
    pub fn admits(&self, s: &Scheme, actor: u32) -> bool {
        let Ok(owner) = person(self.w, s.owner, self.t) else {
            return false;
        };
        let Ok(user) = person(self.w, actor, self.t) else {
            return false;
        };
        !s.closed
            && (!s.spec.local_city || city(owner, self.t) == city(user, self.t))
            && s.source.as_ref().is_none_or(|pin| {
                self.host.is_none_or(|h| {
                    h.permits(self.w, self.t, pin, s.owner, s.owner, None)
                        && (s.owner == actor
                            || h.permits(self.w, self.t, pin, s.owner, actor, None))
                })
            })
    }
}

impl Scheme {
    fn eligible(&self, actor: u32, role: &str, units: u16) -> Decision<()> {
        let slot = self
            .spec
            .slots
            .iter()
            .find(|x| x.role == role)
            .ok_or("UnknownRole")?;
        if actor != self.owner && slot.founder_only {
            return Err("FounderOnly");
        }
        if units == 0 || units > slot.limit {
            return Err("OutOfRange");
        }
        if self.pledges.contains_key(&actor) {
            return Err("AlreadyPledged");
        }
        if self.pledges.len() >= 64 || self.used.contains(&actor) {
            return Err("NoSeat");
        }
        Ok(())
    }
}

impl Book {
    pub(super) fn effect(
        &self,
        c: &Context<'_>,
        s: &Scheme,
        actor: u32,
        r: &Route,
        proof: Option<&[i64]>,
    ) -> Decision<Effect> {
        if !c.admits(s, actor) {
            return Err("Unavailable");
        }
        if s.used.contains(&actor) {
            return Err("AlreadyDone");
        }
        let mine = s
            .pledges
            .get(&actor)
            .filter(|p| p.role == r.for_role)
            .ok_or("WrongRole")?;
        let covered = |id, seq| {
            s.source.as_ref().is_none_or(|pin| {
                c.host
                    .is_none_or(|host| host.permits(c.w, c.t, pin, s.owner, id, Some(seq)))
            })
        };
        if !covered(actor, mine.seq) {
            return Err("RenewPledge");
        }
        let mut sources = Vec::new();
        for n in &r.needs {
            let mut units = 0;
            let mut people = 0;
            for (&id, p) in &s.pledges {
                if p.role == n.role
                    && c.admits(s, id)
                    && covered(id, p.seq)
                    && (s.source.is_none() || proof.is_none_or(|v| v.contains(&p.seq)))
                {
                    people += 1;
                    units += p.units;
                    sources.push(p.seq);
                }
            }
            if people < n.people || units < n.units {
                return Err("MissingQuorum");
            }
        }
        if !sources.contains(&mine.seq) {
            return Err("MissingSelf");
        }
        sources.sort_unstable();
        let t = c.t;
        let at = t.minute_of_day();
        let end = at + r.output.minutes();
        if !r.window.weekdays.contains(&(t.weekday() as u8))
            || at < i64::from(r.window.from)
            || end > i64::from(r.window.until)
        {
            return Err("OutsideWindow");
        }
        let p = person(c.w, actor, t)?;
        let work = p
            .occupation
            .as_ref()
            .map(|o| o.schedule)
            .unwrap_or(if p.profession.is_some() {
                WorkSchedule::FullTime
            } else {
                WorkSchedule::Freelance
            })
            .minutes(t);
        let study = if p.studying.is_some() && t.weekday() < 5 {
            150
        } else {
            0
        };
        if self
            .last_use
            .get(&actor)
            .is_some_and(|last| t.0 - last.0 < MIN_PER_DAY)
        {
            return Err("Busy");
        }
        let mut reserved = work + study;
        if let Some(booking) = c.w.paths.get(&actor).and_then(|p| p.booking.as_ref()) {
            if t.0 < booking.when.0.saturating_add(45) && t.0 + r.output.minutes() > booking.when.0
            {
                return Err("Meeting");
            }
            if booking.when.0.div_euclid(MIN_PER_DAY) == t.0.div_euclid(MIN_PER_DAY) {
                reserved += 45;
            }
        }
        // Jobs reserve totals in R6; do not invent a 9-to-5 shift.
        // Reserve eight hours outside the service, plus a conservative
        // domestic allowance. Existing dated actions consume their real span.
        if c.host.is_some() && self.inspect == Some((actor, t.0)) {
            if self
                .next_conflict
                .is_some_and(|start| start < t.0 + r.output.minutes())
            {
                return Err("Busy");
            }
            let home = if p.children.is_empty() { 0 } else { 90 };
            if reserved + home + self.used_minutes + r.output.minutes() > MIN_PER_DAY - 480 {
                return Err("DayBudget");
            }
        }
        if let Output::Plan { days, .. } = &r.output {
            if t.plus_days(i64::from(*days)) > SimTime::from_ymd(9999, 12, 31) {
                return Err("OutOfRange");
            }
            if let Some(agenda) = c.w.agendas.get(&actor) {
                agenda.validate(&r.output.primitive())?;
            }
        }
        Ok(Effect {
            output: r.output.clone(),
            sources,
        })
    }

    pub(super) fn check(
        &self,
        c: &Context<'_>,
        req: &Request,
        seq: i64,
        proof: Option<&[i64]>,
    ) -> Decision<Option<Effect>> {
        let actor = req.actor;
        if !key(&req.request_id)
            || !key(&req.world_id)
            || !(1..MAX).contains(&seq)
            || req.expected_revision != seq - 1
            || req.expected_minute != c.t.0
            || self.last_at.is_some_and(|last| c.t < last)
        {
            return Err("Stale");
        }
        person(c.w, actor, c.t)?;
        if self.history.contains_key(&(actor, req.request_id.clone())) {
            return Err("Duplicate");
        }
        if let Intent::Publish { spec, source } = &req.intent {
            spec.validate()?;
            if self.catalog.len() >= 256 {
                return Err("WorkflowLimit");
            }
            if let Some(pin) = source {
                if [
                    pin.app_id,
                    pin.site_id,
                    pin.page_id,
                    pin.form_id,
                    pin.page_version,
                    pin.form_version,
                ]
                .iter()
                .any(|v| !(1..=MAX as u64).contains(v))
                    || pin.app_version == 0
                    || !(1..seq).contains(&pin.published_seq)
                    || c.host
                        .is_some_and(|h| !h.permits(c.w, c.t, pin, actor, actor, None))
                {
                    return Err("Unavailable");
                }
            }
            return Ok(None);
        }
        let target = req.intent.target().ok_or("Unavailable")?;
        let s = self
            .catalog
            .get(&target.workflow_id)
            .filter(|s| !s.closed && s.target == target)
            .ok_or("Unavailable")?;
        match &req.intent {
            Intent::Close { .. } if actor == s.owner => return Ok(None),
            Intent::Withdraw { .. } if s.pledges.contains_key(&actor) => return Ok(None),
            _ => {}
        }
        if !c.admits(s, actor) {
            return Err("Unavailable");
        }
        match &req.intent {
            Intent::Revise { spec, .. } if actor == s.owner => {
                if target.version >= 128 {
                    return Err("VersionLimit");
                }
                spec.validate()?;
                if *spec == s.spec {
                    return Err("NoChange");
                }
            }
            Intent::Pledge { role, units, .. } => s.eligible(actor, role, *units)?,
            Intent::Run { route, .. } => {
                let r = s
                    .spec
                    .routes
                    .iter()
                    .find(|x| &x.key == route)
                    .ok_or("UnknownRoute")?;
                return self.effect(c, s, actor, r, proof).map(Some);
            }
            _ => return Err("Unavailable"),
        }
        Ok(None)
    }

    pub(crate) fn observe(&mut self, w: &World, seq: i64, t: SimTime, event: &Event) -> Result<()> {
        if let Some((actor, at, output, hash)) = self.pending.take() {
            let Event::ActionResolved {
                id,
                intent,
                actions,
            } = event
            else {
                bail!("Composer: missing R6 result")
            };
            ensure!(
                *id == actor
                    && t == at
                    && intent == MARKER
                    && actions.len() == 1
                    && actions[0].ok
                    && actions[0].primitive == output.primitive()
                    && actions[0].minutes == output.minutes()
                    && actions[0].effects.iter().all(|(target, d)| *target == actor
                        && matches!(
                            d,
                            Delta::Life { .. } | Delta::Stat { .. } | Delta::Language { .. }
                        ))
                    && fnv1a(&serde_json::to_vec(event)?) == hash,
                "Composer: wrong R6 result"
            );
        }
        if let Some((id, now)) = self.inspect {
            let span = match event {
                Event::ActionResolved {
                    id: who, actions, ..
                } if id == *who => actions
                    .iter()
                    .fold(0_i64, |v, a| v.saturating_add(a.minutes.max(0))),
                Event::Effects { effects, .. }
                    if effects.iter().any(|(actor, d)| {
                        *actor == id
                            && matches!(d, Delta::Life {record} if matches!(
                                record.as_ref(), life::Change::Calendar {attended:true,..}
                            ))
                    }) =>
                {
                    45
                }
                _ => 0,
            };
            if span > 0 {
                let end = t.0.saturating_add(span);
                let day = now.div_euclid(MIN_PER_DAY) * MIN_PER_DAY;
                let overlap = end
                    .min(day + MIN_PER_DAY)
                    .saturating_sub(t.0.max(day))
                    .max(0);
                self.used_minutes = (self.used_minutes + overlap).min(MIN_PER_DAY);
                if end > now {
                    self.next_conflict = Some(self.next_conflict.map_or(t.0, |prev| prev.min(t.0)));
                }
            }
        }
        let Event::ComposerV1 { record } = event else {
            return Ok(());
        };
        ensure!(
            record.checksum()? == record.checksum,
            "Composer #{seq}: corrupt request"
        );
        let req = &record.request;
        let c = Context { w, t, host: None };
        let effect = self
            .check(&c, req, seq, Some(&record.sources))
            .map_err(|reason| anyhow::anyhow!("Composer #{seq}: {reason}"))?;
        let actor = req.actor;
        match (effect, record.action_checksum) {
            (Some(e), Some(hash)) if e.sources == record.sources => {
                self.pending = Some((actor, t, e.output, hash));
                self.last_use.insert(actor, t);
            }
            (None, None) if record.sources.is_empty() => {}
            _ => bail!("Composer: broken provenance"),
        }
        self.history
            .insert((actor, req.request_id.clone()), *record.clone());
        self.last_at = Some(t);
        if let Intent::Publish { spec, source } = &req.intent {
            self.catalog.insert(
                seq,
                Scheme {
                    owner: actor,
                    source: source.clone(),
                    target: Target {
                        workflow_id: seq,
                        version: 1,
                    },
                    spec: spec.clone(),
                    pledges: Map::new(),
                    closed: false,
                    used: Set::new(),
                },
            );
        } else {
            let target = req.intent.target().expect("checked target");
            let s = self
                .catalog
                .get_mut(&target.workflow_id)
                .expect("checked workflow");
            match &req.intent {
                Intent::Revise { spec, .. } => {
                    s.spec = spec.clone();
                    s.target.version += 1;
                    s.pledges.clear();
                    s.used.clear();
                }
                Intent::Pledge { role, units, .. } => {
                    s.pledges.insert(
                        actor,
                        Pledge {
                            role: role.clone(),
                            units: *units,
                            seq,
                        },
                    );
                }
                Intent::Withdraw { .. } => {
                    s.pledges.remove(&actor);
                }
                Intent::Run { .. } => {
                    s.used.insert(actor);
                }
                Intent::Close { .. } => {
                    s.closed = true;
                    s.pledges.clear();
                }
                _ => unreachable!(),
            }
        }
        Ok(())
    }
    pub(crate) fn finish(&self) -> Result<()> {
        ensure!(self.pending.is_none(), "Composer: truncated result");
        Ok(())
    }
}
