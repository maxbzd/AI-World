//! Positive diagnostic only: a native publication can alter a later social
//! decision without transmitting an executable chain. No matching by title alone.
use aiworld_core::{
    events::Event,
    initiatives::{Action, Record, Stage},
    model::{Delta, Primitive, WakeReason},
    rng::Rng,
    time::SimTime,
    world::World,
};
use anyhow::{Result, ensure};
use serde::Serialize;
use std::collections::BTreeMap;

#[derive(Clone, Serialize)]
struct Use {
    seq: usize,
    at: i64,
    actor: u32,
    source: u32,
    owner: u32,
    minute_cost: i64,
    fee_minor: i64,
    credits: Vec<(u32, i64)>,
    visible: bool,
}
#[derive(Serialize)]
struct Follow {
    used: Use,
    decision: usize,
    decision_at: i64,
    seq: usize,
    at: i64,
    minute_cost: i64,
    fee_minor: i64,
}
#[derive(Default, Serialize)]
pub struct Native {
    adopted: usize,
    visible: usize,
    paid: usize,
    paid_minor: i64,
    minutes: i64,
    refused: usize,
    derived_choices: usize,
    confirmed_follows: usize,
    refused_follows: usize,
    belief_sensitive: usize,
    first: Option<Follow>,
    first_paid: Option<Follow>,
    #[serde(skip)]
    uses: BTreeMap<(u32, u32), Use>,
    #[serde(skip)]
    pending: BTreeMap<u32, (usize, i64, u32, String)>,
}
// Sim::full_view applies beliefs before the weekly choice. The additional
// path adjustment affects two other traits, not openness.
fn decision_view(w: &World, id: u32, t: SimTime) -> aiworld_core::mind::ResidentView {
    let mut v = w.view(id, t);
    aiworld_core::beliefs::inform(&w.residents[&id], &mut v);
    v
}

impl Native {
    pub fn observe(&mut self, seq: usize, t: SimTime, e: &Event, w: &World) -> Result<()> {
        match e {
            Event::Reflected {
                id,
                reason,
                intents,
                ..
            } => {
                self.pending.remove(id);
                if *reason == WakeReason::Weekly
                    && intents
                        .iter()
                        .any(|s| s.starts_with("Хочу следить за новыми работами автора «"))
                {
                    let v = decision_view(w, *id, t);
                    if let Some(c) = v
                        .initiatives
                        .iter()
                        .find(|c| c.stage == Stage::Published && v.sources.contains(&c.id))
                        && let Some(u) = self.uses.get(&(*id, c.id))
                        && u.visible
                        && u.at < t.0
                        && t <= SimTime(u.at).plus_days(7)
                        && c.owner == u.owner
                        && c.owner != *id
                        && v.age >= 18
                        && v.following < 12
                        && w.residents[&c.owner].alive
                        && !w.residents[id].following.contains(&c.owner)
                        && Rng::keyed(w.seed, &[0x51de, (*id).into(), c.id.into()])
                            .chance(0.3 + 0.55 * v.traits.openness as f64)
                    {
                        let intent =
                            format!("Хочу следить за новыми работами автора «{}».", c.title);
                        if intents.contains(&intent) {
                            self.derived_choices += 1;
                            let raw = w.residents[id].traits.openness;
                            if !Rng::keyed(w.seed, &[0x51de, (*id).into(), c.id.into()])
                                .chance(0.3 + 0.55 * raw as f64)
                            {
                                self.belief_sensitive += 1;
                            }
                            self.pending.insert(*id, (seq, t.0, c.id, intent));
                        }
                    }
                }
            }
            Event::ActionResolved {
                id,
                intent,
                actions,
            } => {
                for a in actions {
                    match &a.primitive {
                        Primitive::Initiative {
                            action: Action::Adopt { id: source },
                        } => {
                            let amount = a.cash_delta_for(*id);
                            if !a.ok {
                                ensure!(
                                    amount == 0 && a.minutes == 0 && a.effects.is_empty(),
                                    "adoption rejection carried a cost at {seq}"
                                );
                                self.refused += 1;
                                continue;
                            }
                            let c = &w.initiatives.items[source].card;
                            let fee = i64::from(c.fee_uah) * 100;
                            let owners: Vec<_> =
                                std::iter::once(c.owner).chain(c.partner).collect();
                            let credits: Vec<_> =
                                owners.iter().map(|&o| (o, a.cash_delta_for(o))).collect();
                            ensure!(
                                c.stage == Stage::Published
                                    && !owners.contains(id)
                                    && !w.initiatives.used(*id, *source)
                            );
                            ensure!(
                                a.minutes == 60
                                    && amount == -fee
                                    && credits.iter().all(|(_, n)| *n == fee / owners.len() as i64)
                            );
                            ensure!(a.effects.iter().filter(|(i,d)|i==id && matches!(d,Delta::Initiative{record} if matches!(record.as_ref(),Record::Use{id} if id==source))).count()==1);
                            ensure!(
                                a.effects
                                    .iter()
                                    .filter_map(|(_, d)| if let Delta::Cash { amount } = d {
                                        Some(amount)
                                    } else {
                                        None
                                    })
                                    .sum::<i64>()
                                    == 0
                            );
                            let visible =
                                w.view(*id, t).initiatives.iter().any(|x| x.id == *source);
                            self.adopted += 1;
                            self.visible += usize::from(visible);
                            self.paid += usize::from(fee > 0);
                            self.paid_minor += fee;
                            self.minutes += a.minutes;
                            let u = Use {
                                seq,
                                at: t.0,
                                actor: *id,
                                source: *source,
                                owner: c.owner,
                                minute_cost: a.minutes,
                                fee_minor: fee,
                                credits,
                                visible,
                            };
                            ensure!(
                                self.uses.insert((*id, *source), u).is_none(),
                                "duplicate Use at {seq}"
                            );
                        }
                        Primitive::Follow { who } => {
                            let Some((decision, decision_at, source, text)) =
                                self.pending.get(id).cloned()
                            else {
                                continue;
                            };
                            let u = &self.uses[&(*id, source)];
                            if &text != intent || *who != u.owner {
                                continue;
                            }
                            self.pending.remove(id);
                            if !a.ok {
                                self.refused_follows += 1;
                                continue;
                            }
                            if w.residents[id].following.contains(who) {
                                continue;
                            }
                            ensure!(a.effects.iter().any(|(i, d)| i == id
                                && matches!(d,Delta::Follow{target} if target==who)));
                            self.confirmed_follows += 1;
                            let f = Follow {
                                used: u.clone(),
                                decision,
                                decision_at,
                                seq,
                                at: t.0,
                                minute_cost: a.minutes,
                                fee_minor: -a.cash_delta_for(*id),
                            };
                            if u.fee_minor > 0 {
                                self.first_paid.get_or_insert(f);
                            } else {
                                self.first.get_or_insert(f);
                            }
                        }
                        _ => {}
                    }
                }
            }
            _ => {}
        }
        Ok(())
    }

