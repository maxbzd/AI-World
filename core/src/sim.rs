//! The scheduler. Time advances from one scheduled moment to the next; nothing happens in
//! between. Residents wake weekly to reflect and plan (the mind decides what to do with their
//! life) and are woken early by shocks. Routine physics (pay, rent, ageing, death) is code.
//!
//! The schedule is never stored: it is a pure function of the clock and each resident's id, so a
//! world reopened from its file continues exactly where it stopped.

use crate::business;
use crate::events::Event;
use crate::judge::Judge;
use crate::mind::{Brain, InboxView, ReflectRequest, ReflectResponse};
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

pub struct Sim {
    pub world: World,
    pub store: Store,
    pub pack: Pack,
    brain: Brain,
    queue: BinaryHeap<Reverse<Task>>,
    /// Message wake-ups already in the queue, so each is queued once.
    queued: BTreeSet<(ResidentId, SimTime)>,
    pub stats: RunStats,
    /// Commit granularity of `run_until`, in simulated days. `None` commits once a month. A smaller
    /// step lets a viewer follow a slow run (real models) and bounds what a failure rolls back.
    pub chunk_days: Option<i64>,
}

fn weekly_phase(id: ResidentId) -> i64 {
    let day = (mix(0xFEED, id as u64) % 7) as i64;
    let minute = (mix(0xBEEF, id as u64) % (14 * 60)) as i64;
    day * MIN_PER_DAY + 7 * 60 + minute
}

fn norm(rng: &mut Rng, mean: f64, sd: f64, lo: f64, hi: f64) -> f32 {
    (mean + sd * rng.normal()).clamp(lo, hi) as f32
}

impl Sim {
    fn new(store: Store, pack: Pack, brain: Brain) -> Sim {
        Sim { world: World::default(), store, pack, brain, queue: BinaryHeap::new(), queued: BTreeSet::new(), stats: RunStats::default(), chunk_days: None }
    }

    /// Creates a new world file with a founding population drawn from the pack's statistics.
    pub fn create(db: &Path, pack: Pack, seed: u64, residents: u32, brain: Brain) -> Result<Sim> {
        let store = Store::create(db)?;
        store.begin()?;
        let mut sim = Sim::new(store, pack, brain);
        let start = sim.pack.start;
        sim.emit(
            start,
            Event::WorldCreated { seed, residents, pack: sim.pack.world.name.clone(), pack_hash: sim.pack.hash, start },
        )?;
        for id in 1..=residents {
            let ev = sim.generate_resident(id);
            sim.emit(start, ev)?;
        }
        sim.store.meta_set("now", &start.0.to_string())?;
        sim.store.commit()?;
        sim.rebuild_queue();
        Ok(sim)
    }

