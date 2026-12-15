//! MockMind only. Replay real weekly decisions to measure eligibility before choice.
use aiworld_core::{
    discovery::{Action, Cost, Domain, Method, ReviewPolicy, Status},
    events::Event,
    initiatives::{Stage, Track},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive, WakeReason},
    pack::Pack,
    rng::fnv1a,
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
#[command(
    about = "Trusted post-run audit of synthetic MockMind worlds only; outputs research diagnostics, not player data"
)]
struct Args {
    #[arg(long, default_value_t = 31)]
    seed: u64,
    #[arg(long, default_value_t = 1)]
    worlds: u32,
    #[arg(long, default_value_t = 120)]
    people: u32,
    /// Create a Studio roster instead of the original benchmark roster.
    #[arg(long)]
    studio: bool,
    /// Generate offline portraits (including goals) before the first turn.
    #[arg(long)]
    cast: bool,
    /// Limit the override to this synthetic run. Never changes a real save.
    #[arg(long, value_parser = ["stock", "balanced", "count", "marginal"])]
    policy: Option<String>,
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

// First mixed signal on a given paper. Do not reset this clock on each vote.
// Record the next check even if the original majority never loses its status.
#[derive(Serialize)]
struct Conflict {
    at: SimTime,
    next_check_minutes: Option<i64>,
    next_decision_minutes: Option<i64>,
}

#[derive(Default)]
struct Audit {
    conflicts: BTreeMap<u32, Conflict>,
    register: BTreeMap<u32, Access>,
    review: BTreeMap<u32, Access>,
    participants: BTreeSet<u32>,
    checks: BTreeSet<(u32, u32)>,
    registrations: Spend,
    reviews: Spend,
    first_wait: BTreeMap<u32, i64>,
    status_path: BTreeMap<u32, Vec<Status>>,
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
            let mut changed = false;
            let mut reviewed = None;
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
                        ensure!(a.effects.is_empty() && a.minutes == 0);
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
                    // The mock emits one dedicated scientific action per intent.
                    // Check the actual debits as well as the journal's tariff.
                    ensure!(!changed);
                    changed = true;
                    let Some(((actor, Delta::Discovery { event }), debits)) =
                        a.effects.split_last()
                    else {
                        anyhow::bail!("missing discovery debit")
                    };
                    let cost = event.cost();
                    ensure!(actor == who && cost.minutes == a.minutes);
                    ensure!(event.debits() == debits && a.cash_delta_for(*who) == -cost.minor);
                    match *action {
                        Action::Register { .. } => self.registrations.add(cost),
                        Action::Review { id, .. } => {
                            reviewed = Some(id);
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
                            } else {
                                let wait = at.0 - f.registered.0;
                                ensure!(wait >= 0 && self.first_wait.insert(id, wait).is_none());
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
            if changed {
                let view = w.discovery.view(0, *at);
                if let Some((id, status)) = previous {
                    self.reopened += usize::from(view.findings[&id].status != status);
                }
                if let Some(id) = reviewed {
                    let f = &view.findings[&id];
                    if f.supporting > 0 && f.contrary > 0 {
                        if let Some(clock) = self.conflicts.get_mut(&id) {
                            let wait = at.0 - clock.at.0;
                            ensure!(wait >= 0);
                            clock.next_check_minutes.get_or_insert(wait);
                            if matches!(f.status, Status::Confirmed | Status::Refuted) {
                                clock.next_decision_minutes.get_or_insert(wait);
                            }
                        } else {
                            self.conflicts.insert(
                                id,
                                Conflict {
                                    at: *at,
                                    next_check_minutes: None,
                                    next_decision_minutes: None,
                                },
                            );
                        }
                    }
                }
                // A source can change a dependent status even without a direct review.
                for (&id, f) in &view.findings {
                    let path = self.status_path.entry(id).or_default();
                    if path.last() != Some(&f.status) {
                        path.push(f.status);
                    }
                }
            }
        }
        ensure!(w.discovery == sim.world.discovery);
        Ok(())
    }

