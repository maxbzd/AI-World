//! Analysis-side fold. Never passed to the mind. All ordinals are one-based
//! event-log order (not a sort by potentially interleaved action times).
use crate::{
    links::*,
    native::Native,
    search::{CAP, GYM, Op, search},
};
use aiworld_core::{
    events::Event,
    model::{Activity, Delta, Primitive, ResolvedAction, Stat},
    rng::{fnv1a, mix},
    society::{Action, Goal, Metric},
    time::{MIN_PER_WEEK as WEEK, SimTime},
    world::{Resident, World},
};
use anyhow::{Result, ensure};
use serde::Serialize;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

fn metric(g: Metric, r: &Resident) -> i64 {
    match g {
        Metric::Cash => r.cash_minor.div_euclid(100),
        Metric::Fitness => r.body.fitness.floor() as i64,
        Metric::Skill => r.skill.floor() as i64,
        Metric::Friends => r.relations.values().filter(|&&c| c >= 0.4).count() as i64,
    }
}
fn idx(g: Metric) -> usize {
    match g {
        Metric::Cash => 0,
        Metric::Fitness => 1,
        Metric::Skill => 2,
        Metric::Friends => 3,
    }
}
#[derive(Debug, Serialize)]
struct Plan {
    seq: usize,
    goal: Goal,
    hit: bool,
}
#[derive(Default)]
struct Personal {
    current: Option<Plan>,
    hire: Option<Step>,
    earnings: Vec<Step>,
    known: BTreeSet<[Op; 2]>,
    last: Option<Practice>,
}
#[derive(Default, Serialize)]
pub struct Facts {
    actions: usize,
    groups: usize,
    refused: usize,
    minutes: i64,
    spent_minor: i64,
    key_inputs: u64,
    by36: [usize; 4],
    hit_by36: [usize; 4],
    goals: [usize; 4],
    open_to52: [usize; 4],
    search_attempts: usize,
    confirmed_hire_from_none: usize,
    overtime: usize,
    overtime_minor: i64,
    passes: usize,
    exercise_with_pass: usize,
    exercise_without_pass: usize,
    pass_needed_for_training_threshold: usize,
    bundled_steps_checked: usize,
    search_from_none: usize,
    pass_gain_minor_points: i64,
    overtime_before_pass: usize,
    observed_edges: Vec<Value>,
    lost: BTreeMap<&'static str, usize>,
    causes: [usize; 5],
    dependencies: usize,
    dependencies_on_goal: usize,
    author_chains: Vec<Practice>,
    messages: usize,
    prior_positive: usize,
    with_chain: usize,
    no_consent: usize,
    invisible: usize,
    duplicates_or_full: usize,
    receipts: usize,
    rejected: BTreeMap<&'static str, usize>,
    eligible: usize,
    pair: Option<Receipt>,
    independent_slots: Option<usize>,
    equivalent_at: Option<usize>,
    native: Native,
}

// A positive earning that did not remove the payment constraint is not
// evidence. Check the real price, not the price the search was expecting.
pub fn necessary(receipt: Step, purchase: Step) -> bool {
    let price = -purchase.delta;
    price > 0
        && receipt.delta > 0
        && receipt.at < purchase.at
        && receipt.seq < purchase.seq
        && receipt.cash_before < price
        && purchase.cash_before >= price
        && purchase.cash_before - receipt.delta < price
}
pub fn hired(a: &ResolvedAction, id: u32, previously_employed: bool) -> bool {
    a.ok && !previously_employed
        && a.effects.iter().any(|(i, d)| {
            *i == id && matches!(d,Delta::SetJob{profession:Some(_),wage_minor} if *wage_minor>0)
        })
}

