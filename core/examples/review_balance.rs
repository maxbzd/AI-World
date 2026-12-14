//! MockMind only. Replay real weekly decisions to measure eligibility before choice.
use aiworld_core::{
    discovery::{Action, Cost, Domain, Method, Status},
    events::Event,
    initiatives::{Stage, Track},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive, WakeReason},
    pack::Pack,
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::{Context, Result, ensure};
use clap::Parser;
use serde::Serialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Parser)]
struct Args {
    #[arg(long, default_value_t = 31)]
    seed: u64,
    #[arg(long, default_value_t = 1)]
    worlds: u32,
    #[arg(long, default_value_t = 120)]
    people: u32,
}

// Same as the private initiative_runtime::domain, including on the unmodified base.
// Mapping a field is not evidence that an author is allowed or willing to register it.
fn domain(field: &str) -> Option<Domain> {
    match field {
        "transport" | "driving" | "navigation" | "logistics" => Some(Domain::Transit),
        "music" | "singing" => Some(Domain::Acoustics),
        "engineering" | "electronics" => Some(Domain::Energy),
        "teaching" | "learning" | "mentoring" => Some(Domain::Education),
        _ => None,
    }
}

#[derive(Default, Serialize)]
struct Spend {
    count: usize,
    minutes: i64,
    minor: i64,
    energy: i64,
}

impl Spend {
    fn add(&mut self, cost: Cost) {
        self.count += 1;
        self.minutes += cost.minutes;
        self.minor += cost.minor;
        self.energy += i64::from(cost.energy);
    }
}

#[derive(Default, Serialize)]
struct Access {
    turns: usize,
    eligible: usize,
    refused: usize,
}

impl Access {
    fn sample(&mut self, valid: bool) {
        self.turns += 1;
        self.eligible += usize::from(valid);
    }
    fn missing(&self) -> &'static str {
        if self.refused > 0 {
            "judge_refused"
        } else if self.turns == 0 {
            "no_turn"
        } else if self.eligible == 0 {
            "ineligible"
        } else {
            "not_chosen"
        }
    }
}

#[derive(Default)]
struct Audit {
    register: BTreeMap<u32, Access>,
    review: BTreeMap<u32, Access>,
    participants: BTreeSet<u32>,
    checks: BTreeSet<(u32, u32)>,
    registrations: Spend,
    reviews: Spend,
    repeats: Spend,
    settled: Spend,
    reopened: usize,
    other: usize,
    leisure: usize,
}

impl Audit {
    // A snapshot at the real decision time, not end-of-year eligibility and not a
    // synthetic poll of the initial population. Never inspect a proposed result.
    fn weekly(&mut self, w: &World, who: u32) {
        let eligible = |a: &Action| w.discovery.validate(w, who, 120, a).is_ok();
        let view = w.discovery.view(who, w.now);
        for item in w.initiatives.personal(who) {
            let c = &item.card;
            if c.owner == who
                && c.track == Track::Research
                && c.stage == Stage::Published
                && c.updated <= w.now
                && !view.findings.contains_key(&c.id)
                && let Some(domain) = domain(&c.field)
            {
                self.register
                    .entry(c.id)
                    .or_default()
                    .sample(eligible(&Action::Register {
                        id: c.id,
                        domain,
                        sources: vec![],
                        opposes: None,
                    }));
            }
        }
        for (&id, f) in &view.findings {
            if f.withdrawn.is_none() {
                self.review.entry(id).or_default().sample(
                    [Method::Replicate, Method::Critique]
                        .into_iter()
                        .any(|method| eligible(&Action::Review { id, method })),
                );
            }
        }
    }

