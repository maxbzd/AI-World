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
    bundled_steps_excluded: usize,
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
        seq: usize,
        t: SimTime,
        id: u32,
        r: &Resident,
        a: &ResolvedAction,
        mem: &mut Personal,
    ) -> Option<[Step; 2]> {
        let delta = a.cash_delta_for(id);
        let step = |op| Step {
            seq,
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
                if a.price.as_ref().is_some_and(|p| p.minor == -delta)
                    && a.effects.iter().any(|(i, d)| {
                        *i == id && matches!(d,Delta::Stat{stat:Stat::Fitness,d} if *d>0.)
                    })
                    && let Some(&pay) = mem.earnings.iter().find(|&&s| necessary(s, buy))
                {
                    return Some([pay, buy]);
                }
            }
            Primitive::SpendTime {
                activity: Activity::Exercise,
                ..
            } if a.ok => {
                if r.has_active(GYM, t) {
                    self.exercise_with_pass += 1;
                    if let Some(p) = &mem.current
                        && !p.hit
                        && p.goal.metric == Metric::Fitness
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

pub fn fold(log: &[(SimTime, Event)], digest: u64) -> Result<Facts> {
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
        if let Event::ActionResolved {
            id,
            intent,
            actions,
        } = e
        {
            let id = *id;
            let r = &w.residents[&id];
            let mem = people.entry(id).or_default();
            f.groups += 1;
            for (position, a) in actions.iter().enumerate() {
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
                if actions.len() == 1 {
                    if let Some(chain) = f.step(seq, t, id, r, a, mem) {
                        f.dependencies += 1;
                        mem.known.insert(chain.map(|s| s.op));
                        if let Some(p) = &mem.current
                            && !p.hit
                            && p.seq < chain[0].seq
                            && p.goal.since.0 <= chain[0].at
                            && t <= p.goal.due
                            && t.0 <= 36 * WEEK
                            && matches!(
                                (p.goal.metric, chain[1].op),
                                (Metric::Cash, Op::Extra) | (Metric::Fitness, Op::Pass)
                            )
                        {
                            f.dependencies_on_goal += 1;
                            edge = Some((id, chain, metric(p.goal.metric, r)));
                        }
                    }
                } else if matches!(
                    &a.primitive,
                    Primitive::SpendTime {
                        activity: Activity::JobSearch | Activity::WorkExtra | Activity::Exercise,
                        ..
                    } | Primitive::Apply { .. }
                ) || matches!(&a.primitive,Primitive::Buy{category,..} if category==GYM)
                {
                    f.bundled_steps_excluded += 1;
                }
                if a.ok && matches!(a.primitive, Primitive::Message { .. }) {
                    for (from, d) in &a.effects {
                        if let Delta::Message { to, text } = d
                            && *from == id
                        {
                            f.messages += 1;
                            if r.relations.get(to).is_some_and(|c| *c > 0.) {
                                f.prior_positive += 1;
                                if let Some(record) = &mem.last
                                    && record.steps[1].at < t.0
                                {
                                    f.with_chain += 1;
                                    if agrees(w.seed, seq, id, *to, r.traits.agreeableness as f64) {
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
        }
        w.apply(t, e);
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
    if log.last().is_some_and(|(t, _)| t.0 <= 40 * WEEK) {
        f.select(&w, &people, &links);
    }
    Ok(f)
}