impl Facts {
    fn step(
        &mut self,
        event: (usize, usize),
        t: SimTime,
        r: &Resident,
        a: &ResolvedAction,
        mem: &mut Personal,
        gym: bool,
    ) -> Option<[Step; 2]> {
        let (seq, position) = event;
        let id = r.id;
        let delta = a.cash_delta_for(id);
        let step = |op| Step {
            seq,
            position,
            at: t.0,
            op,
            minutes: a.minutes,
            cash_before: r.cash_minor,
            delta,
        };
        match &a.primitive {
            Primitive::SpendTime {
                activity: Activity::JobSearch,
                ..
            }
            | Primitive::Apply { .. } => {
                self.search_attempts += 1;
                self.search_from_none += usize::from(r.profession.is_none());
                if hired(a, id, r.profession.is_some()) {
                    self.confirmed_hire_from_none += 1;
                    mem.hire = Some(step(Op::Search));
                }
            }
            Primitive::SpendTime {
                activity: Activity::WorkExtra,
                ..
            } if a.ok && delta > 0 => {
                self.overtime += 1;
                self.overtime_minor += delta;
                let pay = step(Op::Extra);
                mem.earnings.push(pay);
                if let Some(h) = mem.hire
                    && r.job_since == Some(SimTime(h.at))
                    && h.at < t.0
                    && r.profession.is_some()
                    && r.wage_minor > 0
                {
                    return Some([h, pay]);
                }
            }
            Primitive::Buy { category, .. } if a.ok && category == GYM && delta < 0 => {
                self.passes += 1;
                let buy = step(Op::Pass);
                self.overtime_before_pass += usize::from(mem.earnings.iter().any(|s| s.at < t.0));
                let gain: f32 = a
                    .effects
                    .iter()
                    .filter_map(|(i, d)| match d {
                        Delta::Stat {
                            stat: Stat::Fitness,
                            d,
                        } if *i == id => Some(d),
                        _ => None,
                    })
                    .sum();
                self.pass_gain_minor_points += (100. * gain).round() as i64;
                if a.price.as_ref().is_some_and(|p| p.minor == -delta)
                    && a.effects.iter().any(|(i, d)| {
                        *i == id && matches!(d,Delta::Stat{stat:Stat::Fitness,d} if *d>0.)
                    })
                    && let Some(&pay) = mem
                        .earnings
                        .iter()
                        .filter(|&&s| necessary(s, buy))
                        .min_by_key(|s| {
                            (mem.current.as_ref().is_some_and(|p| s.seq <= p.seq), s.seq)
                        })
                {
                    return Some([pay, buy]);
                }
            }
            Primitive::SpendTime {
                activity: Activity::Exercise,
                ..
            } if a.ok => {
                if gym {
                    self.exercise_with_pass += 1;
                    if let Some(p) = &mem.current
                        && !p.hit
                        && p.goal.metric == Metric::Fitness
                        && t >= p.goal.since
                        && t <= p.goal.due
                        && t.0 <= 36 * WEEK
                    {
                        let goal = p.goal.target as f32;
                        let h = a.minutes as f32 / 60.;
                        let gain: f32 = a
                            .effects
                            .iter()
                            .filter_map(|(i, d)| match d {
                                Delta::Stat {
                                    stat: Stat::Fitness,
                                    d,
                                } if *i == id => Some(d),
                                _ => None,
                            })
                            .sum();
                        if r.body.fitness + 0.4 * h < goal && r.body.fitness + gain >= goal {
                            self.pass_needed_for_training_threshold += 1;
                        }
                    }
                } else {
                    self.exercise_without_pass += 1
                }
            }
            _ => {}
        }
        None
    }

    fn select(&mut self, w: &World, people: &BTreeMap<u32, Personal>, links: &Inbox) {
        for (&id, mem) in people {
            if let Some(p) = &mem.current
                && !p.hit
                && p.goal.due.0 >= 52 * WEEK
                && w.residents[&id].alive
            {
                self.open_to52[idx(p.goal.metric)] += 1;
            }
        }
        for r in &links.0 {
            let guest = people.get(&r.to);
            let plan = guest
                .and_then(|m| m.current.as_ref())
                .map(|p| (p.seq, &p.goal, p.hit));
            let prior = guest.is_some_and(|p| p.known.contains(&r.record.class()));
            if let Some(why) = reason(r, plan, w.residents[&r.to].alive, prior) {
                *self.rejected.entry(why).or_default() += 1;
                continue;
            }
            self.eligible += 1;
            if self.pair.is_none() {
                // The comparison is made AFTER the same complete no-link
                // search. Neither the version nor its steps enter this search.
                let own = search(&w.view(r.to, SimTime(40 * WEEK)), CAP);
                self.independent_slots = Some(own.slots);
                self.equivalent_at = own.first_slot(&r.record.class());
                self.pair = Some(r.clone());
            }
        }
    }
}

