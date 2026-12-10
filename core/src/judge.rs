//! The judge turns a resident's free-text wish into consequences.
//!
//! Pipeline: the mind decomposes the wish into basic actions; code then checks time, money,
//! place and who is reachable; prices come from the world pack; dice are keyed, not shared.
//! The model is consulted for one open-ended judgement only (does a social move land well).
//! Everything is reduced to the same few resources: time, money, place, body, relationships.

use crate::mind::*;
use crate::model::*;
use crate::pack::{Pack, Profession, uah_to_minor};
use crate::rng::{Rng, fnv1a};
use crate::store::Store;
use crate::time::{MIN_PER_DAY, SimTime};
use crate::world::{Resident, World};
use anyhow::Result;

const MAX_PRIMITIVES: usize = 4;

pub struct Judge<'a> {
    pub pack: &'a Pack,
    pub brain: &'a Brain,
    pub store: &'a Store,
}

struct Ctx<'w> {
    world: &'w World,
    me: &'w Resident,
    view: &'w ResidentView,
    at: SimTime,
    cash: i64,
}

fn stat(s: Stat, d: f32) -> Delta {
    Delta::Stat { stat: s, d }
}

impl Judge<'_> {
    pub fn resolve(&self, world: &World, who: ResidentId, intent: &str, planned: &[Primitive], at: SimTime) -> Result<Vec<ResolvedAction>> {
        let me = &world.residents[&who];
        let view = world.view(who, at);
        let prims = if planned.is_empty() {
            self.brain.decompose(self.store, &DecomposeRequest { view: view.clone(), intent: intent.to_string() })?
        } else {
            planned.to_vec()
        };
        if prims.is_empty() {
            let mut a = ResolvedAction::new(Primitive::Noop);
            a.note = "this wish cannot be expressed as world actions yet".into();
            return Ok(vec![a]);
        }

        let ih = fnv1a(intent.as_bytes());
        let mut cash = me.cash_minor;
        let mut used = 0i64;
        let mut out = Vec::new();
        for (i, p) in prims.into_iter().take(MAX_PRIMITIVES).enumerate() {
            let mut rng = Rng::keyed(world.seed, &[who as u64, at.0 as u64, i as u64, ih]);
            let mut a = ResolvedAction::new(p.clone());
            if used >= MIN_PER_DAY {
                a.note = "no time left today".into();
                out.push(a);
                continue;
            }
            let c = Ctx { world, me, view: &view, at, cash };
            match &p {
                Primitive::Buy { category, tier } => self.buy(&c, &mut rng, category, *tier, &mut a),
                Primitive::SpendTime { activity, minutes } => self.spend_time(&c, &mut rng, *activity, *minutes, &mut a),
                Primitive::Move { to } => self.mv(&c, &mut rng, to, &mut a),
                Primitive::Say { to, text } => self.say(&c, &mut rng, *to, text, &mut a)?,
                Primitive::Transfer { to, amount_minor } => self.transfer(&c, *to, *amount_minor, &mut a),
                Primitive::Noop => a.note = "nothing to do".into(),
            }
            if a.ok {
                used += a.minutes;
                cash += a.cash_delta_for(who);
            }
            out.push(a);
        }
        Ok(out)
    }

    fn buy(&self, c: &Ctx, rng: &mut Rng, category: &str, tier: Tier, a: &mut ResolvedAction) {
        let Some(item) = self.pack.item_or_standard(category, tier) else {
            a.note = format!("'{category}' is not sold in this world yet");
            return;
        };
        let price = self.pack.quote(item, &c.me.district, c.at, rng);
        a.minutes = item.minutes;
        let uah = price.minor as f64 / 100.0;
        if c.cash < price.minor {
            a.note = format!("could not afford {category} ({uah:.0} UAH)");
            a.price = Some(price);
            return;
        }
        a.ok = true;
        let id = c.me.id;
        a.effects.push((id, Delta::Cash { amount: -price.minor }));
        if item.owned {
            a.effects.push((id, Delta::GainItem { category: item.category.clone(), tier: item.tier, valid_days: item.valid_days }));
        }
        if rng.chance(item.risk) {
            a.effects.push((id, stat(Stat::Health, -item.risk_health_loss)));
            a.effects.push((id, stat(Stat::Mood, -8.0)));
            a.note = format!("bought {category} for {uah:.0} UAH, but it went wrong");
        } else {
            for (k, v) in &item.effects {
                if let Some(s) = Stat::parse(k) {
                    a.effects.push((id, stat(s, *v)));
                }
            }
            a.note = format!("bought {category} for {uah:.0} UAH");
        }
        a.price = Some(price);
    }

    fn spend_time(&self, c: &Ctx, rng: &mut Rng, activity: Activity, minutes: i64, a: &mut ResolvedAction) {
        let minutes = minutes.clamp(15, 720);
        let h = minutes as f32 / 60.0;
        let id = c.me.id;
        a.minutes = minutes;
        a.ok = true;
        let mut fx: Vec<Delta> = Vec::new();
        match activity {
            Activity::Sleep => {
                fx.push(stat(Stat::Energy, 8.0 * h));
                fx.push(stat(Stat::Mood, 0.5 * h));
                a.note = format!("slept {h:.0}h");
            }
            Activity::Exercise => {
                let gym = c.me.has_active("gym_membership_month", c.at);
                fx.push(stat(Stat::Fitness, if gym { 1.2 } else { 0.4 } * h));
                fx.push(stat(Stat::Energy, -6.0 * h));
                fx.push(stat(Stat::Mood, 1.5 * h));
                fx.push(stat(Stat::Health, 0.2 * h));
                a.note = format!("trained {h:.1}h {}", if gym { "at the gym" } else { "without a gym" });
            }
            Activity::Socialize => {
                fx.push(stat(Stat::Mood, 2.0 * h));
                fx.push(stat(Stat::Energy, -2.0 * h));
                a.note = "spent time with people".into();
            }
            Activity::Relax => {
                fx.push(stat(Stat::Mood, 1.5 * h));
                fx.push(stat(Stat::Energy, 2.0 * h));
                a.note = "relaxed".into();
            }
            Activity::Study => {
                fx.push(stat(Stat::Skill, 0.5 * h));
                fx.push(stat(Stat::Energy, -4.0 * h));
                fx.push(stat(Stat::Mood, -0.3 * h));
                a.note = format!("studied {h:.0}h");
            }
            Activity::WorkExtra => {
                if c.me.profession.is_none() || c.me.wage_minor <= 0 {
                    a.ok = false;
                    a.minutes = 0;
                    a.note = "has no job to take extra work in".into();
                    return;
                }
                let net = self.pack.world.demographics.net_wage_ratio;
                let hourly = c.me.wage_minor as f64 * self.pack.inflation_at(c.at) * net / 160.0;
                let income = (hourly * h as f64 * 1.2).round() as i64;
                fx.push(Delta::Cash { amount: income });
                fx.push(stat(Stat::Energy, -6.0 * h));
                fx.push(stat(Stat::Mood, -0.5 * h));
                a.note = format!("worked extra, earned {:.0} UAH", income as f64 / 100.0);
            }
            Activity::JobSearch => {
                fx.push(stat(Stat::Energy, -2.0 * h));
                let p = (self.pack.world.labor.find_rate_per_hour * h as f64 * (1.0 + c.me.skill as f64 / 100.0)).min(0.7);
                if !rng.chance(p) {
                    a.note = "looked for a job, nothing came of it".into();
                } else {
                    let age = c.view.age;
                    let elig: Vec<&Profession> =
                        self.pack.professions.iter().filter(|p| p.hireable && p.min_age <= age && age <= p.max_age).collect();
                    if elig.is_empty() {
                        a.note = "no jobs open to this resident".into();
                    } else {
                        let w: Vec<f64> = elig.iter().map(|p| p.weight).collect();
                        let prof = elig[rng.weighted(&w)];
                        let wage = uah_to_minor(rng.lognormal(prof.wage_median, prof.wage_sigma) * (1.0 + c.me.skill as f64 / 200.0));
                        if wage as f64 > c.me.wage_minor as f64 * 1.03 {
                            fx.push(Delta::SetJob { profession: Some(prof.id.clone()), wage_minor: wage });
                            fx.push(stat(Stat::Mood, 6.0));
                            a.note = format!("found a job: {} at {:.0} UAH/month", prof.title, wage as f64 / 100.0);
                        } else {
                            a.note = "only found offers no better than the current job".into();
                        }
                    }
                }
            }
        }
        a.effects.extend(fx.into_iter().map(|d| (id, d)));
    }

    fn mv(&self, c: &Ctx, rng: &mut Rng, to: &str, a: &mut ResolvedAction) {
        let Some(d) = self.pack.district(to) else {
            a.note = format!("no such district '{to}'");
            return;
        };
        if d.id == c.me.district {
            a.note = "already lives there".into();
            return;
        }
        let cost = self.pack.item("moving_service", Tier::Standard).map(|it| self.pack.quote(it, &c.me.district, c.at, rng));
        let cost_minor = cost.as_ref().map(|p| p.minor).unwrap_or(0);
        if c.cash < cost_minor {
            a.note = "cannot afford to move".into();
            a.price = cost;
            return;
        }
        a.ok = true;
        a.minutes = 480;
        if cost_minor > 0 {
            a.effects.push((c.me.id, Delta::Cash { amount: -cost_minor }));
        }
        a.effects.push((c.me.id, Delta::MoveTo { district: d.id.clone() }));
        a.price = cost;
        a.note = format!("moved to {}", d.name);
    }

    fn say(&self, c: &Ctx, rng: &mut Rng, to: ResidentId, text: &str, a: &mut ResolvedAction) -> Result<()> {
        let id = c.me.id;
        match c.world.residents.get(&to) {
            Some(t) if t.alive && to != id && t.district == c.me.district => {
                let p = self.brain.social(self.store, &SocialRequest { view: c.view.clone(), to, text: text.to_string() })?;
                a.ok = true;
                a.minutes = 30;
                if rng.chance(p) {
                    a.effects.push((id, Delta::Relation { with: to, d: 0.06 }));
                    a.effects.push((to, Delta::Relation { with: id, d: 0.06 }));
                    a.effects.push((id, stat(Stat::Mood, 2.0)));
                    a.effects.push((to, stat(Stat::Mood, 2.0)));
                    a.note = format!("talked with {} and it went well", t.name);
                } else {
                    a.effects.push((id, Delta::Relation { with: to, d: -0.02 }));
                    a.effects.push((to, Delta::Relation { with: id, d: -0.02 }));
                    a.effects.push((id, stat(Stat::Mood, -1.0)));
                    a.effects.push((to, stat(Stat::Mood, -1.0)));
                    a.note = format!("an awkward conversation with {}", t.name);
                }
            }
            _ => a.note = "that person is not within reach".into(),
        }
        Ok(())
    }

    fn transfer(&self, c: &Ctx, to: ResidentId, amount: i64, a: &mut ResolvedAction) {
        let id = c.me.id;
        let Some(t) = c.world.residents.get(&to).filter(|t| t.alive && to != id) else {
            a.note = "recipient not found".into();
            return;
        };
        if amount <= 0 || amount > c.cash {
            a.note = "not enough money for that transfer".into();
            return;
        }
        a.ok = true;
        a.minutes = 10;
        a.effects.push((id, Delta::Cash { amount: -amount }));
        a.effects.push((to, Delta::Cash { amount }));
        a.effects.push((id, Delta::Relation { with: to, d: 0.08 }));
        a.effects.push((to, Delta::Relation { with: id, d: 0.08 }));
        a.effects.push((to, stat(Stat::Mood, 2.0)));
        a.note = format!("gave {} {:.0} UAH", t.name, amount as f64 / 100.0);
    }
}