    fn replay(&mut self, sim: &Sim) -> Result<()> {
        let mut w = World::default();
        let events = sim.store.load_events()?;
        for (i, (at, event)) in events.iter().enumerate() {
            w.now = *at;
            // Sim::reflect calls offline just BEFORE the weekly effects. The next
            // event identifies these effects without matching localized strings.
            if let Some((
                _,
                Event::Reflected {
                    id,
                    reason: WakeReason::Weekly,
                    source,
                    ..
                },
            )) = events.get(i + 1)
            {
                ensure!(matches!(event, Event::Effects { id: actor, .. } if actor == id));
                ensure!(source.as_deref() == Some("mock-v1"));
                self.weekly(&w, *id);
            }
            let mut previous = None;
            if let Event::ActionResolved {
                id: who, actions, ..
            } = event
            {
                for a in actions {
                    let Primitive::Discovery { action } = &a.primitive else {
                        if a.ok {
                            self.other += 1;
                            self.leisure +=
                                usize::from(matches!(a.primitive, Primitive::Leisure { .. }));
                        }
                        continue;
                    };
                    if !a.ok {
                        match action {
                            Action::Register { id, .. } => {
                                self.register.entry(*id).or_default().refused += 1
                            }
                            Action::Review { id, .. } => {
                                self.review.entry(*id).or_default().refused += 1
                            }
                            Action::Withdraw { .. } => {}
                        }
                        continue;
                    }
                    let cost = a
                        .effects
                        .iter()
                        .find_map(|(_, d)| match d {
                            Delta::Discovery { event } => Some(event.cost()),
                            _ => None,
                        })
                        .context("missing discovery debit")?;
                    ensure!(cost.minutes == a.minutes);
                    match *action {
                        Action::Register { .. } => self.registrations.add(cost),
                        Action::Review { id, .. } => {
                            let view = w.discovery.view(*who, *at);
                            let f = &view.findings[&id];
                            ensure!(self.checks.insert((id, *who)));
                            ensure!(
                                f.my_review.is_none()
                                    && f.paper.owner != *who
                                    && f.paper.partner != Some(*who)
                            );
                            self.participants.insert(*who);
                            self.reviews.add(cost);
                            if f.supporting + f.contrary + f.inconclusive > 0 {
                                self.repeats.add(cost);
                            }
                            if matches!(f.status, Status::Confirmed | Status::Refuted) {
                                self.settled.add(cost);
                                previous = Some((id, f.status));
                            }
                        }
                        Action::Withdraw { .. } => {}
                    }
                }
            }
            w.apply(*at, event);
            if let Some((id, status)) = previous {
                self.reopened +=
                    usize::from(w.discovery.view(0, *at).findings[&id].status != status);
            }
        }
        ensure!(w.discovery == sim.world.discovery);
        Ok(())
    }

    fn report(mut self, sim: &Sim, people: u32) -> Result<Value> {
        self.replay(sim)?;
        let w = &sim.world;
        let view = w.discovery.view(0, w.now);
        let mut published = 0;
        let mut research = 0;
        let mut mapped = 0;
        let mut unregistered = BTreeMap::<_, usize>::new();
        for item in w.initiatives.items.values() {
            let c = &item.card;
            if c.stage != Stage::Published {
                continue;
            }
            published += 1;
            if c.track != Track::Research {
                continue;
            }
            research += 1;
            if let Some(f) = view.findings.get(&c.id) {
                ensure!(domain(&c.field) == Some(f.paper.domain));
            }
            if domain(&c.field).is_some() {
                mapped += 1;
                if !view.findings.contains_key(&c.id) {
                    let reason = self.register.entry(c.id).or_default().missing();
                    *unregistered.entry(reason).or_default() += 1;
                }
            }
        }
        let mut papers = vec![];
        let mut unchecked = 0;
        let (mut support, mut contrary, mut inconclusive) = (0, 0, 0);
        for (&id, f) in &view.findings {
            let access = self.review.entry(id).or_default();
            let n = f.supporting + f.contrary + f.inconclusive;
            unchecked += usize::from(n == 0);
            support += f.supporting;
            contrary += f.contrary;
            inconclusive += f.inconclusive;
            papers.push(json!({
                "id":id, "day":f.registered.date_string(), "status":f.status,
                "support":f.supporting, "contrary":f.contrary, "inconclusive":f.inconclusive,
                "reviews":n, "access":access, "missing":(n==0).then(||access.missing()),
            }));
        }
        let count = self.registrations.count;
        ensure!(count == papers.len());
        ensure!(self.reviews.count == (support + contrary + inconclusive) as usize);
        ensure!(self.repeats.count + count - unchecked == self.reviews.count);
        let ratio = |n: usize| (count > 0).then(|| n as f64 / count as f64);
        Ok(json!({
            "seed":w.seed,"people":people,"digest":format!("{:016x}",w.digest()),
            "proposals":w.initiatives.items.len(),"published":published,"research":research,
            "mapped":mapped, "unregistered":unregistered, "registrations":self.registrations,
            "participants":self.participants.len(),"reviews":self.reviews,
            "repeats":self.repeats,"settled":self.settled,"reopened":self.reopened,
            "other_actions":self.other,"leisure":self.leisure,
            "per_registration":ratio(self.reviews.count),"unchecked":unchecked,
            "unchecked_fraction":ratio(unchecked),
            "support":support,"contrary":contrary,"inconclusive":inconclusive,"papers":papers
        }))
    }
}

fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(args.worlds > 0 && args.people > 0);
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    for offset in 0..args.worlds {
        let seed = args
            .seed
            .checked_add(u64::from(offset))
            .context("seed overflow")?;
        let mut sim = Sim::create(
            Path::new(":memory:"),
            Pack::load(&pack)?,
            seed,
            args.people,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        ensure!(sim.world.start == SimTime::from_ymd(2019, 1, 1));
        sim.run_until(SimTime::from_ymd(2020, 1, 1))?;
        println!("{}", Audit::default().report(&sim, args.people)?);
    }
    Ok(())
}