    pub fn check(&self, w: &World) -> Result<()> {
        for &(who, source) in self.uses.keys() {
            ensure!(w.initiatives.used(who, source));
        }
        for f in self.first.iter().chain(&self.first_paid) {
            ensure!(w.residents[&f.used.actor].following.contains(&f.used.owner));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use aiworld_core::model::ResolvedAction;
    #[test]
    fn simulation_uses_experience_adjusted_openness_not_the_birth_trait() {
        let mut w = crate::tests::initial().world;
        let r = w.residents.get_mut(&2).unwrap();
        r.traits.openness = 0.4;
        r.life.moves = 30;
        let v = decision_view(&w, 2, SimTime(0));
        assert!(v.traits.openness > 0.6);
        assert_eq!(w.residents[&2].traits.openness, 0.4);
    }
    #[test]
    fn unrelated_follow_does_not_consume_the_source_decision() {
        let w = crate::tests::initial().world;
        let mut n = Native::default();
        let used = Use {
            seq: 20,
            at: 5,
            actor: 2,
            source: 4,
            owner: 1,
            minute_cost: 60,
            fee_minor: 0,
            credits: vec![(1, 0)],
            visible: true,
        };
        n.uses.insert((2, 4), used);
        n.pending.insert(2, (21, 10085, 4, "source".into()));
        for (seq, who, intent) in [(22, 3, "ordinary"), (23, 1, "source")] {
            let mut a = ResolvedAction::new(Primitive::Follow { who });
            a.ok = true;
            a.effects.push((2, Delta::Follow { target: who }));
            let e = Event::ActionResolved {
                id: 2,
                intent: intent.into(),
                actions: vec![a],
            };
            n.observe(seq, SimTime(10090), &e, &w).unwrap();
        }
        assert_eq!(n.confirmed_follows, 1);
        assert_eq!(n.first.unwrap().seq, 23);
    }
}