pub fn fold(log: &[(SimTime, Event)], digest: u64, prefix: bool) -> Result<Facts> {
    let mut f = Facts::default();
    let mut people: BTreeMap<u32, Personal> = BTreeMap::new();
    let mut links = Inbox::default();
    let mut w = World::default();
    for (i, (t, e)) in log.iter().enumerate() {
        let seq = i + 1;
        let t = *t;
        f.native.observe(seq, t, e, &w)?;
        let mut strategy = None;
        let mut edge = None;
        let mut messages = Vec::new();
        let mut bundled = None;
        if let Event::ActionResolved {
            id,
            intent,
            actions,
        } = e
        {
            let id = *id;

            let mem = people.entry(id).or_default();
            f.groups += 1;
            // A single intent can include several primitives. The judge checks
            // the wallet in sequence but eligibility (e.g. membership) is read
            // from the pre-intent world. Replay deltas separately for attribution.
            let mut shadow = (actions.len() > 1).then(|| w.clone());
            for (position, a) in actions.iter().enumerate() {
                let r = &shadow.as_ref().unwrap_or(&w).residents[&id];
                f.actions += 1;
                f.minutes += a.minutes;
                f.refused += usize::from(!a.ok);
                f.spent_minor += (-a.cash_delta_for(id)).max(0);
                let key = [
                    w.seed,
                    id as u64,
                    t.0 as u64,
                    position as u64,
                    fnv1a(intent.as_bytes()),
                ];
                f.key_inputs = key.into_iter().fold(f.key_inputs, mix);
                if a.ok
                    && matches!(
                        &a.primitive,
                        Primitive::Society {
                            action: Action::Strategy { .. }
                        }
                    )
                {
                    strategy = Some(id)
                }
                if actions.len() > 1
                    && (matches!(
                        &a.primitive,
                        Primitive::SpendTime {
                            activity: Activity::JobSearch
                                | Activity::WorkExtra
                                | Activity::Exercise,
                            ..
                        } | Primitive::Apply { .. }
                    ) || matches!(&a.primitive,Primitive::Buy{category,..} if category==GYM))
                {
                    f.bundled_steps_checked += 1;
                }
                // Do not infer a gym multiplier from a purchase earlier in
                // the same intent. Only the judge's pre-intent items apply.
                let before = &w.residents[&id];
                let mut edge_here = None;
                if let Some(chain) =
                    f.step((seq, position), t, r, a, mem, before.has_active(GYM, t))
                {
                    f.dependencies += 1;
                    mem.known.insert(chain.map(|s| s.op));
                    let why = match &mem.current {
                        _ if t.0 > 36 * WEEK => Some("after_36"),
                        None => Some("no_strategy"),
                        Some(p) if p.seq >= chain[0].seq || p.goal.since.0 > chain[0].at => {
                            Some("began_before_strategy")
                        }
                        Some(p) if p.hit => Some("already_met"),
                        Some(p) if t > p.goal.due => Some("expired"),
                        Some(p)
                            if !matches!(
                                (p.goal.metric, chain[1].op),
                                (Metric::Cash, Op::Extra) | (Metric::Fitness, Op::Pass)
                            ) =>
                        {
                            Some("wrong_family")
                        }
                        Some(p) => {
                            f.dependencies_on_goal += 1;
                            edge_here = Some((id, chain, metric(p.goal.metric, r)));
                            None
                        }
                    };
                    if let Some(why) = why {
                        *f.lost.entry(why).or_default() += 1;
                    }
                    {
                        f.observed_edges.push(json!({"actor":id,"steps":chain,"reason":why,
                            "goal":mem.current.as_ref().map(|p|(p.seq,p.goal.metric,p.goal.target,p.goal.due,p.hit))}));
                    }
                }
                if let Some(s) = shadow.as_mut() {
                    s.apply(
                        t,
                        &Event::Effects {
                            id,
                            cause: String::new(),
                            effects: a.effects.clone(),
                        },
                    );
                    // Credit only a step that itself crosses, not an unrelated
                    // primitive later in the bundle.
                    if let Some((actor, steps, before)) = edge_here
                        && let Some(p) = &mem.current
                        && before < p.goal.target
                        && metric(p.goal.metric, &s.residents[&id]) >= p.goal.target
                    {
                        edge.get_or_insert((actor, steps, before));
                    }
                } else {
                    edge = edge_here;
                }
                if a.ok && matches!(a.primitive, Primitive::Message { .. }) {
                    for (from, d) in &a.effects {
                        if let Delta::Message { to, text } = d
                            && *from == id
                        {
                            f.messages += 1;
                            if before.relations.get(to).is_some_and(|c| *c > 0.) {
                                f.prior_positive += 1;
                                if let Some(record) = &mem.last
                                    && record.steps[1].at < t.0
                                {
                                    f.with_chain += 1;
                                    if agrees(
                                        w.seed,
                                        seq,
                                        id,
                                        *to,
                                        before.traits.agreeableness as f64,
                                    ) {
                                        messages.push((record.clone(), *to, text));
                                    } else {
                                        f.no_consent += 1
                                    }
                                }
                            }
                        }
                    }
                }
            }
            bundled = shadow.map(|s| (id, s.residents[&id].clone()));
        }
        w.apply(t, e);
        if let Some((id, shadow)) = bundled {
            let actual = &w.residents[&id];
            ensure!(
                actual.cash_minor == shadow.cash_minor
                    && actual.body.fitness == shadow.body.fitness
                    && actual.job_since == shadow.job_since
                    && actual.profession == shadow.profession,
                "inconsistent primitive fold at {seq}"
            );
        }
        for (record, to, text) in messages {
            if !w.residents[&to]
                .inbox
                .iter()
                .any(|m| m.at == t && m.from == record.author && &m.text == text)
                || !w
                    .view(to, t)
                    .inbox
                    .iter()
                    .any(|m| m.from_id == record.author && &m.text == text)
            {
                f.invisible += 1;
                continue;
            }
            let goal_at_delivery = people
                .get(&to)
                .and_then(|m| m.current.as_ref())
                .map(|p| p.seq);
            if links.deliver(Receipt {
                seq,
                to,
                at: t.0,
                record,
                goal_at_delivery,
            }) {
                f.receipts += 1
            } else {
                f.duplicates_or_full += 1
            }
        }
        if let Some(id) = strategy {
            let progress = w.society.view(&w, id, t, false).strategy.unwrap();
            let goal = progress.plan;
            ensure!(progress.current == metric(goal.metric, &w.residents[&id]) && goal.since == t);
            f.goals[idx(goal.metric)] += 1;
            if t.0 <= 36 * WEEK {
                f.by36[idx(goal.metric)] += 1;
            }
            people.get_mut(&id).unwrap().current = Some(Plan {
                seq,
                goal,
                hit: false,
            });
        }
        // Payments, relation changes and payroll can credit OTHER residents.
        // The first crossing matters, even if the actor lost the gain later.
        for (&id, mem) in &mut people {
            let Some(p) = &mut mem.current else { continue };
            if p.hit {
                continue;
            }
            let after = metric(p.goal.metric, &w.residents[&id]);
            if after >= p.goal.target {
                p.hit = true;
                if t <= p.goal.due && t.0 <= 36 * WEEK && t >= p.goal.since {
                    f.hit_by36[idx(p.goal.metric)] += 1;
                    let cause = match e {
                        Event::Payday { .. } => 0,
                        Event::ActionResolved {
                            id: actor, actions, ..
                        } if *actor == id => {
                            if actions.iter().any(|a| {
                                a.ok && matches!(
                                    a.primitive,
                                    Primitive::SpendTime {
                                        activity: Activity::WorkExtra,
                                        ..
                                    }
                                )
                            }) {
                                1
                            } else if actions.iter().any(|a| {
                                a.ok && matches!(
                                    a.primitive,
                                    Primitive::SpendTime {
                                        activity: Activity::Exercise,
                                        ..
                                    }
                                )
                            }) {
                                2
                            } else {
                                3
                            }
                        }
                        _ => 4,
                    };
                    f.causes[cause] += 1;
                    if let Some((actor, steps, before)) = edge
                        && id == actor
                        && before < p.goal.target
                    {
                        let record = Practice {
                            author: id,
                            goal_event: p.seq,
                            metric: p.goal.metric,
                            threshold: p.goal.target,
                            before,
                            after,
                            steps,
                        };
                        mem.last = Some(record.clone());
                        f.author_chains.push(record);
                    }
                }
            }
        }
    }
    ensure!(
        w.digest() == digest,
        "analysis replay did not match the engine"
    );
    f.native.check(&w)?;
    if prefix {
        f.select(&w, &people, &links);
    }
    ensure!(f.dependencies == f.dependencies_on_goal + f.lost.values().sum::<usize>());
    ensure!(f.hit_by36.iter().sum::<usize>() == f.causes.iter().sum::<usize>());
    ensure!(f.with_chain == f.no_consent + f.invisible + f.duplicates_or_full + f.receipts);
    Ok(f)
}