    fn report(mut self, sim: &Sim, people: u32) -> Result<Value> {
        self.replay(sim)?;
        let w = &sim.world;
        let view = w.discovery.view(0, w.now);
        // Trusted, synthetic post-run audit only. Never use these labels while
        // choosing an action, or include them in the public per-paper rows.
        let mut confirmed = 0;
        let mut refuted = 0;
        let mut false_confirmed = 0;
        let mut false_refuted = 0;
        let mut valid_claims = 0;
        let mut ever_false_confirmed = 0;
        let mut ever_false_refuted = 0;
        for event in w.discovery.events() {
            let entry = serde_json::to_value(event)?;
            if let Some(reg) = entry["change"].get("registered") {
                let id = u32::try_from(reg["paper"]["id"].as_u64().context("paper id")?)?;
                let sound = reg["sound"].as_bool().context("registration label")?;
                let history = self.status_path.get(&id).context("missing registration")?;
                valid_claims += usize::from(sound);
                ever_false_confirmed += usize::from(!sound && history.contains(&Status::Confirmed));
                ever_false_refuted += usize::from(sound && history.contains(&Status::Refuted));
                match view.findings[&id].status {
                    Status::Confirmed => {
                        confirmed += 1;
                        false_confirmed += usize::from(!sound);
                    }
                    Status::Refuted => {
                        refuted += 1;
                        false_refuted += usize::from(sound);
                    }
                    _ => {}
                }
            }
        }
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
            // IDs alone may refer to different works after two worlds diverge.
            // Match on a compact fingerprint of the public registration only.
            let key = fnv1a(&serde_json::to_vec(&(&f.paper, f.registered))?);
            let first_wait = self.first_wait.get(&id);
            let observed = w.now.0 - f.registered.0;
            ensure!(observed >= 0 && first_wait.is_some() == (n > 0));
            ensure!(first_wait.is_none_or(|wait| *wait <= observed));
            let path = self.status_path.get(&id).context("missing registration")?;
            ensure!(path.last() == Some(&f.status));
            papers.push(json!({
                "key":format!("{key:016x}"), "observed_minutes":observed,
                "first_wait_minutes":first_wait, "status_path":path,
                "conflict":self.conflicts.get(&id).map(|clock| json!({
                    "observed_minutes": w.now.0-clock.at.0,
                    "next_check_minutes":clock.next_check_minutes,
                    "next_decision_minutes":clock.next_decision_minutes,
                })),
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
            "confirmed":confirmed, "refuted":refuted, "false_confirmed":false_confirmed,
            "false_refuted":false_refuted, "repeats_per_registration":ratio(self.repeats.count),
            "valid_claims":valid_claims, "ever_false_confirmed":ever_false_confirmed,
            "ever_false_refuted":ever_false_refuted,
            "repeats":self.repeats,"settled":self.settled,"reopened":self.reopened,
            "other_actions":self.other,"leisure":self.leisure,
            "per_registration":ratio(self.reviews.count),"unchecked":unchecked,
            "unchecked_fraction":ratio(unchecked),
            "support":support,"contrary":contrary,"inconclusive":inconclusive,"papers":papers
        }))
    }
}

// Reject an invalid span before streaming any rows. Otherwise a truncated
// sweep can look like a complete one when the last seed overflows.
fn seeds(first: u64, worlds: u32) -> Result<std::ops::RangeInclusive<u64>> {
    ensure!(worlds > 0, "at least one world is required");
    let last = first
        .checked_add(u64::from(worlds - 1))
        .context("seed overflow")?;
    Ok(first..=last)
}

fn main() -> Result<()> {
    let args = Args::parse();
    let policy = match args.policy.as_deref() {
        None => ReviewPolicy::default(),
        Some("stock") => ReviewPolicy::Stock,
        Some("balanced") => ReviewPolicy::Balanced,
        Some("count") => ReviewPolicy::Count,
        Some("marginal") => ReviewPolicy::Marginal,
        Some(_) => unreachable!("validated by clap"),
    };
    ensure!(args.people > 0, "at least one resident is required");
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    for seed in seeds(args.seed, args.worlds)? {
        let create = if args.studio {
            Sim::create_studio
        } else {
            Sim::create
        };
        let mut sim = create(
            Path::new(":memory:"),
            Pack::load(&pack)?,
            seed,
            args.people,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        ensure!(sim.world.start == SimTime::from_ymd(2019, 1, 1));
        if args.cast {
            let n = sim.cast_batch(
                aiworld_core::casting::CastBrief::Realistic,
                None,
                true,
                |_, _, _| {},
            )?;
            ensure!(n == args.people);
        }
        policy.simulate(&mut sim, SimTime::from_ymd(2020, 1, 1))?;
        let mut row = Audit::default().report(&sim, args.people)?;
        row["studio"] = args.studio.into();
        row["policy"] = match policy {
            ReviewPolicy::Stock => "stock",
            ReviewPolicy::Balanced => "balanced",
            ReviewPolicy::Count => "count",
            ReviewPolicy::Marginal => "marginal",
        }
        .into();
        if args.cast {
            row["cast"] = true.into();
            // Instrument only the optional #17 overlay. This label is a
            // diagnostic (not a prerequisite for or input to a science action).
            row["personal_labels"] = sim.store.load_events()?.iter().filter(|(_, e)| {
                matches!(e, Event::ActionResolved { intent, .. } if intent.contains("[личное #"))
            }).count().into();
        }
        println!("{row}");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn invalid_seed_spans_are_rejected_before_the_first_world() {
        assert!(seeds(0, 0).is_err());
        assert!(seeds(u64::MAX, 2).is_err());
        assert_eq!(seeds(u64::MAX, 1).unwrap().collect::<Vec<_>>(), [u64::MAX]);
        assert_eq!(seeds(30, 3).unwrap().collect::<Vec<_>>(), [30, 31, 32]);
    }

    #[test]
    fn no_registrations_means_no_rates_not_zero_reviews_per_paper() {
        let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        let sim = Sim::create(
            Path::new(":memory:"),
            Pack::load(&pack).unwrap(),
            31,
            8,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
        .unwrap();
        let row = Audit::default().report(&sim, 8).unwrap();
        assert_eq!(row["registrations"]["count"], 0);
        assert_eq!(row["papers"], json!([]));
        for key in [
            "per_registration",
            "repeats_per_registration",
            "unchecked_fraction",
        ] {
            assert_eq!(row.get(key), Some(&Value::Null), "{key}");
        }
    }
}