    /// Reopens a world by replaying its event log. Refuses to run on a different data pack.
    pub fn open(db: &Path, pack: Pack, brain: Brain) -> Result<Sim> {
        let store = Store::open(db)?;
        let mut sim = Sim::new(store, pack, brain);
        for (t, ev) in sim.store.load_events()? {
            if let Event::WorldCreated { pack_hash, pack, .. } = &ev {
                if *pack_hash != sim.pack.hash {
                    bail!(
                        "this world was created with data pack '{pack}' (hash {pack_hash:016x}) but the pack on disk has hash {:016x}; \
                         the data changed, so continuing would not be the same world",
                        sim.pack.hash
                    );
                }
            }
            sim.world.apply(t, &ev);
        }
        if let Some(now) = sim.store.meta_get("now")?.and_then(|s| s.parse::<i64>().ok()) {
            sim.world.now = SimTime(now);
        }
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

    fn emit(&mut self, t: SimTime, ev: Event) -> Result<()> {
        self.store.append(t, &ev)?;
        self.world.apply(t, &ev);
        self.stats.events += 1;
        Ok(())
    }

    fn rebuild_queue(&mut self) {
        let now = self.world.now;
        self.queue.clear();
        self.queued.clear();
        self.queue.push(Reverse(Task { at: now.next_monthly(1, 0), kind: TaskKind::MonthStart, id: 0 }));
        self.queue.push(Reverse(Task { at: now.next_monthly(5, 8 * 60), kind: TaskKind::Payday, id: 0 }));
        for id in self.world.alive_ids() {
            let at = now.next_periodic(weekly_phase(id), MIN_PER_WEEK);
            self.queue.push(Reverse(Task { at, kind: TaskKind::Reflect(WakeReason::Weekly), id }));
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
                    return Err(e.context(format!(
                        "run failed in the month after {}; that month was rolled back (model answers already received are kept), reopen the world to continue",
                        self.world.now.date_string()
                    )));
                }
            }
        }
        Ok(self.stats.clone())
    }

    /// Usage counters of the minds, for cost and reliability reports.
    pub fn usage(&self) -> Vec<(String, crate::mind::Usage)> {
        self.brain.usage()
    }

    fn run_inner(&mut self, until: SimTime) -> Result<()> {
        while let Some(Reverse(task)) = self.queue.peek().copied() {
            if task.at > until {
                break;
            }
            self.queue.pop();
            self.world.now = task.at;
            match task.kind {
                TaskKind::MonthStart => {
                    self.month_start(task.at)?;
                    self.queue.push(Reverse(Task { at: task.at.next_monthly(1, 0), ..task }));
                }
                TaskKind::Payday => {
                    self.payday(task.at)?;
                    self.queue.push(Reverse(Task { at: task.at.next_monthly(5, 8 * 60), ..task }));
                }
                TaskKind::Reflect(reason) => {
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

    fn payday(&mut self, t: SimTime) -> Result<()> {
        let net = self.pack.world.demographics.net_wage_ratio;
        let infl = self.pack.inflation_at(t);
        for id in self.world.alive_ids() {
            let r = &self.world.residents[&id];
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
        Ok(())
    }

    fn month_start(&mut self, t: SimTime) -> Result<()> {
        let dem = self.pack.world.demographics.clone();
        let seed = self.world.seed;
        for id in self.world.alive_ids() {
            let (age, health, district, lifestyle, owns_home, last_distress, fitness, energy, mood) = {
                let r = &self.world.residents[&id];
                (r.age(t), r.body.health, r.district.clone(), r.lifestyle, r.owns_home, r.last_distress, r.body.fitness, r.body.energy, r.body.mood)
            };

            // Mortality: Gompertz hazard, worse with poor health.
            let mut rng = Rng::keyed(seed, &[id as u64, t.0 as u64, 0xDEAD]);
            let hazard = dem.mortality_a * libm::exp(dem.mortality_b * age as f64) * (1.0 + (60.0 - health as f64).max(0.0) / 30.0);
            let monthly = 1.0 - libm::pow(1.0 - hazard.min(0.99), 1.0 / 12.0);
            if rng.chance(monthly) {
                self.emit(t, Event::Died { id, cause: "natural causes".into() })?;
                self.stats.deaths += 1;
                continue;
            }

            // Living costs: housing and food, priced from the pack.
            let mut crng = Rng::keyed(seed, &[id as u64, t.0 as u64, 0xC057]);
            let mut housing = 0i64;
            let mut food = 0i64;
            let mut prov = Provenance::Real;
            if !owns_home {
                if let Some(it) = self.pack.item_or_standard("rent_1br_month", lifestyle) {
                    let q = self.pack.quote(it, &district, t, &mut crng);
                    housing += q.minor;
                    prov = prov.worst(q.provenance);
                }
            }
            if let Some(it) = self.pack.item_or_standard("utilities_month", lifestyle) {
                let q = self.pack.quote(it, &district, t, &mut crng);
                housing += q.minor;
                prov = prov.worst(q.provenance);
            }
            if let Some(it) = self.pack.item_or_standard("groceries_week", lifestyle) {
                let q = self.pack.quote(it, &district, t, &mut crng);
                food = q.minor * 4345 / 1000;
                prov = prov.worst(q.provenance);
            }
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
        self.creator_step(t)?;
        Ok(())
    }

    fn reflect(&mut self, t: SimTime, id: ResidentId, reason: WakeReason) -> Result<()> {
        if !self.world.residents.get(&id).map(|r| r.alive).unwrap_or(false) {
            return Ok(());
        }
        // A message wake-up is moot if the resident was woken another way in the meantime.
        if reason == WakeReason::Message {
            self.queued.remove(&(id, t));
            let due = self.world.residents.get(&id).and_then(|r| r.wake_at) == Some(t);
            if !due || self.world.first_unread_at(id).is_none() {
                return Ok(());
            }
        }
        let view = self.world.view(id, t);
        let inbox: Vec<InboxView> = view.inbox.clone();
        let resp = self.brain.reflect(&self.store, &ReflectRequest { view, reason })?;
        self.stats.reflections += 1;
        let ReflectResponse { thought, intents, actions: plans } = resp;
        let intents: Vec<String> = intents.into_iter().take(3).collect();
        self.emit(t, Event::Reflected { id, reason, thought, intents: intents.clone() })?;
        self.sync_wake(id);

        let mut clock = t;
        for (i, intent) in intents.iter().enumerate() {
            let planned: &[Primitive] = plans.get(i).map(|v| v.as_slice()).unwrap_or(&[]);
            let actions = {
                let judge = Judge { pack: &self.pack, brain: &self.brain, store: &self.store };
                judge.resolve(&self.world, id, intent, planned, clock, &inbox)?
            };
            let minutes: i64 = actions.iter().map(|a| a.minutes).sum();
            for a in &actions {
                if a.ok {
                    self.stats.actions_ok += 1;
                } else {
                    self.stats.actions_refused += 1;
                }
            }
            let recipients: BTreeSet<ResidentId> = actions
                .iter()
                .flat_map(|a| a.effects.iter())
                .filter_map(|(_, d)| match d {
                    Delta::Message { to, .. } => Some(*to),
                    _ => None,
                })
                .collect();
            self.emit(clock, Event::ActionResolved { id, intent: intent.clone(), actions })?;
            for to in recipients {
                self.sync_wake(to);
            }
            clock = clock.plus_minutes(minutes);
        }
        Ok(())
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
        let p = &self.pack;
        let dem = &p.world.demographics;
        let mut rng = Rng::keyed(self.world.seed, &[0xB012, id as u64]);

        let bw: Vec<f64> = dem.age_bands.iter().map(|b| b.weight).collect();
        let band = &dem.age_bands[rng.weighted(&bw)];
        let age = rng.range(band.min as i64, band.max as i64 + 1);
        const YEAR_MIN: i64 = 525_960; // 365.25 days
        let born = SimTime(p.start.0 - age * YEAR_MIN - rng.range(0, YEAR_MIN));
        let age_f = age as f64;

        let sex = if rng.chance(dem.female_share) { Sex::Female } else { Sex::Male };
        let first = if sex == Sex::Female { rng.pick(&p.world.names.female) } else { rng.pick(&p.world.names.male) };
        let name = format!("{} {}", first, rng.pick(&p.world.names.surname));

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
        let district = p.world.district[rng.weighted(&dw)].id.clone();

        let elig: Vec<&Profession> = p.professions.iter().filter(|x| x.min_age as i64 <= age && age <= x.max_age as i64).collect();
        let (profession, wage_minor) = if elig.is_empty() {
            (None, 0)
        } else {
            let w: Vec<f64> = elig.iter().map(|x| x.weight).collect();
            let prof = elig[rng.weighted(&w)];
            (Some(prof.id.clone()), uah_to_minor(rng.lognormal(prof.wage_median, prof.wage_sigma)))
        };

        let wage_uah = wage_minor as f64 / 100.0;
        let lifestyle = if wage_uah < dem.standard_wage_uah {
            Tier::Budget
        } else if wage_uah < dem.premium_wage_uah {
            Tier::Standard
        } else {
            Tier::Premium
        };
        let base = wage_minor.max(uah_to_minor(5000.0)) as f64;
        let cash_minor = (base * dem.net_wage_ratio * rng.lognormal(dem.savings_months_median, dem.savings_months_sigma)) as i64;
        let owns_home = rng.chance(dem.homeowner_share);

        Event::Born { id, name, sex, born, traits, body, skill, district, profession, wage_minor, cash_minor, owns_home, lifestyle }
    }
}
