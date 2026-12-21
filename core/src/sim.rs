//! The scheduler. Time advances from one scheduled moment to the next; nothing happens in
//! between. Residents wake weekly to reflect and plan (the mind decides what to do with their
//! life) and are woken early by shocks. Routine physics (pay, rent, ageing, death) is code.
//!
//! The schedule is never stored: it is a pure function of the clock and each resident's id, so a
//! world reopened from its file continues exactly where it stopped.

use crate::business;
use crate::events::Event;
use crate::judge::Judge;
use crate::market::{self, Pick};
use crate::mind::{Brain, DecisionContext, ReflectRequest, ReflectResponse};
use crate::model::*;
use crate::pack::{Pack, Profession, uah_to_minor};
use crate::rng::{Rng, mix};
use crate::social;
use crate::store::Store;
use crate::time::{MIN_PER_DAY, MIN_PER_WEEK, SimTime};
use crate::world::World;
use std::collections::BTreeSet;
use anyhow::{Result, bail};
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::path::Path;

const DISTRESS_COOLDOWN_DAYS: i64 = 60;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum TaskKind {
    MonthStart,
    Payday,
    DistrictMeeting121,
    Meeting,
    Reflect(WakeReason),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct Task {
    at: SimTime,
    kind: TaskKind,
    id: ResidentId,
}

#[derive(Clone, Debug, Default)]
pub struct RunStats {
    pub reflections: u64,
    pub actions_ok: u64,
    pub actions_refused: u64,
    pub deaths: u64,
    pub distress: u64,
    pub events: u64,
}

/// A person to add to the world.
#[derive(Clone, Debug)]
pub struct PersonSpec {
    pub name: String,
    pub sex: Sex,
    pub age: u32,
    pub district: Option<String>,
    pub profession: Option<String>,
    pub cash_uah: Option<f64>,
    pub traits: Option<Traits>,
    /// Free text from the user: who this is.
    pub about: String,
    /// A real person (protected) rather than an invented one.
    pub real: bool,
    pub brief: crate::casting::CastBrief,
}

pub struct Sim {
    pub world: World,
    pub store: Store,
    pub pack: Pack,
    local121_revision: i64,
    local121_scope: Option<String>,
    brain: Brain,
    queue: BinaryHeap<Reverse<Task>>,
    /// Message wake-ups already in the queue, so each is queued once.
    queued: BTreeSet<(ResidentId, SimTime)>,
    /// Residents who already have a weekly reflection in the queue (children join at 14).
    scheduled: BTreeSet<ResidentId>,
    pub stats: RunStats,
    pub reading: social::reading::Reading,
    /// Commit granularity of `run_until`, in simulated days. `None` commits once a month. A smaller
    /// step lets a viewer follow a slow run (real models) and bounds what a failure rolls back.
    pub chunk_days: Option<i64>,
    /// How many upcoming weekly reflections are asked of the models at once, ahead of their turn.
    /// 0 asks one at a time. Answers land in the call cache under the exact request, so the world
    /// that results is the same either way; only the waiting changes.
    pub prefetch: usize,
    /// Soft request ceiling per open session. Zero means unlimited.
    pub decision_limit: u64,
    asked_ahead: BTreeSet<(ResidentId, SimTime)>,
}

/// Children do not reflect: they live with their parents until this age.
const REFLECT_FROM_AGE: u32 = 14;

pub(crate) fn weekly_phase(id: ResidentId) -> i64 {
    let day = (mix(0xFEED, id as u64) % 7) as i64;
    let minute = (mix(0xBEEF, id as u64) % (14 * 60)) as i64;
    day * MIN_PER_DAY + 7 * 60 + minute
}

fn norm(rng: &mut Rng, mean: f64, sd: f64, lo: f64, hi: f64) -> f32 {
    (mean + sd * rng.normal()).clamp(lo, hi) as f32
}

impl Sim {
    fn new(store: Store, pack: Pack, brain: Brain) -> Sim {
        let decision_limit=store.meta_get("decision_limit").ok().flatten().and_then(|v| v.parse().ok()).unwrap_or(0);
        Sim { local121_revision:0,local121_scope:None,reading: social::reading::Reading::from_env(), decision_limit, world: World::default(), store, pack, brain, queue: BinaryHeap::new(), queued: BTreeSet::new(), scheduled: BTreeSet::new(), stats: RunStats::default(), chunk_days: None, prefetch: 0, asked_ahead: BTreeSet::new() }
    }

    /// Creates a new world file with a founding population drawn from the pack's statistics.
    pub fn create(db: &Path, pack: Pack, seed: u64, residents: u32, brain: Brain) -> Result<Sim> {
        Self::create_roster(db, pack, seed, residents, brain, false)
    }

    pub fn create_studio(db: &Path, pack: Pack, seed: u64, residents: u32, brain: Brain) -> Result<Sim> {
        Self::create_roster(db, pack, seed, residents, brain, true)
    }

    fn create_roster(db: &Path, pack: Pack, seed: u64, residents: u32, brain: Brain, studio: bool) -> Result<Sim> {
        let store = Store::create(db)?;
        store.begin()?;
        let mut sim = Sim::new(store, pack, brain);
        let start = sim.pack.start;
        sim.emit(
            start,
            Event::WorldCreated { seed, residents, pack: sim.pack.world.name.clone(), pack_hash: sim.pack.hash, start, home_city: sim.pack.world.home_city.clone() },
        )?;
        for id in 1..=residents {
            let ev = if studio { sim.studio_birth(id) } else { sim.generate_resident(id) };
            sim.emit(start, ev)?;
        }
        sim.store.meta_set("now", &start.0.to_string())?;
        sim.store.commit()?;
        sim.rebuild_queue();
        Ok(sim)
    }

    /// Reopens a world by replaying its event log. Refuses to run on a different data pack.
    pub fn open(db: &Path, pack: Pack, brain: Brain) -> Result<Sim> {
        Self::open_inner(db, pack, brain, false)
    }

    /// Player saves must have a complete journal and clock. Raw, partial
    /// Store fixtures can still use open() without imposing this envelope.
    pub fn open_saved(db: &Path, pack: Pack, brain: Brain) -> Result<Sim> {
        Self::open_inner(db, pack, brain, true)
    }

    fn open_inner(db: &Path, pack: Pack, brain: Brain, saved: bool) -> Result<Sim> {
        let store = Store::open(db)?;
        if saved { store.begin()?; }
        let mut sim = Sim::new(store, pack, brain);
        let mut check = saved.then(|| sim.store.saved_replay()).transpose()?;
        sim.store.visit_events(|seq, t, ev| {
            if let Event::WorldCreated { pack_hash, pack, .. } = &ev {
                if *pack_hash != sim.pack.hash {
                    bail!(
                        "this world was created with data pack '{pack}' (hash {pack_hash:016x}) but the pack on disk has hash {:016x}; \
                         the data changed, so continuing would not be the same world",
                        sim.pack.hash
                    );
                }
            }
            if let Some(check) = &mut check {
                return check.apply(&mut sim.world, seq, t, &ev);
            }
            if let Event::Local121 { record } = &ev {
                crate::local_groups::Ledger::check(&sim.world, t.0, seq, record)?;
            }
            if let Event::ActionResolved { id, actions, .. } = &ev {
                social::reading::check(&sim.world, *id, t, actions)?;
            }
            sim.world.apply(t, &ev);
            Ok(())
        })?;
        if let Some(check) = check {
            check.finish(&mut sim.world)?;
            sim.store.commit()?;
        } else if let Some(now) = sim.store.meta_get("now")?.and_then(|s| s.parse::<i64>().ok()) {
            sim.world.now = SimTime(now);
        }
        sim.local121_revision=sim.store.revision()?;
        sim.rebuild_queue();
        Ok(sim)
    }

    /// Copies the world to a new file, optionally changing the seed so the future diverges.
    pub fn fork(&self, out: &Path, reseed: Option<u64>) -> Result<()> {
        self.store.fork_to(out)?;
        if let Some(seed) = reseed {
            Store::open(out)?.append(self.world.now, &Event::Reseeded { seed })?;
        }
        Ok(())
    }

    pub fn replace_brain(&mut self, brain: Brain) {
        self.brain = brain;
    }

    pub fn set_study_model(&mut self, id: u32, enabled: bool) -> Result<()> {
        if !self.world.residents.contains_key(&id) {
            bail!("Житель не найден");
        }
        if self.world.paths.get(&id).is_some_and(|p|p.study_model) == enabled {
            return Ok(());
        }
        let change = crate::life::Change::StudyModel { enabled };
        self.emit(self.world.now, Event::Effects {
            id, cause: "AI World Lab · формат учёбы".into(),
            effects: vec![(id, crate::life::delta(change))],
        })
    }

    pub fn set_turn(&mut self,id:u32,choice:Option<crate::life::Choice>)->Result<()> {
        let now=self.world.now;
        let Some(r)=self.world.residents.get(&id) else{bail!("Житель не найден")};
        if let Some(c)=&choice{c.validate(&self.world,r,now).map_err(anyhow::Error::msg)?;}
        self.emit(now,Event::Effects{id,cause:"Ход игрока".into(),effects:vec![(id,crate::life::delta(crate::life::Change::Turn{choice}))]})
    }

    fn emit(&mut self, t: SimTime, ev: Event) -> Result<()> {
        self.local121_revision=self.store.append(t, &ev)?;
        self.world.apply(t, &ev);
        if let Event::ActionResolved { id, actions, .. } = &ev {
            for a in actions.iter().filter(|a| a.ok) {
                if let Primitive::Plan { days, .. }
                | Primitive::Review {
                    days, next: Some(_), ..
                } = &a.primitive
                {
                    self.queue.push(Reverse(Task {
                        at: t.plus_days(*days as i64),
                        kind: TaskKind::Reflect(WakeReason::Deadline),
                        id: *id,
                    }));
                }
                for (rid, d) in &a.effects {
                    if let Delta::Life{record}=d {
                        if let crate::life::Change::Calendar{booking:Some(b),..}=record.as_ref(){
                            if b.host==*rid{self.queue.push(Reverse(Task{at:b.when,kind:TaskKind::Meeting,id:*rid}));}
                        }
                    }
                    if let Delta::Message { to, .. } = d {
                        self.sync_wake(*to);
                    }
                }
            }
        }
        self.stats.events += 1;
        Ok(())
    }

    pub(crate) fn rebuild_queue(&mut self) {
        let now = self.world.now;
        self.queue.clear();
        self.queued.clear();
        self.queue.push(Reverse(Task { at: now.next_monthly(1, 0), kind: TaskKind::MonthStart, id: 0 }));
        self.queue.push(Reverse(Task { at: now.next_monthly(5, 8 * 60), kind: TaskKind::Payday, id: 0 }));
        self.scheduled.clear();
        for (&id,p) in &self.world.paths {
            if let Some(b)=p.booking.as_ref().filter(|b|b.host==id&&b.when>now){
                self.queue.push(Reverse(Task{at:b.when,kind:TaskKind::Meeting,id}));
            }
        }
        for id in self.world.alive_ids() {
            if self.world.residents[&id].age(now) < REFLECT_FROM_AGE {
                continue;
            }
            let at = now.next_periodic(weekly_phase(id), MIN_PER_WEEK);
            self.queue.push(Reverse(Task { at, kind: TaskKind::Reflect(WakeReason::Weekly), id }));
            self.scheduled.insert(id);
            if let Some(agenda) = self.world.agendas.get(&id) {
                for p in &agenda.active {
                    if p.due > now {
                        self.queue.push(Reverse(Task {
                            at: p.due,
                            kind: TaskKind::Reflect(WakeReason::Deadline),
                            id,
                        }));
                    }
                }
            }
            self.sync_wake(id);
        }
    }

    /// Queues the resident's pending message wake-up (a property of the world state) once.
    fn sync_wake(&mut self, id: ResidentId) {
        if let Some(w) = self.world.residents.get(&id).and_then(|r| r.wake_at) {
            if self.queued.insert((id, w)) {
                self.queue.push(Reverse(Task { at: w, kind: TaskKind::Reflect(WakeReason::Message), id }));
            }
        }
    }

    /// Runs the world up to and including `until`. All-or-nothing: if anything fails (for example a
    /// model call), nothing from this run is kept and the file stays at its previous state.
    pub fn run_until(&mut self, until: SimTime) -> Result<RunStats> {
        self.stats = RunStats::default();
        // The run is committed one simulated month at a time, so a long and expensive run that
        // fails (rate limit, network) keeps everything before the failing month, and every model
        // answer already paid for is kept in the call cache either way.
        while self.world.now < until {
            let step_end = match self.chunk_days {
                Some(d) => self.world.now.plus_days(d.max(1)),
                None => self.world.now.next_monthly(1, 0),
            };
            let chunk_end = step_end.min(until);
            self.store.begin()?;
            match self.run_inner(chunk_end) {
                Ok(()) => {
                    self.store.meta_set("now", &chunk_end.0.to_string())?;
                    self.store.commit()?;
                }
                Err(e) => {
                    self.store.rollback()?;
                    self.finish_questions();
                    return Err(e.context(format!(
                        "run failed in the month after {}; that month was rolled back (model answers already received are kept), reopen the world to continue",
                        self.world.now.date_string()
                    )));
                }
            }
        }
        self.finish_questions();
        Ok(self.stats.clone())
    }

    /// Files the answers of questions that were asked ahead but not needed.
    fn finish_questions(&mut self) {
        if self.prefetch == 0 {
            return;
        }
        self.asked_ahead.clear();
        if self.store.begin().is_ok() {
            let _ = self.brain.finish_flights(&self.store);
            let _ = self.store.commit();
        }
    }

    /// The player acts as God on people. Committed at once, as an event like any other.
    pub fn god(&mut self, targets: Vec<ResidentId>, ops: Vec<GodOp>, note: &str) -> Result<()> {
        let targets: Vec<ResidentId> = targets.into_iter().filter(|t| self.world.residents.contains_key(t)).collect();
        if targets.is_empty() || ops.is_empty() {
            bail!("nothing to do: no such residents or no operations");
        }
        for op in &ops {
            match op {
                GodOp::Meeting{..} if !(2..=12).contains(&targets.len()) || targets.iter().collect::<BTreeSet<_>>().len()!=targets.len() || targets.iter().any(|id|!self.world.residents[id].alive)=>bail!("Выберите от 2 до 12 живых участников"),
                GodOp::Memory{replace:Some(i),..} if targets.len()!=1 || self.world.residents[&targets[0]].portrait.as_ref().is_none_or(|p|*i>=p.memories.len())=>bail!("Проверьте воспоминание"),
                GodOp::Stipend{uah} if *uah>1_000_000 => bail!("Слишком большая выплата"),
                GodOp::Shock{percent} if *percent>100 => bail!("Проверьте процент"),
                GodOp::Memory{text,..}|GodOp::Meeting{text} if text.trim().is_empty() || text.len()>6000 => bail!("Invalid memory"),
                GodOp::Attention{weeks} if !matches!(*weeks,0|1|2|4) => bail!("Invalid interval"),
                _ => {}
            }
        }
        let t = self.world.now;
        self.store.begin()?;
        let res = self.emit(t, Event::God { targets: targets.clone(), ops, note: note.to_string() });
        match res {
            Ok(()) => self.store.commit()?,
            Err(e) => {
                self.store.rollback()?;
                return Err(e);
            }
        }
        for id in targets {
            self.sync_wake(id);
        }
        Ok(())
    }

    /// Adds a person from real life: the facts are the user's, the portrait is written (by the
    /// casting model, or by rules without one) to fit them. Real people are protected: no romance
    /// counters, crime, serious illness, death or call-up.
    pub fn add_person(&mut self, spec: PersonSpec) -> Result<ResidentId> {
        let name = spec.name.trim().to_string();
        if name.is_empty() || spec.age < 14 || spec.age > 100 {
            bail!("a person needs a name and an age between 14 and 100");
        }
        let id = self.world.residents.keys().next_back().copied().unwrap_or(0) + 1;
        let mut ev = self.generate_resident_in(id, false);
        let now = self.world.now;
        if let Event::Born { name: n, sex, born, district, profession, wage_minor, cash_minor, traits, real, .. } = &mut ev {
            *n = name.clone();
            *sex = spec.sex;
            const YEAR_MIN: i64 = 525_960;
            *born = SimTime(now.0 - spec.age as i64 * YEAR_MIN - (id as i64 * 7919) % YEAR_MIN);
            if let Some(d) = spec.district.as_deref().and_then(|d| self.pack.district(d)) {
                *district = d.id.clone();
            }
            if let Some(p) = spec.profession.as_deref().and_then(|p| self.pack.profession(p)) {
                *profession = Some(p.id.clone());
                *wage_minor = uah_to_minor(p.wage_median);
            }
            if let Some(c) = spec.cash_uah {
                *cash_minor = uah_to_minor(c.max(0.0));
            }
            let t = spec.traits.unwrap_or(*traits);
            *traits = Traits { openness: t.openness.clamp(0.02, 0.98), conscientiousness: t.conscientiousness.clamp(0.02, 0.98), extraversion: t.extraversion.clamp(0.02, 0.98), agreeableness: t.agreeableness.clamp(0.02, 0.98), neuroticism: t.neuroticism.clamp(0.02, 0.98) };
            *real = spec.real;
        }
        self.store.begin()?;
        self.emit(now, ev)?;
        self.store.commit()?;
        // The portrait: written from the user's description. A failing model leaves the person
        // cast later by `cast`; the person is already in the world.
        let r = &self.world.residents[&id];
        let req = crate::casting::CharacterRequest {
            id,
            name: r.name.clone(),
            sex: r.sex,
            age: r.age(now),
            city: r.city.clone(),
            district: r.district.clone(),
            district_name: self.pack.district(&r.district).map(|d| d.name.clone()).unwrap_or_default(),
            profession: r.profession.clone(),
            wage_uah: r.wage_minor as f64 / 100.0,
            cash_uah: r.cash_minor as f64 / 100.0,
            owns_home: r.owns_home,
            traits: r.traits,
            languages: r.languages.iter().map(|(k, v)| (k.clone(), *v)).collect(),
            date: now.date_string(),
            brief: spec.brief,
            about: spec.about.clone(),
        };
        if let Ok(mut portrait) = self.brain.create_character(&self.store, &req) {
            if !spec.about.trim().is_empty() && portrait.biography.len() < 400 {
                portrait.biography = format!("{} {}", spec.about.trim(), portrait.biography);
            }
            self.store.begin()?;
            self.emit(now, Event::Portrait { id, portrait, initial_skill: None })?;
            self.store.commit()?;
        }
        self.schedule_new_teens(now);
        Ok(id)
    }

    /// Gives every living resident without a portrait a full character, written by the casting
    /// model. Each portrait is committed as soon as it exists, so a long casting that fails or is
    /// stopped keeps everyone cast so far and continues where it left off.
    pub fn cast(&mut self, brief: crate::casting::CastBrief, limit: Option<u32>, progress: impl FnMut(u32, u32, &str)) -> Result<u32> {
        self.cast_batch(brief, limit, false, progress)
    }

    pub fn cast_batch(&mut self, brief: crate::casting::CastBrief, limit: Option<u32>, offline: bool, mut progress: impl FnMut(u32, u32, &str)) -> Result<u32> {
        let todo: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && r.portrait.is_none()).map(|r| r.id).collect();
        let total = todo.len() as u32;
        let mut done = 0u32;
        for id in todo {
            if limit.is_some_and(|l| done >= l) {
                break;
            }
            let r = &self.world.residents[&id];
            let req = crate::casting::CharacterRequest {
                id,
                name: r.name.clone(),
                sex: r.sex,
                age: r.age(self.world.now),
                city: r.city.clone(),
                district: r.district.clone(),
                district_name: self.pack.district(&r.district).map(|d| d.name.clone()).unwrap_or_default(),
                profession: r.profession.clone(),
                wage_uah: r.wage_minor as f64 / 100.0,
                cash_uah: r.cash_minor as f64 / 100.0,
                owns_home: r.owns_home,
                traits: r.traits,
                languages: r.languages.iter().map(|(k, v)| (k.clone(), *v)).collect(),
                date: self.world.now.date_string(),
                brief,
                about: String::new(),
            };
            let name = r.name.clone();
            let portrait = if offline { crate::casting::rule_based(&req) } else { self.brain.create_character(&self.store, &req)? };
            let t = self.world.now;
            self.store.begin()?;
            self.emit(t, Event::Portrait { id, portrait, initial_skill: None })?;
            self.store.commit()?;
            done += 1;
            progress(done, total, &name);
        }
        Ok(done)
    }

    /// Usage counters of the minds, for cost and reliability reports.
    pub fn usage(&self) -> Vec<(String, crate::mind::Usage)> {
        self.brain.usage()
    }

    fn try_local121(&mut self,actor:u32,t:i64,action:crate::local_groups::Op)->Result<()>{
        let Some(world)=self.local121_scope.clone() else{return Ok(())};let revision=self.local121_revision;
        let request=crate::local_groups::Request{world,actor,revision,key:format!("sim:{actor}:{revision}"),action};
        if let Ok(record)=crate::local_groups::Ledger::proposed(&self.world,t,revision+1,&request){
            self.emit(SimTime(t),Event::Local121{record:Box::new(record)})?;
        }Ok(())
    }
    fn run_inner(&mut self, until: SimTime) -> Result<()> {
        let scope=self.store.meta_get("local121.scope")?;
        let on=crate::local_groups::enabled(self.store.meta_get("local121.on")?.as_deref(),scope.as_deref())?;
        if scope.is_some() {
            anyhow::ensure!(self.store.revision()?==self.local121_revision,"Мир изменился; откройте его заново");
        }
        self.local121_scope=if on {scope}else{None};
        if self.local121_scope.is_some() {
            for at in self.world.local121.times(self.world.now.0,until.0){self.queue.push(Reverse(Task{at:SimTime(at),kind:TaskKind::DistrictMeeting121,id:0}));}
        }
        while let Some(Reverse(task)) = self.queue.peek().copied() {
            if task.at > until {
                break;
            }
            self.queue.pop();
            self.world.now = task.at;
            match task.kind {
                TaskKind::DistrictMeeting121 => {
                    let t=task.at.0;
                    for (_,meeting,a) in self.world.local121.due(t-1,t) {
                        self.try_local121(a,t,crate::local_groups::Op::Arrive{meeting})?;
                    }
                }
                TaskKind::MonthStart => {
                    self.month_start(task.at)?;
                    self.queue.push(Reverse(Task { at: task.at.next_monthly(1, 0), ..task }));
                }
                TaskKind::Meeting => {
                    if let Some(effects)=crate::life::rendezvous(&self.world,task.id,task.at){
                        self.emit(task.at,Event::Effects{id:task.id,cause:"Встреча".into(),effects})?;
                    }
                }
                TaskKind::Payday => {
                    self.payday(task.at)?;
                    self.queue.push(Reverse(Task { at: task.at.next_monthly(5, 8 * 60), ..task }));
                }
                TaskKind::Reflect(reason) => {
                    if reason == WakeReason::Weekly && self.prefetch > 0 && self.decision_limit==0 {
                        self.top_up_questions(task, until);
                        self.asked_ahead.remove(&(task.id, task.at));
                    }
                    self.reflect(task.at, task.id, reason)?;
                    let alive = self.world.residents.get(&task.id).map(|r| r.alive).unwrap_or(false);
                    if reason == WakeReason::Weekly && alive {
                        let at = task.at.next_periodic(weekly_phase(task.id), MIN_PER_WEEK);
                        self.queue.push(Reverse(Task { at, ..task }));
                    }
                }
            }
        }
        self.world.now = until;
        Ok(())
    }

    /// The bank's month, after wages are paid: interest on deposits, loan instalments, and
    /// defaults after three missed instalments.
    fn bank_step(&mut self, t: SimTime) -> Result<()> {
        let ids: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && (!r.loans.is_empty() || r.deposit_minor > 0)).map(|r| r.id).collect();
        for id in ids {
            let r = &self.world.residents[&id];
            let interest = (r.deposit_minor as f64 * crate::bank::DEPOSIT_APR as f64 / 12.0).round() as i64;
            let mut avail = r.cash_minor.max(0);
            let (mut payments, mut missed) = (vec![], vec![]);
            for l in &r.loans {
                let (i, p) = crate::bank::month_split(l);
                if avail >= i + p {
                    avail -= i + p;
                    payments.push((l.id, i, p));
                } else {
                    missed.push(l.id);
                }
            }
            self.emit(t, Event::BankMonthly { id, deposit_interest_minor: interest, payments, missed })?;
            if self.world.residents[&id].loans.iter().any(|l| l.missed >= 3) {
                self.emit(t, Event::Defaulted { id })?;
            }
        }
        Ok(())
    }

    fn payday(&mut self, t: SimTime) -> Result<()> {
        let net = self.pack.world.demographics.net_wage_ratio;
        let infl = self.pack.inflation_at(t);
        for id in self.world.alive_ids() {
            let r = &self.world.residents[&id];
            if let Some(uah)=r.stipend {
                self.emit(t,Event::Effects{id,cause:"stipend".into(),effects:vec![(id,Delta::Cash{amount:i64::from(uah)*100})]})?;
            }
            let r=&self.world.residents[&id];
            // Employees of a business are paid by it, in the business's monthly step.
            if r.employer.is_some() {
                continue;
            }
            let wage = r.wage_minor;
            if wage > 0 {
                // Wages are stored in base-year money and assumed to keep up with inflation.
                let amount = (wage as f64 * infl * net).round() as i64;
                self.emit(t, Event::Payday { id, amount_minor: amount })?;
            }
        }
        self.bank_step(t)?;
        Ok(())
    }

    /// What a resident pays for housing (rent or a share of it, utilities) and food in the month that
    /// starts at `t`: the same numbers the monthly step charges and the resident is shown.
    pub fn living_costs(&self, id: ResidentId, t: SimTime) -> (i64, i64, Provenance) {
        let dem = &self.pack.world.demographics;
        let r = &self.world.residents[&id];
        let (district, lifestyle, owns_home, city) = (r.district.clone(), r.lifestyle, r.owns_home, r.city.clone());
        let (rent_f, util_f, food_f) = (self.pack.city_rent_level(&city), self.pack.city_price_factor(&city, 0.2), self.pack.city_price_factor(&city, 0.6));
        let mut crng = Rng::keyed(self.world.seed, &[id as u64, t.0 as u64, 0xC057]);
        let mut housing = 0i64;
        let mut food = 0i64;
        let mut prov = Provenance::Real;
        if !owns_home {
            if let Some(it) = self.pack.item_or_standard("rent_1br_month", lifestyle) {
                let q = self.pack.quote(it, &district, t, &mut crng);
                let mut rent = (q.minor as f64 * rent_f).round() as i64;
                // Nobody pays more than about 45% of their pay for a flat on their own: they rent a
                // room, share a flat with others or live in a cheaper place.
                let net_income = r.wage_minor as f64 * self.pack.inflation_at(t) * dem.net_wage_ratio;
                let afford = 0.45 * net_income;
                if afford > 0.0 && rent as f64 > afford {
                    let share = if rent as f64 / 2.0 <= afford { 2.0 } else { 3.0 };
                    rent = (rent as f64 / share).round() as i64;
                }
                housing += rent;
                prov = prov.worst(q.provenance);
            }
        }
        if let Some(it) = self.pack.item_or_standard("utilities_month", lifestyle) {
            let q = self.pack.quote(it, &district, t, &mut crng);
            housing += (q.minor as f64 * util_f).round() as i64;
            prov = prov.worst(q.provenance);
        }
        if let Some(it) = self.pack.item_or_standard("groceries_week", lifestyle) {
            let q = self.pack.local_quote(&city, it, &district, t, &mut crng, food_f);
            food = q.minor * 4345 / 1000;
            prov = prov.worst(q.provenance);
        }
        (housing, food, prov)
    }

    /// The money picture a person carries in their head: pay, payday, regular costs, savings, debts.
    pub fn finance_lines(&self, id: ResidentId, t: SimTime) -> Vec<String> {
        let Some(r) = self.world.residents.get(&id) else { return vec![] };
        if r.age(t) < 18 {
            return vec![];
        }
        let (y, m, _) = t.ymd();
        let month_start = SimTime::from_ymd(y, m, 1);
        let (housing, food, _) = self.living_costs(id, month_start);
        let dem = &self.pack.world.demographics;
        let infl = self.pack.inflation_at(t);
        let net = r.wage_minor as f64 * infl * dem.net_wage_ratio / 100.0;
        let uah = |minor: i64| minor as f64 / 100.0;
        let mut v = vec![];
        let nextpay = t.next_monthly(5, 8 * 60);
        if net > 0.0 {
            let who = match r.employer.and_then(|b| self.world.businesses.get(&b)) {
                Some(b) => format!("from {}", b.name),
                None => "from your employer (or pension)".to_string(),
            };
            v.push(format!("Income: about {:.0} UAH a month after tax {who}; next payday {}.", net, nextpay.date_string()));
        } else {
            v.push("Income: no regular pay.".to_string());
        }
        let home = if r.owns_home { "you own your flat, so housing is only utilities".to_string() } else { "you rent".to_string() };
        let costs = uah(housing + food);
        let minus_loans = crate::bank::monthly_payments(r);
        v.push(format!("Regular costs: about {:.0} UAH a month for housing ({home}) and food, charged on the 1st{}.", costs, if minus_loans > 0 { format!("; loan payments {:.0} UAH a month on top", uah(minus_loans)) } else { String::new() }));
        let left = net - costs - uah(minus_loans);
        if net > 0.0 {
            v.push(format!("So a month leaves you about {:+.0} UAH before any other spending; cash on hand {:.0} UAH covers {} of regular costs.", left, uah(r.cash_minor), {
                let per = (costs + uah(minus_loans) - net).max(0.0);
                if per <= 0.0 { "all".to_string() } else { format!("{:.1} months", (uah(r.cash_minor).max(0.0) / per).min(99.0)) }
            }));
        }
        if r.cash_minor < 0 {
            v.push(format!("You are overdrawn by {:.0} UAH.", -uah(r.cash_minor)));
        }
        v
    }

    fn month_start(&mut self, t: SimTime) -> Result<()> {
        self.world.price_level = self.pack.inflation_at(t);
        self.schedule_new_teens(t);
        let dem = self.pack.world.demographics.clone();
        let seed = self.world.seed;
        for id in self.world.alive_ids() {
            let (age, health, last_distress, fitness, energy, mood) = {
                let r = &self.world.residents[&id];
                (r.age(t), r.body.health, r.last_distress, r.body.fitness, r.body.energy, r.body.mood)
            };

            // Mortality: Gompertz hazard, worse with poor health.
            let mut rng = Rng::keyed(seed, &[id as u64, t.0 as u64, 0xDEAD]);
            let hazard = dem.mortality_a * libm::exp(dem.mortality_b * age as f64) * (1.0 + (60.0 - health as f64).max(0.0) / 30.0);
            // Serious illness kills: untreated cancer and heart disease most of all, and a body with
            // no health left does not last.
            let now_r = &self.world.residents[&id];
            let mut ill = 0.0;
            for c in &now_r.conditions {
                let tr = crate::health::treated(c, t);
                ill += match (c.kind.as_str(), tr) {
                    ("cancer", false) => 0.012 * c.severity as f64,
                    ("cancer", true) => 0.003 * c.severity as f64,
                    ("heart_disease", false) => 0.004 * c.severity as f64,
                    ("heart_disease", true) => 0.001 * c.severity as f64,
                    _ => 0.0,
                };
            }
            if health < 15.0 {
                ill += 0.04;
            }
            if now_r.deployed {
                ill += 0.004;
            }
            let hazard = hazard + ill;
            let monthly = if now_r.real { 0.0 } else { 1.0 - libm::pow(1.0 - hazard.min(0.99), 1.0 / 12.0) };
            if rng.chance(monthly) {
                let cause = if self.world.residents[&id].deployed && rng.chance(0.7) { "killed in action" } else { "natural causes" };
                self.emit(t, Event::Died { id, cause: cause.into() })?;
                self.stats.deaths += 1;
                self.estate(t, id)?;
                self.bequeath(t, id)?;
                continue;
            }
            // Minors live at their parents' expense.
            if age < 18 && self.world.residents[&id].mother.is_some_and(|p| self.world.residents.get(&p).is_some_and(|x| x.alive)) {
                continue;
            }

            // Living costs: housing and food, priced from the pack.
            let (housing, food, prov) = self.living_costs(id, t);
            self.emit(t, Event::LivingCosts { id, amount_minor: housing + food, housing_minor: housing, food_minor: food, provenance: prov })?;

            let cash = self.world.residents[&id].cash_minor;
            let money_stress = if cash < 0 { -5.0 } else { 0.0 };
            self.emit(
                t,
                Event::Effects {
                    id,
                    cause: "monthly_drift".into(),
                    effects: vec![
                        (id, Delta::Stat { stat: Stat::Fitness, d: -1.0 }),
                        (id, Delta::Stat { stat: Stat::Energy, d: (70.0 - energy) * 0.5 }),
                        (id, Delta::Stat { stat: Stat::Mood, d: (50.0 - mood) * 0.15 + money_stress }),
                    ],
                },
            )?;
            let _ = fitness;

            // A resident in debt is woken early to rethink their situation.
            let cooled = last_distress.map(|d| t.0 - d.0 >= DISTRESS_COOLDOWN_DAYS * MIN_PER_DAY).unwrap_or(true);
            if cash < 0 && cooled {
                self.emit(t, Event::Distress { id })?;
                self.stats.distress += 1;
                self.queue.push(Reverse(Task { at: t, kind: TaskKind::Reflect(WakeReason::Distress), id }));
            }
        }
        self.business_step(t)?;
        self.consumption_step(t)?;
        self.creator_step(t)?;
        self.legal_step(t)?;
        self.couple_step(t)?;
        self.family_step(t)?;
        self.study_step(t)?;
        self.health_step(t)?;
        self.law_step(t)?;
        self.work_step(t)?;
        self.assets_step(t)?;
        self.group_step(t)?;
        self.history_step(t)?;
        self.market_close(t)?;
        Ok(())
    }

    // Background weeks run the same action pipeline with the local mind.
    fn over_limit(&self)->bool {
        self.decision_limit>0 && self.usage().iter().map(|(_,u)|u.calls).sum::<u64>()>=self.decision_limit
    }

    fn local_week(&self, id:ResidentId, t:SimTime)->bool {
        let Some(r)=self.world.residents.get(&id) else {return false};
        let weeks = r.attention.unwrap_or(1);
        weeks == 0 || (weeks > 1 && r.unread().next().is_none()
            && (t.0.div_euclid(MIN_PER_WEEK)+i64::from(id)).rem_euclid(i64::from(weeks)) != 0)
    }

    fn can_reflect(&self, id: ResidentId, t: SimTime) -> bool {
        self.world.residents.get(&id).map(|r| r.alive && r.age(t) >= REFLECT_FROM_AGE && !r.deployed && !r.jail_until.is_some_and(|u| u > t)).unwrap_or(false)
    }

    /// Keeps the questions of the next `prefetch` weekly reflections on their way to the models.
    /// Each is built once, from the world as it is when it enters the window, and asked on its own
    /// thread; different providers answer side by side and each provider's rate limit still
    /// applies. When a resident's turn comes the answer is usually waiting. If something that
    /// happened in between changes what the resident sees, the request differs, misses, and is
    /// asked in turn, so a wrong guess costs one extra call and never changes what happens.
    fn top_up_questions(&mut self, current: Task, until: SimTime) {
        let mut tasks = vec![current];
        let mut rest: Vec<Task> = self.queue.iter().map(|r| r.0).filter(|t| t.at <= until && t.kind == TaskKind::Reflect(WakeReason::Weekly)).collect();
        rest.sort();
        tasks.extend(rest.into_iter().take(self.prefetch.saturating_sub(1)));
        let (saved_price, saved_now) = (self.world.price_level, self.world.now);
        for t in &tasks {
            if self.world.paths.get(&t.id).is_some_and(|p|p.pending.is_some()) || self.local_week(t.id,t.at) || !self.asked_ahead.insert((t.id, t.at)) || !self.can_reflect(t.id, t.at) {
                continue;
            }
            self.world.now = t.at;
            self.world.price_level = self.pack.inflation_at(t.at);
            let mut view = self.reflection_view(t.id, t.at, WakeReason::Weekly);
            if self.brain.allows_lookup(t.id, WakeReason::Weekly) {
                view.lookup = Some(String::new());
            }
            let _ = self.brain.start_reflect(
                &self.store,
                ReflectRequest {
                    view,
                    reason: WakeReason::Weekly,
                },
            );
        }
        self.world.price_level = saved_price;
        self.world.now = saved_now;
    }

    fn reflection_view(&self, id: ResidentId, t: SimTime, reason: WakeReason) -> crate::mind::ResidentView {
        let mut view = self.full_view(id, t);
        if reason == WakeReason::Weekly && view.age >= 18 {
            self.world.initiatives.recall_work(&mut view, t);
        }
        view
    }

    /// What a resident sees: the world's view plus what only the scheduler knows (the law and the money picture).
    fn full_view(&self, id: ResidentId, t: SimTime) -> crate::mind::ResidentView {
        let mut view = self.world.view_at(id, t, self.reading.rule.is_some());
        crate::beliefs::inform(&self.world.residents[&id], &mut view);
        if let Some(path)=self.world.paths.get(&id){
            let tr=&mut view.traits;
            tr.conscientiousness=(tr.conscientiousness+path.ambition/160.-path.fatigue/400.).clamp(0.,1.);
            tr.extraversion=(tr.extraversion+path.company/400.-path.fatigue/600.).clamp(0.,1.);
        }
        view.essence.push_str(&format!("\n{}",crate::life::context(&self.world,&self.world.residents[&id],t)));
        let me = &self.world.residents[&id];
        let income = crate::bank::net_income(me, self.pack.world.demographics.net_wage_ratio, self.pack.inflation_at(t));
        let payment = crate::bank::annuity(3_000_000, crate::bank::CONSUMER_APR, 12);
        view.options = Some(crate::mind::DecisionOptions {
            can_ask_raise: crate::judge::raise_block(me, t).is_none() && me.wage_minor < crate::judge::wage_cap(&self.pack, me),
            can_buy_home: !me.owns_home && me.city == self.pack.world.home_city && self.pack.district(&me.district).is_some(),
            can_borrow_30k: crate::bank::refusal(me, t, income, payment, 0.4).is_none(),
        });
        let portrait = me.portrait.as_ref();
        let empty = crate::agenda::Agenda::default();
        let agenda = self.world.agendas.get(&id).unwrap_or(&empty);
        view.recalled = agenda.recall(&view, portrait.map_or(&[], |p| p.memories.as_slice()), t);
        if let Some(person) = portrait {
            for secret in person.secrets.iter().take(8) {
                view.essence.push_str(&format!("\nPrivate, unknown to others: {}",secret.chars().take(300).collect::<String>()));
            }
        }
        view.destinations = crate::legal::destinations(&self.pack, &self.world.residents[&id], t, 8);
        view.finance = self.finance_lines(id, t);
        if let Some(catalog) = self.pack.city_catalog.get(&me.city) {
            let levels = ["groceries_week", "transit_pass_month", "gym_membership_month", "cinema_ticket"]
                .iter().filter_map(|key| catalog.prices.get(*key).map(|v|
                    format!("{key} {:.0}", v.uah * self.pack.inflation_at(t))))
                .collect::<Vec<_>>();
            if !levels.is_empty() {
                view.finance.push(format!("Local standard prices, approximate UAH: {}. Food already budgeted.", levels.join(", ")));
            }
        }
        view.move_plan = self.world.residents[&id].move_plan.as_deref().and_then(|c| crate::legal::next_step(&self.pack, &self.world.residents[&id], c, t));
        view
    }

    /// (questions asked ahead, how many of the answers were used).
    pub fn prefetch_stats(&self) -> (u64, u64) {
        self.brain.spec_stats()
    }

    fn reflect(&mut self, t: SimTime, id: ResidentId, reason: WakeReason) -> Result<()> {
        let weekly=reason==WakeReason::Weekly;
        let player=if weekly{self.world.paths.get(&id).and_then(|p|p.pending.clone())}else{None};
        if !self.can_reflect(id, t) {
            if player.is_some(){ self.set_turn(id,None)?; }
            return Ok(());
        }
        if self.local121_scope.is_some(){
            if self.world.local121.busy.get(&id).is_some_and(|v|*v>t.0){return Ok(())}
            if weekly && let Some(op)=self.world.local121.answer(&self.world,id,t.0){self.try_local121(id,t.0,op)?;}
        }
        self.world.price_level = self.pack.inflation_at(t);
        if reason == WakeReason::Deadline {
            if !self
                .world
                .agendas
                .get(&id)
                .is_some_and(|a| a.active.iter().any(|p| p.due == t))
            {
                return Ok(());
            }
            while self
                .queue
                .peek()
                .is_some_and(|r| r.0.id == id && r.0.at == t && r.0.kind == TaskKind::Reflect(reason))
            {
                self.queue.pop();
            }
        }
        // A message wake-up is moot if the resident was woken another way in the meantime.
        if reason == WakeReason::Message {
            self.queued.remove(&(id, t));
            let due = self.world.residents.get(&id).and_then(|r| r.wake_at) == Some(t);
            if !due || self.world.first_unread_at(id).is_none() {
                return Ok(());
            }
        }
        let view = self.reflection_view(id, t, reason);
        let context = DecisionContext { inbox: view.inbox.clone(), destinations: view.destinations.clone(), move_plan: view.move_plan.clone(), finance: view.finance.clone() };
        let background = self.over_limit() || self.world.residents[&id].attention == Some(0)
            || (reason == WakeReason::Weekly && self.local_week(id,t));
        let local = background.then(|| Brain::new(Box::new(crate::mock::MockMind), crate::mind::CacheMode::Record));
        let mind = local.as_ref().unwrap_or(&self.brain);
        let mut req = ReflectRequest { view, reason };
        if mind.allows_lookup(id, reason) {
            req.view.lookup = Some(String::new());
        }
        let (mut resp,mut source) = if let Some(c)=&player {
            (ReflectResponse{lookup:None,thought:format!("Мой выбор — {}",c.label()),intents:vec![c.label()],actions:vec![vec![c.primitive()]]},"player".to_string())
        }else{mind.reflect_with_source(&self.store, &req)?};
        let mut lookup = None;
        if let Some(query) = resp.lookup.take().filter(|_| req.view.lookup.is_some()) {
            if !self.over_limit() {
                req.view.recalled = crate::recall::search(&self.store, &self.world, &req.view, t, &query)?;
                req.view.lookup = Some(query.clone());
                lookup = Some(query);
                (resp,source) = mind.reflect_with_source(&self.store, &req)?;
            } else {
                resp.thought = "Вернусь к этому позже.".into();
            }
        }
        let offline = source == "mock-v1";
        if weekly && player.is_none() && offline {
            crate::initiative_runtime::offline(&self.world, &req.view, t, &mut resp);
        }
        if weekly {
            let effects=crate::life::week(&self.world,&self.world.residents[&id],t);
            self.emit(t,Event::Effects{id,cause:"Ритм недели".into(),effects})?;
        }
        // A free-text plan can become a study session during decomposition. Settle
        // optional routines only after all the resident's explicit plans are known.
        let allow_routine = weekly && player.is_none() && resp.intents.len() < 3
            && !resp.actions.iter().flatten().any(|p| matches!(p,
                Primitive::Leisure { .. } | Primitive::SpendTime { activity: Activity::Study, .. }));
        let recalled = req
            .view
            .recalled
            .iter()
            .take(3)
            .map(|s| s.chars().take(160).collect())
            .collect();
        self.stats.reflections += 1;
        let ReflectResponse {
            thought,
            intents,
            actions: plans,
            ..
        } = resp;
        let intents: Vec<String> = intents.into_iter().take(3).collect();
        self.emit(
            t,
            Event::Reflected {
                id,
                reason,
                thought,
                recalled,
                lookup,
                source: Some(source),
                intents: intents.clone(),
            },
        )?;
        self.sync_wake(id);

        let mut clock = t;
        for (i, intent) in intents.iter().enumerate() {
            let planned: &[Primitive] = plans.get(i).map(|v| v.as_slice()).unwrap_or(&[]);
            let mut actions = {
                let judge = Judge { pack: &self.pack, brain: local.as_ref().unwrap_or(&self.brain), store: &self.store };
                judge.resolve(&self.world, id, intent, planned, clock, &context)?
            };
            if let (Some(c),Some(a))=(&player,actions.first_mut()){
                let entry=crate::life::Entry{at:t,activity:c.activity.clone(),subject:c.subject.clone(),note:a.note.clone(),minutes:a.minutes,change:a.effects.iter().find_map(|(_,d)|match d{
                    Delta::Life{record}=>match record.as_ref(){crate::life::Change::Session{entry,..}=>Some(entry.change),_=>None},_=>None
                }).unwrap_or_default()};
                a.effects.push((id,crate::life::delta(crate::life::Change::Played{entry})));
            }
            let minutes: i64 = actions.iter().map(|a| a.minutes).sum();
            for a in &actions {
                if a.ok {
                    self.stats.actions_ok += 1;
                } else {
                    self.stats.actions_refused += 1;
                }
            }
            self.emit(clock, Event::ActionResolved { id, intent: intent.clone(), actions })?;
            clock = clock.plus_minutes(minutes);
        }
        if allow_routine && clock < t.plus_days(1) {
            let me = &self.world.residents[&id];
            if let Some(mut action) = crate::life::free_time(&self.world, me, clock, t.plus_days(1)) {
                let intent = crate::identity::routine(&self.store, &self.world, me, clock, offline, &mut action)?;
                let minutes = action.minutes;
                self.emit(clock, Event::ActionResolved { id, intent, actions: vec![action] })?;
                clock = clock.plus_minutes(minutes);
                self.stats.actions_ok += 1;
            }
        }
        if weekly && offline && player.is_none() && self.reading.rule.is_some() {
            let judge = Judge { pack: &self.pack, brain: local.as_ref().unwrap_or(&self.brain), store: &self.store };
            if let Some((at, event)) = self.reading.after_plans(&self.world, id, t, clock, judge, &context)? {
                self.emit(at, event)?;
                self.stats.actions_ok += 1;
            }
        }
        Ok(())
    }

    /// Owned property and vehicles have their month: values move, tenants pay or leave, cars burn fuel,
    /// wear out, break down and now and then crash.
    fn assets_step(&mut self, t: SimTime) -> Result<()> {
        let cfg = self.pack.assets.clone();
        let seed = self.world.seed;
        let infl = self.pack.inflation_at(t);
        let infl_prev = self.pack.inflation_at(t.plus_days(-30)).max(0.01);
        let drift = libm::log(infl / infl_prev);
        let ids: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && (!r.properties.is_empty() || !r.vehicles.is_empty())).map(|r| r.id).collect();
        for id in ids {
            let r = &self.world.residents[&id];
            let mut rng = Rng::keyed(seed, &[id as u64, t.0 as u64, 0xA55E7]);
            let mut fx: Vec<(ResidentId, Delta)> = vec![];
            let (mut income, mut costs) = (0i64, 0i64);
            let mut notes: Vec<String> = vec![];
            let level_home = |city: &str| crate::assets::home_price_level(&self.pack, city);
            let _ = level_home;
            for p in &r.properties {
                let value = ((p.value_minor as f64) * libm::exp(drift + 0.002 + 0.01 * rng.normal())).round() as i64;
                fx.push((id, Delta::PropertyValue { id: p.id, value_minor: value }));
                let kind = cfg.property(&p.kind);
                let (upkeep, tax) = kind.map(|k| (k.upkeep_year, k.tax_year)).unwrap_or((0.007, 0.001));
                costs += (value as f64 * (upkeep + tax) / 12.0).round() as i64;
                if p.rent_minor > 0 {
                    let rent = ((p.rent_minor as f64) * value as f64 / (p.value_minor.max(1)) as f64).round() as i64;
                    if p.vacant_months > 0 {
                        fx.push((id, Delta::PropertyRent { id: p.id, rent_minor: rent, vacant_months: p.vacant_months - 1 }));
                    } else {
                        let net = (rent as f64 * (1.0 - cfg.agent_fee_rent) * (1.0 - cfg.rent_income_tax)).round() as i64;
                        income += net;
                        if rng.chance(cfg.vacancy_monthly) {
                            let gap = 1 + rng.range(0, 3) as u32;
                            fx.push((id, Delta::PropertyRent { id: p.id, rent_minor: rent, vacant_months: gap }));
                            notes.push(format!("the tenant of property #{} moved out; empty for about {gap} months", p.id));
                        } else {
                            fx.push((id, Delta::PropertyRent { id: p.id, rent_minor: rent, vacant_months: 0 }));
                        }
                    }
                }
            }
            let city_lvl = crate::assets::car_price_level(&self.pack, &r.city);
            let mut insure = r.cash_minor > 0;
            let mut cash_left = r.cash_minor + income - costs;
            for v in &r.vehicles {
                let Some(vc) = cfg.vehicle(&v.class) else { continue };
                let age = v.age(t);
                let km_month = (vc.km_per_year / 12.0 * rng.lognormal(1.0, 0.2)).round();
                let km = v.km + km_month as u32;
                let fuel = km_month * vc.fuel_l_per_100 / 100.0 * cfg.fuel_price_per_litre * 100.0 * infl * self.pack.city_price_factor(&r.city, 0.5);
                let insurance = if insure { cfg.insurance_year * 100.0 * infl * city_lvl / 12.0 } else { 0.0 };
                let service = vc.service_year_frac * v.new_price_minor as f64 / 12.0 * (1.0 + 0.04 * age);
                let serviced = cash_left > 0 || fuel + service < cash_left.abs() as f64 * 0.0;
                let wear = (0.005 + 0.0003 * age) * if serviced { 0.55 } else { 1.6 };
                let mut cond = (v.condition as f64 - wear).clamp(0.05, 1.0);
                let growth = infl / self.pack.inflation_at(v.bought_at).max(0.01);
                let mut value = (v.new_price_minor as f64 * growth * crate::assets::value_factor(&cfg, age, km as f64, vc.km_per_year, cond)).round() as i64;
                let mut spent = fuel + insurance + if serviced { service } else { 0.0 };
                // A repair now and then, more often as the car ages and wears.
                if rng.chance((cfg.breakdown_base_monthly + 0.004 * age + 0.03 * (1.0 - cond)).min(0.3)) {
                    let cost = value as f64 * (0.03 + 0.09 * rng.f64()) + 800.0 * 100.0 * infl;
                    spent += cost;
                    cond = (cond + 0.06).min(1.0);
                    notes.push(format!("car #{} broke down; the repair cost {:.0} UAH", v.id, cost / 100.0));
                }
                // An accident: the car is damaged; without insurance the other party's repairs are on the driver.
                if rng.chance(cfg.accident_monthly * if v.insured { 1.0 } else { 1.3 }) {
                    let frac = 0.04 + 0.3 * rng.f64();
                    let own = value as f64 * frac;
                    let other = if rng.chance(0.5) { own * 0.8 } else { 0.0 };
                    let third = if v.insured { 0.0 } else { other };
                    spent += own + third;
                    cond = (cond - frac * 0.4).max(0.05);
                    value = (value as f64 * (1.0 - frac * 0.3)).round() as i64;
                    fx.push((id, Delta::Stat { stat: Stat::Mood, d: -5.0 }));
                    if rng.chance(0.1) {
                        fx.push((id, Delta::Stat { stat: Stat::Health, d: -(5.0 + 10.0 * rng.f64()) as f32 }));
                    }
                    notes.push(format!("a road accident with car #{}: repairs cost {:.0} UAH{}", v.id, (own + third) / 100.0, if v.insured { "" } else { " (no insurance: the other driver's damage too)" }));
                }
                costs += spent.round() as i64;
                cash_left -= spent.round() as i64;
                insure = cash_left > 0;
                fx.push((id, Delta::VehicleUpdate { id: v.id, value_minor: value, km, condition: cond as f32, insured: insure }));
            }
            if !r.vehicles.is_empty() {
                fx.push((id, Delta::Stat { stat: Stat::Mood, d: 0.5 }));
            }
            fx.push((id, Delta::Cash { amount: income - costs }));
            for n in notes {
                fx.push((id, Delta::Remember { text: format!("{}: {n}", t.date_string()) }));
            }
            self.emit(t, Event::Effects { id, cause: "assets".into(), effects: fx })?;
        }
        Ok(())
    }

    /// A resident does something now, as if they had decided it: judged by the same rules, recorded as an action.
    /// Used by tests and by tools that act for a person.
    pub fn act_now(&mut self, id: ResidentId, intent: &str, prims: Vec<Primitive>, t: SimTime) -> Result<Vec<crate::model::ResolvedAction>> {
        self.world.price_level = self.pack.inflation_at(t);
        let view = self.full_view(id, t);
        let context = DecisionContext { inbox: view.inbox.clone(), destinations: view.destinations.clone(), move_plan: view.move_plan.clone(), finance: view.finance.clone() };
        let actions = {
            let judge = Judge { pack: &self.pack, brain: &self.brain, store: &self.store };
            judge.resolve(&self.world, id, intent, &prims, t, &context)?
        };
        self.store.begin()?;
        self.emit(t, Event::ActionResolved { id, intent: intent.to_string(), actions: actions.clone() })?;
        self.store.commit()?;
        Ok(actions)
    }

    /// Each open business has its month: sales, costs, wages, payouts; then it may close.
    fn business_step(&mut self, t: SimTime) -> Result<()> {
        let ids: Vec<BusinessId> = self.world.businesses.values().filter(|b| b.open).map(|b| b.id).collect();
        let seed = self.world.seed;
        for id in ids {
            let mut rng = Rng::keyed(seed, &[0xB125, id as u64, t.0 as u64]);
            let res = business::month(&self.pack, &self.world, &self.world.businesses[&id], t, &mut rng);
            self.emit(
                t,
                Event::BusinessMonthly {
                    id,
                    revenue_minor: res.revenue_minor,
                    costs_minor: res.costs_minor,
                    profit_minor: res.profit_minor,
                    wages: res.wages,
                    dividends: res.dividends,
                    reputation_d: res.reputation_d,
                },
            )?;
            if let Some(reason) = business::closure_reason(&self.pack, &self.world.businesses[&id], &mut rng) {
                self.emit(t, Event::BusinessClosed { id, reason })?;
            }
        }
        Ok(())
    }

    /// Applications are decided, permits renewed or lost, visitors sent home, languages absorbed.
    /// Clubs meet: a few pairs of members spend time together each month.
    fn group_step(&mut self, t: SimTime) -> Result<()> {
        let seed = self.world.seed;
        let ids: Vec<u32> = self.world.groups.keys().copied().collect();
        for gid in ids {
            let alive: Vec<ResidentId> = self.world.groups[&gid].members.iter().copied().filter(|m| self.world.residents.get(m).is_some_and(|r| r.alive && r.age(t) >= 14)).collect();
            if alive.len() < 2 {
                continue;
            }
            let mut rng = Rng::keyed(seed, &[gid as u64, t.0 as u64, 0x6A0]);
            let n = (alive.len() / 2).clamp(1, 4);
            let mut pairs = vec![];
            for _ in 0..n {
                let a = alive[rng.range(0, alive.len() as i64) as usize];
                let b = alive[rng.range(0, alive.len() as i64) as usize];
                if a != b {
                    pairs.push((a.min(b), a.max(b)));
                }
            }
            self.emit(t, Event::GroupMonthly { group: gid, pairs })?;
        }
        Ok(())
    }

    /// What the real history does to people this month: the quarantine and the war weigh on the
    /// mood, and from March 2022 men of fighting age are called up.
    fn history_step(&mut self, t: SimTime) -> Result<()> {
        let lock = crate::history::lockdown(t);
        let war = crate::history::war(t);
        if lock <= 0.0 && !war {
            return Ok(());
        }
        let seed = self.world.seed;
        let ids: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && r.age(t) >= 14).map(|r| r.id).collect();
        for id in ids {
            let r = &self.world.residents[&id];
            let in_ua = self.pack.country_of_city(&r.city) == "UA";
            let mut mood = -3.0 * lock as f32;
            if war && in_ua {
                mood -= 5.0;
            }
            let mob = if in_ua && !r.deployed { crate::history::mobilization_chance(r, t) } else { 0.0 };
            let mut rng = Rng::keyed(seed, &[id as u64, t.0 as u64, 0x3A8]);
            let mut effects = vec![];
            if mood.abs() > 0.01 {
                effects.push((id, Delta::Stat { stat: Stat::Mood, d: mood }));
            }
            if mob > 0.0 && rng.chance(mob) {
                effects.push((id, Delta::Mobilize));
            }
            if !effects.is_empty() {
                self.emit(t, Event::Effects { id, cause: if effects.iter().any(|(_, d)| matches!(d, Delta::Mobilize)) { "mobilized".into() } else { "history".into() }, effects })?;
            }
        }
        Ok(())
    }

    /// Creative works: progress on the one in the making, takings of the published ones.
    fn work_step(&mut self, t: SimTime) -> Result<()> {
        let seed = self.world.seed;
        let infl = self.pack.inflation_at(t);
        let ids: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && !r.works.is_empty()).map(|r| r.id).collect();
        for id in ids {
            let r = self.world.residents[&id].clone();
            for w in &r.works {
                let Some(k) = crate::works::kind(&w.kind) else { continue };
                let mut rng = Rng::keyed(seed, &[id as u64, w.id as u64, t.0 as u64, 0x3081]);
                match w.published {
                    None => {
                        let finished = if w.months_left <= 1 {
                            let iq = r.portrait.as_ref().map(|p| p.mind.intelligence as f64).unwrap_or(50.0);
                            let q = 0.45 * crate::life::effective(&self.world,&r,crate::life::creative_field(&w.kind),t) as f64 + 0.25 * iq + 18.0 * r.traits.openness as f64 + 12.0 * r.traits.conscientiousness as f64 + 12.0 * rng.normal();
                            Some(q.clamp(5.0, 99.0) as f32)
                        } else {
                            None
                        };
                        self.emit(t, Event::WorkMonthly { id, work: w.id, income_minor: 0, finished_quality: finished })?;
                    }
                    Some(p) => {
                        let age_m = ((t.0 - p.0) as f64 / (30.44 * 1440.0)).max(0.0);
                        let q = (w.quality as f64 / 50.0).powi(2);
                        let reach = (1.0 + r.followers as f64 / 2000.0).sqrt();
                        let luck = rng.lognormal(1.0, 0.6) * if rng.chance(0.015) { 20.0 } else { 1.0 };
                        let income = (k.income_uah * 100.0 * infl * q * reach * libm::pow(k.decay, age_m) * luck).round() as i64;
                        if income >= 100 {
                            self.emit(t, Event::WorkMonthly { id, work: w.id, income_minor: income, finished_quality: None })?;
                        }
                    }
                }
            }
        }
        Ok(())
    }

    /// Release from prison, and crimes that come to light.
    fn law_step(&mut self, t: SimTime) -> Result<()> {
        let infl = self.pack.inflation_at(t);
        let seed = self.world.seed;
        let ids: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && (r.jail_until.is_some() || !r.unsolved.is_empty())).map(|r| r.id).collect();
        for id in ids {
            let r = &self.world.residents[&id];
            if r.jail_until.is_some_and(|u| u <= t) {
                self.emit(t, Event::Effects { id, cause: "released".into(), effects: vec![(id, Delta::Release)] })?;
            }
            let r = &self.world.residents[&id];
            let unsolved = r.unsolved.clone();
            let prior = r.record.len() as u32;
            for (i, kind) in unsolved.iter().enumerate() {
                let mut rng = Rng::keyed(seed, &[id as u64, t.0 as u64, i as u64, 0x1A77]);
                if rng.chance(0.04) {
                    let (fine, months) = crate::law::sentence(kind, prior, &mut rng);
                    let fine_minor = (fine * 100.0 * infl).round() as i64;
                    self.emit(t, Event::Effects { id, cause: "investigation".into(), effects: vec![(id, Delta::Convict { kind: kind.clone(), fine_minor, prison_months: months, from_unsolved: true })] })?;
                    break;
                }
            }
        }
        Ok(())
    }

    /// Illness: new conditions, healing, worsening; what the body and mood pay.
    fn health_step(&mut self, t: SimTime) -> Result<()> {
        let seed = self.world.seed;
        let ids: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive).map(|r| r.id).collect();
        for id in ids {
            let r = &self.world.residents[&id];
            let mut rng = Rng::keyed(seed, &[id as u64, t.0 as u64, 0x4EA1]);
            let (mut ended, mut worsened) = (vec![], vec![]);
            let (mut health_d, mut mood_d, mut energy_d) = (0.0f32, 0.0f32, 0.0f32);
            for c in &r.conditions {
                let Some(k) = crate::health::kind(&c.kind) else { continue };
                let tr = crate::health::treated(c, t);
                let heal = if tr { k.heal_treated } else { k.heal_untreated };
                if !k.chronic && rng.chance(heal) {
                    ended.push(c.kind.clone());
                    continue;
                }
                // Chronic and serious conditions drain less while under care.
                let drain = k.drain * c.severity as f32 * if tr { if k.chronic { 0.3 } else { 0.5 } } else { 1.0 };
                health_d -= drain;
                energy_d -= drain * 1.5;
                mood_d -= if c.kind == "depression" { 8.0 } else { drain * 0.8 };
                if c.kind == "depression" {
                    energy_d -= 6.0;
                }
                // Left alone, a serious illness gets worse now and then.
                if !tr && c.severity < 3 && !matches!(c.kind.as_str(), "cold") && rng.chance(0.12) {
                    worsened.push(c.kind.clone());
                }
            }
            let new = crate::health::onsets(r, t, &mut rng);
            if new.is_empty() && ended.is_empty() && worsened.is_empty() && r.conditions.is_empty() {
                continue;
            }
            self.emit(t, Event::HealthMonthly { id, new, ended, worsened, health_d, mood_d, energy_d })?;
        }
        Ok(())
    }

    /// Children turning fourteen start to think for themselves.
    pub(crate) fn schedule_new_teens(&mut self, t: SimTime) {
        let teens: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && r.age(t) >= REFLECT_FROM_AGE && !self.scheduled.contains(&r.id)).map(|r| r.id).collect();
        for id in teens {
            let at = t.next_periodic(weekly_phase(id), MIN_PER_WEEK);
            self.queue.push(Reverse(Task { at, kind: TaskKind::Reflect(WakeReason::Weekly), id }));
            self.scheduled.insert(id);
        }
    }

    /// Conceptions, births and what children cost their parents.
    fn family_step(&mut self, t: SimTime) -> Result<()> {
        let seed = self.world.seed;
        // Births first: whoever is due.
        let due: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && r.pregnant.is_some_and(|(d, _)| d <= t)).map(|r| r.id).collect();
        for mom in due {
            let next = self.world.residents.keys().next_back().copied().unwrap_or(0) + 1;
            let ev = self.generate_child(next, mom, t);
            self.emit(t, ev)?;
        }
        // Conceptions: couples with a woman of childbearing age.
        let couples: Vec<(ResidentId, ResidentId)> = self
            .world
            .residents
            .values()
            .filter(|r| r.alive && !r.real && r.sex == Sex::Female && r.pregnant.is_none() && r.marital.paired() && (18..=44).contains(&r.age(t)))
            .filter_map(|r| r.partner.map(|p| (r.id, p)))
            .filter(|(_, p)| self.world.residents.get(p).is_some_and(|x| x.alive && x.sex == Sex::Male))
            .collect();
        for (mom, dad) in couples {
            let (m, d) = (&self.world.residents[&mom], &self.world.residents[&dad]);
            let kids = m.children.len() as f64;
            let fertility = (1.0 - (m.age(t) as f64 - 27.0).max(0.0) / 20.0).clamp(0.05, 1.0);
            let plan = match (m.family_plan, d.family_plan) {
                (FamilyPlan::Avoid, _) | (_, FamilyPlan::Avoid) => 0.03,
                (FamilyPlan::Want, _) | (_, FamilyPlan::Want) => 1.6,
                _ => 0.35,
            };
            let p = (0.15 * fertility * plan / (1.0 + 0.6 * kids)).min(0.5);
            let mut rng = Rng::keyed(seed, &[mom as u64, t.0 as u64, 0xBABE]);
            if rng.chance(p) {
                let due = t.plus_days(274);
                self.emit(t, Event::Effects { id: mom, cause: "conception".into(), effects: vec![(mom, Delta::Pregnant { due, father: dad })] })?;
            }
        }
        // What children cost: shared by the parents who are alive.
        let infl = self.pack.inflation_at(t);
        let kids: Vec<(ResidentId, Vec<ResidentId>)> = self
            .world
            .residents
            .values()
            .filter(|c| c.alive && c.age(t) < 18)
            .map(|c| (c.id, [c.mother, c.father].into_iter().flatten().filter(|p| self.world.residents.get(p).is_some_and(|x| x.alive)).collect::<Vec<_>>()))
            .filter(|(_, parents)| !parents.is_empty())
            .collect();
        for (_, parents) in kids {
            // About 4,500 UAH a month per child in 2019 prices (food, clothes, school, care): an estimate.
            let share = (4500.0 * 100.0 * infl / parents.len() as f64).round() as i64;
            for p in parents {
                self.emit(t, Event::ChildCosts { id: p, amount_minor: share })?;
            }
        }
        Ok(())
    }

    fn generate_child(&self, id: ResidentId, mom: ResidentId, t: SimTime) -> Event {
        let m = &self.world.residents[&mom];
        let dad = m.pregnant.map(|(_, f)| f).and_then(|f| self.world.residents.get(&f));
        let mut rng = Rng::keyed(self.world.seed, &[id as u64, mom as u64, 0xC41D]);
        let sex = if rng.chance(0.512) { Sex::Male } else { Sex::Female };
        let (mut fnames, mut mnames, snames) = self.name_pool(&m.city);
        // Children get the first names of their own generation (the newborn lists), not their parents'.
        if let Some(sc) = self.pack.start_cities.iter().find(|s| s.city == m.city && m.city != self.pack.world.home_city) {
            if !sc.born_female.is_empty() && !sc.born_male.is_empty() {
                fnames = &sc.born_female;
                mnames = &sc.born_male;
            }
        }
        let first = if sex == Sex::Female { rng.pick(fnames) } else { rng.pick(mnames) };
        let family = dad.map(|d| d.name.as_str()).unwrap_or(m.name.as_str());
        let mut surname = family.split(' ').next_back().unwrap_or("").to_string();
        if surname.is_empty() {
            surname = rng.pick(snames).clone();
        }
        let mix = |a: f32, b: f32, rng: &mut Rng| ((a + b) / 2.0 + (norm(rng, 0.0, 0.12, -0.3, 0.3))).clamp(0.02, 0.98);
        let d = dad.unwrap_or(m);
        let traits = Traits {
            openness: mix(m.traits.openness, d.traits.openness, &mut rng),
            conscientiousness: mix(m.traits.conscientiousness, d.traits.conscientiousness, &mut rng),
            extraversion: mix(m.traits.extraversion, d.traits.extraversion, &mut rng),
            agreeableness: mix(m.traits.agreeableness, d.traits.agreeableness, &mut rng),
            neuroticism: mix(m.traits.neuroticism, d.traits.neuroticism, &mut rng),
        };
        let body = Body {
            health: norm(&mut rng, 96.0, 3.0, 70.0, 100.0),
            energy: norm(&mut rng, 80.0, 6.0, 50.0, 100.0),
            fitness: norm(&mut rng, 70.0, 8.0, 40.0, 100.0),
            appearance: ((m.body.appearance + d.body.appearance) / 2.0 + norm(&mut rng, 0.0, 8.0, -20.0, 20.0)).clamp(5.0, 99.0),
            mood: 80.0,
        };
        let languages: std::collections::BTreeMap<String, f32> = m.languages.iter().filter(|(_, v)| **v >= 0.5).map(|(k, v)| (k.clone(), (*v * 0.9).min(1.0))).collect();
        Event::Born {
            id,
            name: format!("{first} {surname}"),
            sex,
            born: t,
            traits,
            body,
            skill: 0.0,
            district: m.district.clone(),
            profession: None,
            occupation: None,
            wage_minor: 0,
            cash_minor: 0,
            owns_home: false,
            lifestyle: m.lifestyle,
            citizenship: m.citizenship.clone(),
            languages,
            mother: Some(mom),
            father: m.pregnant.map(|(_, f)| f),
            real: false,
            city: Some(m.city.clone()),
        }
    }

    /// What a person leaves behind goes to the partner and the children (parents if there are
    /// none): cash and deposits less debts.
    /// Property, the home and vehicles of the dead go to the partner, else the oldest living adult child, else a parent;
    /// with no heir they are lost.
    fn bequeath(&mut self, t: SimTime, id: ResidentId, ) -> Result<()> {
        let r = &self.world.residents[&id];
        if r.properties.is_empty() && r.vehicles.is_empty() && !r.owns_home {
            return Ok(());
        }
        let alive = |x: &ResidentId| self.world.residents.get(x).is_some_and(|y| y.alive && *x != id);
        let heir = r
            .partner
            .filter(alive)
            .or_else(|| r.children.iter().copied().filter(alive).filter(|k| self.world.residents[k].age(t) >= 18).min_by_key(|k| self.world.residents[k].born))
            .or_else(|| [r.mother, r.father].into_iter().flatten().find(alive));
        if let Some(to) = heir {
            let (properties, vehicles): (Vec<u32>, Vec<u32>) = (r.properties.iter().map(|p| p.id).collect(), r.vehicles.iter().map(|v| v.id).collect());
            self.emit(t, Event::Bequest { from: id, to, properties, vehicles, home: r.owns_home })?;
        }
        Ok(())
    }

    fn estate(&mut self, t: SimTime, id: ResidentId) -> Result<()> {
        let r = &self.world.residents[&id];
        let net = r.cash_minor.max(0) + r.deposit_minor - r.loans.iter().map(|l| l.principal_minor).sum::<i64>();
        if net <= 0 {
            return Ok(());
        }
        let alive = |x: &ResidentId| self.world.residents.get(x).is_some_and(|y| y.alive && *x != id);
        let partner = r.partner.filter(alive);
        let kids: Vec<ResidentId> = r.children.iter().copied().filter(alive).collect();
        let parents: Vec<ResidentId> = [r.mother, r.father].into_iter().flatten().filter(alive).collect();
        let mut transfers: Vec<(ResidentId, i64)> = vec![];
        let (partner_share, rest) = match (partner, kids.is_empty()) {
            (Some(_), true) => (net, 0),
            (Some(_), false) => (net / 2, net - net / 2),
            (None, _) => (0, net),
        };
        if let Some(p) = partner {
            transfers.push((p, partner_share));
        }
        let others = if !kids.is_empty() { kids } else if partner.is_none() { parents } else { vec![] };
        if !others.is_empty() && rest > 0 {
            let each = rest / others.len() as i64;
            for h in &others {
                transfers.push((*h, each));
            }
        }
        if !transfers.is_empty() {
            self.emit(t, Event::Estate { from: id, transfers })?;
        }
        Ok(())
    }

    /// Students pay tuition and move a month closer to the diploma; those who cannot pay drop out.
    fn study_step(&mut self, t: SimTime) -> Result<()> {
        let infl = self.pack.inflation_at(t);
        let ids: Vec<ResidentId> = self.world.residents.values().filter(|r| r.alive && r.studying.is_some()).map(|r| r.id).collect();
        for id in ids {
            let r = &self.world.residents[&id];
            let tuition = (r.studying.as_ref().map(|s| s.tuition_month_minor).unwrap_or(0) as f64 * infl).round() as i64;
            if r.cash_minor < tuition {
                self.emit(t, Event::Effects { id, cause: "could not pay tuition".into(), effects: vec![(id, Delta::DropOut)] })?;
            } else {
                self.emit(t, Event::StudyMonthly { id, tuition_minor: tuition })?;
            }
        }
        Ok(())
    }

    /// A couple's month: how often they were together (a count), and whether they drift apart.
    fn couple_step(&mut self, t: SimTime) -> Result<()> {
        let pairs: Vec<(ResidentId, ResidentId)> = self
            .world
            .residents
            .values()
            .filter(|r| r.alive && r.marital.paired())
            .filter_map(|r| r.partner.filter(|p| *p > r.id).map(|p| (r.id, p)))
            .filter(|(a, b)| self.world.residents.get(b).is_some_and(|x| x.alive && x.partner == Some(*a)))
            .collect();
        for (a, b) in pairs {
            let (ra, rb) = (&self.world.residents[&a], &self.world.residents[&b]);
            let married = ra.marital == Marital::Married;
            let age = (ra.age(t) + rb.age(t)) as f64 / 2.0;
            let mood = ((ra.body.mood + rb.body.mood) / 2.0) as f64;
            let vitality = ((ra.body.health + rb.body.health + ra.body.energy + rb.body.energy) / 400.0) as f64;
            let calm = 1.0 - 0.25 * (ra.traits.neuroticism + rb.traits.neuroticism) as f64 / 2.0;
            let close = (ra.relations.get(&b).copied().unwrap_or(0.0) + rb.relations.get(&a).copied().unwrap_or(0.0)) as f64 / 2.0;
            let mean = (if married { 5.0 } else { 6.0 }) * (1.0 - ((age - 30.0) / 60.0).clamp(0.0, 0.7)) * (mood / 60.0).clamp(0.4, 1.3) * vitality.clamp(0.4, 1.1) * calm * (0.6 + 0.6 * close.max(0.0));
            let mut rng = Rng::keyed(self.world.seed, &[a as u64, b as u64, t.0 as u64, 0xC0AB]);
            let times = (mean + mean.sqrt() * rng.normal()).round().max(0.0) as u32;
            if times>0 && crate::life::willingness(&self.world,ra,rb,t){
                self.emit(t, Event::CoupleMonth { a, b, times })?;
            }
            // Drifting apart: cool relationships end, more easily when only dating.
            let hazard = if close < 0.15 { if married { 0.04 } else { 0.14 } } else if married { 0.004 } else { 0.015 };
            if rng.chance(hazard) {
                self.emit(t, Event::Effects { id: a, cause: "drifted apart".into(), effects: vec![(a, Delta::Uncouple { with: b })] })?;
            }
        }
        Ok(())
    }

    /// The exchange's month-end close: every open company gets a share price from its value.
    fn market_close(&mut self, t: SimTime) -> Result<()> {
        let prices: Vec<(BusinessId, i64)> = self.world.businesses.values().filter(|b| b.open).map(|b| (b.id, crate::exchange::price_minor(b))).collect();
        if !prices.is_empty() {
            self.emit(t, Event::Quotes { prices })?;
        }
        Ok(())
    }

    fn legal_step(&mut self, t: SimTime) -> Result<()> {
        if self.pack.migration.cities.is_empty() {
            return Ok(());
        }
        let seed = self.world.seed;
        for id in self.world.alive_ids() {
            let r = self.world.residents[&id].clone();
            // A man in the army has no paperwork to lose while he serves.
            if r.age(t) < 18 || r.deployed {
                continue;
            }
            let country = self.pack.country_of_city(&r.city).to_string();

            // 1. Decisions.
            for case in r.cases.iter().filter(|c| c.open && c.decide_at <= t) {
                let mut rng = Rng::keyed(seed, &[id as u64, case.id as u64, 0xCA5E]);
                let approved = rng.chance(case.chance as f64);
                let (mut permit, mut visa, mut citizenship) = (None, None, None);
                let note = if approved {
                    match case.kind.as_str() {
                        "visa" => {
                            let stay = self.pack.visa_rule(&r.citizenship, &case.country, t).map(|x| x.stay_days).filter(|d| *d > 0).unwrap_or(90);
                            visa = Some(Visa { country: case.country.clone(), until: t.plus_days(180), stay_days: stay });
                            format!("visa to {} granted", case.country)
                        }
                        "citizenship" => {
                            citizenship = Some(case.country.clone());
                            format!("citizenship of {} granted", case.country)
                        }
                        _ => {
                            let path = self.pack.migration.paths.iter().find(|p| p.id == case.path);
                            permit = Some(Permit {
                                country: case.country.clone(),
                                path: case.path.clone(),
                                kind: path.map(|p| p.kind.clone()).unwrap_or_default(),
                                since: t,
                                until: t.plus_days(730),
                                allows_work: path.map(|p| p.allows_work).unwrap_or(true),
                                years_to_citizenship: path.map(|p| p.years_to_citizenship as f32).unwrap_or(0.0),
                            });
                            format!("residence permit for {} granted ({})", case.country, case.path)
                        }
                    }
                } else {
                    format!("the {} application ({}) was refused", case.kind, case.path)
                };
                self.emit(t, Event::CaseDecided { id, case: case.id, approved, note, permit, visa, citizenship })?;
            }

            // 2. A permit running out is renewed when the resident has a life there, else lost.
            let r = self.world.residents[&id].clone();
            if let Some(p) = r.permit.clone().filter(|p| p.until <= t.plus_days(31)) {
                let lives_there = country == p.country;
                let settled = r.employer.is_some() || r.profession.is_some() || r.cash_minor > uah_to_minor(300_000.0);
                if lives_there && settled && p.until > t {
                    let renewed = Permit { until: p.until.plus_days(730), ..p };
                    self.emit(t, Event::CaseDecided { id, case: 0, approved: true, note: "residence permit renewed".into(), permit: Some(renewed), visa: None, citizenship: None })?;
                } else if p.until <= t {
                    let (city, district) = self.return_target(&r);
                    self.emit(t, Event::StatusLost { id, reason: "the residence permit expired".into(), city, district })?;
                    continue;
                }
            }
            // 3. A visitor must leave when the allowed stay ends.
            if let Some(until) = self.world.residents[&id].visitor_until {
                if until <= t {
                    let (city, district) = self.return_target(&self.world.residents[&id].clone());
                    self.emit(t, Event::StatusLost { id, reason: "the permitted stay ended and there was no permit".into(), city, district })?;
                    continue;
                }
            }
            // 4. Living in a language teaches it, faster with a job among its speakers.
            let r = self.world.residents[&id].clone();
            if country != r.citizenship {
                if let Some(lang) = self.pack.country(&country).and_then(|k| k.languages.first()).cloned() {
                    let d = if r.employer.is_some() || r.profession.is_some() { 0.035 } else { 0.02 };
                    self.emit(t, Event::Effects { id, cause: "immersion".into(), effects: vec![(id, Delta::Language { lang, d })] })?;
                }
            }
        }
        Ok(())
    }

    /// Where a resident who may no longer stay is sent: their home city.
    fn return_target(&self, r: &crate::world::Resident) -> (String, String) {
        let home = self.pack.city(&r.home_city);
        let district = match home {
            Some(c) if c.id == self.pack.world.home_city => self.pack.world.district[0].id.clone(),
            Some(c) => c.districts.first().cloned().unwrap_or_else(|| "center".into()),
            None => self.pack.world.district[0].id.clone(),
        };
        (r.home_city.clone(), district)
    }

    /// Everyone's routine purchases (eating out, coffee, a haircut...) flow to local businesses, or
    /// to the world outside, by the same choice rule as any other purchase.
    fn consumption_step(&mut self, t: SimTime) -> Result<()> {
        if self.pack.routines.is_empty() {
            return Ok(());
        }
        let infl = self.pack.inflation_at(t);
        let seed = self.world.seed;
        for id in self.world.alive_ids() {
            if self.world.residents[&id].age(t) < 18 {
                continue;
            }
            let (city, district, lifestyle, mut cash, away) = {
                let r = &self.world.residents[&id];
                (r.city.clone(), r.district.clone(), r.lifestyle, r.cash_minor, r.away_now(t).is_some())
            };
            if away {
                continue; // on a trip: shopping at home is suspended
            }
            let mut purchases: std::collections::BTreeMap<BusinessId, i64> = std::collections::BTreeMap::new();
            let mut outside = 0i64;
            for (k, leaf) in self.pack.routine_leaves.iter().enumerate() {
                let Some(leaf) = leaf else { continue };
                let Some(cat) = self.pack.category(leaf) else { continue };
                let routine = &self.pack.routines[k];
                let mean = match lifestyle {
                    Tier::Budget => routine.visits_budget,
                    Tier::Standard => routine.visits_standard,
                    Tier::Premium => routine.visits_premium,
                };
                let mut rng = Rng::keyed(seed, &[id as u64, t.0 as u64, 0xC045, k as u64]);
                let visits = ((mean * rng.lognormal(1.0, 0.35)).round() as u32).min(40);
                for _ in 0..visits {
                    let pick = market::choose_seller(&self.pack, &self.world, &city, &district, leaf, &mut rng);
                    let price = match &pick {
                        Pick::Business { price_base_minor, .. } => (*price_base_minor as f64 * infl).round() as i64,
                        Pick::Outside => (self.pack.category_price_base_minor(cat, 0.5, &district) * self.pack.city_price_factor(&city, cat.tradable) * infl * rng.lognormal(1.0, cat.sigma * 0.5)).round() as i64,
                    };
                    if cash < price {
                        continue;
                    }
                    cash -= price;
                    match pick {
                        Pick::Business { id: bid, .. } => *purchases.entry(bid).or_default() += price,
                        Pick::Outside => outside += price,
                    }
                }
            }
            if !purchases.is_empty() || outside > 0 {
                self.emit(t, Event::Consumption { id, purchases: purchases.into_iter().collect(), outside_minor: outside })?;
            }
        }
        Ok(())
    }

    /// Creators with a large enough audience that keeps posting are paid by sponsors.
    fn creator_step(&mut self, t: SimTime) -> Result<()> {
        let infl = self.pack.inflation_at(t);
        let cutoff = t.plus_days(-30);
        for id in self.world.alive_ids() {
            let followers = self.world.residents[&id].followers;
            let recent = self.world.posts.iter().filter(|p| p.author == id && p.at >= cutoff).count() as u32;
            let amount = social::creator_income_minor(&self.pack.social, followers, recent, infl);
            if amount > 0 {
                self.emit(t, Event::CreatorIncome { id, amount_minor: amount, followers })?;
            }
        }
        Ok(())
    }

    /// The birth lottery for the founding population: everything is drawn from the pack's statistics.
    fn generate_resident(&self, id: ResidentId) -> Event {
        self.generate_resident_in(id, true)
    }

    /// First, last and family names the people of a city carry (the pack's own for the home city).
    fn name_pool(&self, city: &str) -> (&Vec<String>, &Vec<String>, &Vec<String>) {
        match self.pack.start_cities.iter().find(|s| s.city == city) {
            Some(s) if city != self.pack.world.home_city => (&s.female, &s.male, &s.surname),
            _ => {
                let n = &self.pack.world.names;
                (&n.female, &n.male, &n.surname)
            }
        }
    }

    /// The city a founding resident starts in, drawn from the start shares (a separate stream, so the
    /// draws for the home city stay the same as in a one-city world).
    fn start_city_of(&self, id: ResidentId) -> Option<&crate::pack::StartCity> {
        let mut rng = Rng::keyed(self.world.seed, &[0x5C17, id as u64]);
        let u = rng.f64();
        let mut acc = 0.0;
        for s in &self.pack.start_cities {
            acc += s.share;
            if u < acc {
                return Some(s);
            }
        }
        None
    }

    pub(crate) fn generate_resident_in(&self, id: ResidentId, spread: bool) -> Event {
        let p = &self.pack;
        let away = if spread { self.start_city_of(id) } else { None };
        let dem = &p.world.demographics;
        let mut rng = Rng::keyed(self.world.seed, &[0xB012, id as u64]);

        let bw: Vec<f64> = dem.age_bands.iter().map(|b| b.weight).collect();
        let band = &dem.age_bands[rng.weighted(&bw)];
        let age = rng.range(band.min as i64, band.max as i64 + 1);
        const YEAR_MIN: i64 = 525_960; // 365.25 days
        let born = SimTime(p.start.0 - age * YEAR_MIN - rng.range(0, YEAR_MIN));
        let age_f = age as f64;

        let sex = if rng.chance(dem.female_share) { Sex::Female } else { Sex::Male };
        let (fnames, mnames, snames) = match away {
            Some(s) => (&s.female, &s.male, &s.surname),
            None => (&p.world.names.female, &p.world.names.male, &p.world.names.surname),
        };
        let first = if sex == Sex::Female { rng.pick(fnames) } else { rng.pick(mnames) };
        let name = format!("{} {}", first, rng.pick(snames));

        let traits = Traits {
            openness: norm(&mut rng, 0.5, 0.17, 0.02, 0.98),
            conscientiousness: norm(&mut rng, 0.5, 0.17, 0.02, 0.98),
            extraversion: norm(&mut rng, 0.5, 0.17, 0.02, 0.98),
            agreeableness: norm(&mut rng, 0.5, 0.17, 0.02, 0.98),
            neuroticism: norm(&mut rng, 0.5, 0.17, 0.02, 0.98),
        };
        let body = Body {
            health: norm(&mut rng, 95.0 - age_f * 0.3, 5.0, 35.0, 100.0),
            energy: norm(&mut rng, 70.0, 8.0, 30.0, 100.0),
            fitness: norm(&mut rng, 55.0 - age_f * 0.2, 12.0, 5.0, 95.0),
            appearance: norm(&mut rng, 50.0, 14.0, 5.0, 95.0),
            mood: norm(&mut rng, 55.0, 10.0, 10.0, 95.0),
        };
        let skill = norm(&mut rng, 20.0 + 0.6 * (age_f - 18.0).clamp(0.0, 30.0), 8.0, 0.0, 100.0);

        let dw: Vec<f64> = p.world.district.iter().map(|d| d.weight).collect();
        let district = match away.and_then(|s| p.city(&s.city)).filter(|c| !c.districts.is_empty()) {
            Some(c) => match p.city_catalog.get(&c.id).filter(|d| !d.districts.is_empty()) {
                Some(data) => {
                    let weights: Vec<_> = c.districts.iter().map(|d| data.districts[d] as f64).collect();
                    c.districts[rng.weighted(&weights)].clone()
                }
                None => rng.pick(&c.districts).clone(),
            },
            None => p.world.district[rng.weighted(&dw)].id.clone(),
        };
        let wage_level = away.map(|s| p.city_wage_level(&s.city)).unwrap_or(1.0);

        let elig: Vec<&Profession> = p.professions.iter().filter(|x| x.min_age as i64 <= age && age <= x.max_age as i64).collect();
        let (profession, wage_minor) = if elig.is_empty() {
            (None, 0)
        } else {
            let w: Vec<f64> = elig.iter().map(|x| x.weight).collect();
            let prof = elig[rng.weighted(&w)];
            let median = away.map_or(prof.wage_median, |s| p.local_wage(&s.city, prof));
            (Some(prof.id.clone()), uah_to_minor(rng.lognormal(median, prof.wage_sigma)))
        };

        // Lifestyle thresholds are Kyiv wages: compare a foreign wage with what it would be at home.
        let wage_uah = wage_minor as f64 / 100.0 / wage_level;
        let lifestyle = if wage_uah < dem.standard_wage_uah {
            Tier::Budget
        } else if wage_uah < dem.premium_wage_uah {
            Tier::Standard
        } else {
            Tier::Premium
        };
        let base = wage_minor.max(uah_to_minor(5000.0)) as f64;
        let cash_minor = (base * dem.net_wage_ratio * rng.lognormal(dem.savings_months_median, dem.savings_months_sigma)) as i64;
        // Pensioners mostly own the flat they got decades ago; the young mostly rent or live with family.
        let home_share = away.map(|s| s.homeowner_share).unwrap_or(dem.homeowner_share);
        let own_p = if age >= 60 {
            if away.is_some() { (home_share * 1.4).min(0.9) } else { home_share.max(0.9) }
        } else if age < 26 {
            home_share * 0.5
        } else {
            home_share
        };
        let owns_home = rng.chance(own_p);

        // Mother tongues of a Kyiv resident, and a school-grade smattering of English.
        let mut languages = std::collections::BTreeMap::new();
        let citizenship;
        if let Some(s) = away {
            for (lang, [lo, hi]) in &s.languages {
                let v = lo + (hi - lo) * rng.f64();
                let v = if lang == "en" { v * (1.0 - age_f / 150.0) } else { v };
                languages.insert(lang.clone(), v.clamp(0.0, 1.0) as f32);
            }
            citizenship = s.citizenship.clone();
        } else {
            languages.insert("uk".to_string(), 0.9 + 0.1 * rng.f64() as f32);
            languages.insert("ru".to_string(), (0.6 + 0.4 * rng.f64()) as f32);
            languages.insert("en".to_string(), ((0.05 + 0.5 * rng.f64()) * (1.0 - age_f / 120.0)).max(0.0) as f32);
            citizenship = "UA".to_string();
        }

        Event::Born { id, name, sex, born, traits, body, skill, district, profession, occupation: None, wage_minor, cash_minor, owns_home, lifestyle, citizenship, languages, mother: None, father: None, real: false, city: away.map(|s| s.city.clone()) }
    }
}
