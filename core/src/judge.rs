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
use crate::social;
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

/// Ids handed out while resolving one wish, so two new things in the same wish never collide.
struct Alloc {
    post: PostId,
    biz: BusinessId,
}

fn clip(s: &str, n: usize) -> String {
    s.trim().chars().take(n).collect()
}

fn stat(s: Stat, d: f32) -> Delta {
    Delta::Stat { stat: s, d }
}

impl Judge<'_> {
    /// `inbox` is the mail the resident had in front of them when they decided: by now it counts as
    /// read, but a wish like "reply to Ihor" can only be carried out knowing what Ihor wrote.
    pub fn resolve(&self, world: &World, who: ResidentId, intent: &str, planned: &[Primitive], at: SimTime, inbox: &[InboxView]) -> Result<Vec<ResolvedAction>> {
        let me = &world.residents[&who];
        let mut view = world.view(who, at);
        if !inbox.is_empty() {
            view.inbox = inbox.to_vec();
        }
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
        let mut alloc = Alloc { post: world.next_post_id(), biz: world.next_business_id() };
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
                Primitive::Message { to, text } => self.message(&c, *to, text, &mut a),
                Primitive::Post { text, topic } => self.post(&c, &mut rng, &mut alloc, text, topic, &mut a),
                Primitive::Follow { who } => self.follow(&c, *who, &mut a),
                Primitive::StartBusiness { name, archetype, pitch, capital_uah } => {
                    self.start_business(&c, &mut alloc, name, archetype, pitch, *capital_uah, &mut a)?
                }
                Primitive::SeekFunding { business, amount_uah, equity_pct } => self.seek_funding(&c, *business, *amount_uah, *equity_pct, &mut a),
                Primitive::Invest { business, amount_uah } => self.invest(&c, *business, *amount_uah, &mut a),
                Primitive::Hire { business, person, wage_uah } => self.hire(&c, &mut rng, *business, *person, *wage_uah, &mut a),
                Primitive::Apply { business } => self.apply_for_job(&c, &mut rng, *business, &mut a),
                Primitive::Advertise { business, budget_uah } => self.advertise(&c, *business, *budget_uah, &mut a),
                Primitive::CloseBusiness { business } => self.close_business(&c, *business, &mut a),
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

// Social life and business.
impl Judge<'_> {
    fn owned_business<'w>(&self, c: &Ctx<'w>, id: BusinessId) -> Option<&'w crate::world::Business> {
        c.world.businesses.get(&id).filter(|b| b.open && b.owner == c.me.id)
    }

    fn message(&self, c: &Ctx, to: ResidentId, text: &str, a: &mut ResolvedAction) {
        let id = c.me.id;
        match c.world.residents.get(&to) {
            Some(t) if t.alive && to != id => {
                if c.me.msgs_today(c.at) >= self.pack.social.max_messages_per_day {
                    a.note = "has already sent too many messages today".into();
                    return;
                }
                let text = clip(text, 400);
                if text.is_empty() {
                    a.note = "an empty message".into();
                    return;
                }
                a.ok = true;
                a.minutes = (3 + text.chars().count() as i64 / 30).min(25);
                a.effects.push((id, Delta::Message { to, text }));
                a.effects.push((id, Delta::Relation { with: to, d: 0.02 }));
                a.effects.push((to, Delta::Relation { with: id, d: 0.02 }));
                a.note = format!("messaged {}", t.name);
            }
            _ => a.note = "there is no such person to message".into(),
        }
    }

    fn post(&self, c: &Ctx, rng: &mut Rng, alloc: &mut Alloc, text: &str, topic: &str, a: &mut ResolvedAction) {
        if c.me.posts_today(c.at) >= self.pack.social.max_posts_per_day {
            a.note = "has already posted enough today".into();
            return;
        }
        let text = clip(text, 500);
        if text.is_empty() {
            a.note = "an empty post".into();
            return;
        }
        let e = social::post_engagement(&self.pack.social, c.me, c.world.seed, rng);
        a.ok = true;
        a.minutes = (15 + text.chars().count() as i64 / 12).min(90);
        let id = alloc.post;
        alloc.post += 1;
        a.effects.push((c.me.id, Delta::Post { id, text, topic: clip(topic, 40), likes: e.likes, comments: e.comments, new_followers: e.new_followers }));
        let mood = (e.likes as f32 / 10.0).min(6.0) - if e.likes == 0 { 1.0 } else { 0.0 };
        a.effects.push((c.me.id, stat(Stat::Mood, mood)));
        a.note = format!("posted: {} likes, {} comments, {} new followers", e.likes, e.comments, e.new_followers);
    }

    fn follow(&self, c: &Ctx, who: ResidentId, a: &mut ResolvedAction) {
        match c.world.residents.get(&who) {
            Some(t) if t.alive && who != c.me.id => {
                if c.me.following.contains(&who) {
                    a.note = format!("already follows {}", t.name);
                    return;
                }
                a.ok = true;
                a.minutes = 2;
                a.effects.push((c.me.id, Delta::Follow { target: who }));
                a.note = format!("followed {}", t.name);
            }
            _ => a.note = "there is no such account to follow".into(),
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn start_business(&self, c: &Ctx, alloc: &mut Alloc, name: &str, archetype: &str, pitch: &str, capital_uah: f64, a: &mut ResolvedAction) -> Result<()> {
        let Some(arch) = self.pack.archetype(archetype).or_else(|| self.pack.archetype("other")) else {
            a.note = "no such kind of business".into();
            return Ok(());
        };
        let name = clip(name, 60);
        if name.is_empty() {
            a.note = "a business needs a name".into();
            return Ok(());
        }
        if c.world.businesses.values().filter(|b| b.open && b.owner == c.me.id).count() >= 2 {
            a.note = "already runs two businesses".into();
            return Ok(());
        }
        let infl = self.pack.inflation_at(c.at);
        let capital = uah_to_minor(capital_uah);
        let minimum = uah_to_minor(arch.min_capital_uah * infl);
        if capital < minimum {
            a.note = format!("needs at least {:.0} UAH to start: {}", minimum as f64 / 100.0, arch.title);
            return Ok(());
        }
        if c.cash < capital {
            a.note = format!("cannot afford to put {:.0} UAH into a new business", capital as f64 / 100.0);
            return Ok(());
        }
        let pitch = clip(pitch, 300);
        let fit = self
            .brain
            .assess_business(self.store, &BusinessRequest { view: c.view.clone(), name: name.clone(), archetype: arch.id.clone(), pitch: pitch.clone(), capital_uah })?
            .clamp(0.0, 1.0);
        let id = alloc.biz;
        alloc.biz += 1;
        a.ok = true;
        a.minutes = 360;
        a.effects.push((c.me.id, Delta::Cash { amount: -capital }));
        a.effects.push((
            c.me.id,
            Delta::FoundBusiness {
                id,
                name: name.clone(),
                archetype: arch.id.clone(),
                pitch,
                fit: fit as f32,
                capital_minor: capital,
                district: c.me.district.clone(),
                target_staff: arch.target_staff,
                wage_minor: uah_to_minor(arch.wage_uah),
            },
        ));
        a.effects.push((c.me.id, stat(Stat::Mood, 4.0)));
        a.note = format!("founded {name} ({}) with {:.0} UAH; market fit rated {:.0}%", arch.id, capital as f64 / 100.0, fit * 100.0);
        Ok(())
    }

    fn seek_funding(&self, c: &Ctx, business: BusinessId, amount_uah: f64, equity_pct: f64, a: &mut ResolvedAction) {
        let Some(b) = self.owned_business(c, business) else {
            a.note = "that is not your open business".into();
            return;
        };
        if amount_uah < 1000.0 || !(1.0..=49.0).contains(&equity_pct) {
            a.note = "an ask needs at least 1000 UAH and 1-49% equity".into();
            return;
        }
        a.ok = true;
        a.minutes = 90;
        a.effects.push((c.me.id, Delta::FundingAsk { id: business, amount_minor: uah_to_minor(amount_uah), equity_pct: (equity_pct / 100.0) as f32 }));
        a.note = format!("asked investors for {:.0} UAH for {:.0}% of {}", amount_uah, equity_pct, b.name);
    }

    fn invest(&self, c: &Ctx, business: BusinessId, amount_uah: f64, a: &mut ResolvedAction) {
        let Some(b) = c.world.businesses.get(&business).filter(|b| b.open && b.owner != c.me.id) else {
            a.note = "there is no such business to invest in".into();
            return;
        };
        let Some((ask, equity)) = b.funding_ask else {
            a.note = format!("{} is not looking for investors", b.name);
            return;
        };
        let amount = uah_to_minor(amount_uah).min(ask);
        if amount < 100_000 {
            a.note = "an investment needs at least 1000 UAH".into();
            return;
        }
        if c.cash < amount {
            a.note = format!("cannot afford to invest {:.0} UAH", amount as f64 / 100.0);
            return;
        }
        let share = equity * (amount as f32 / ask as f32);
        if b.stakes.values().sum::<f32>() + share > 0.8 {
            a.note = "the owner cannot give away more of the company".into();
            return;
        }
        let remaining = ask - amount;
        let id = c.me.id;
        a.ok = true;
        a.minutes = 120;
        a.effects.push((id, Delta::Cash { amount: -amount }));
        a.effects.push((id, Delta::BusinessCash { id: business, amount }));
        a.effects.push((id, Delta::Stake { business, pct: share }));
        a.effects.push((
            id,
            Delta::FundingAsk { id: business, amount_minor: if remaining >= 100_000 { remaining } else { 0 }, equity_pct: equity * (1.0 - amount as f32 / ask as f32) },
        ));
        a.effects.push((id, Delta::Relation { with: b.owner, d: 0.05 }));
        a.effects.push((b.owner, Delta::Relation { with: id, d: 0.05 }));
        a.note = format!("invested {:.0} UAH in {} for a {:.1}% stake", amount as f64 / 100.0, b.name, share * 100.0);
    }

    fn hire(&self, c: &Ctx, rng: &mut Rng, business: BusinessId, person: ResidentId, wage_uah: f64, a: &mut ResolvedAction) {
        let Some(b) = self.owned_business(c, business) else {
            a.note = "that is not your open business".into();
            return;
        };
        let Some(p) = c.world.residents.get(&person).filter(|p| p.alive && p.id != c.me.id) else {
            a.note = "there is no such person to hire".into();
            return;
        };
        if p.employer == Some(business) {
            a.note = format!("{} already works there", p.name);
            return;
        }
        if b.employees.len() as u32 >= b.target_staff * 2 {
            a.note = "the business has no room for more staff".into();
            return;
        }
        let infl = self.pack.inflation_at(c.at);
        let typical = b.wage_minor as f64 * infl;
        let offer_now = (wage_uah * 100.0).clamp(typical * 0.5, typical * 4.0);
        let offer_base = (offer_now / infl).round() as i64;
        if b.cash_minor < 3 * offer_now as i64 {
            a.note = "the business cannot yet afford another salary".into();
            return;
        }
        let jobless = p.employer.is_none() && p.wage_minor <= 0;
        let better = offer_base as f64 > p.wage_minor as f64 * 1.15;
        let mut chance = if jobless { 0.7 } else if better { 0.5 } else { 0.08 };
        chance *= 0.7 + 0.3 * p.traits.agreeableness as f64;
        a.ok = true;
        a.minutes = 45;
        if rng.chance(chance) {
            a.effects.push((person, Delta::Employ { business, wage_minor: offer_base }));
            a.effects.push((person, stat(Stat::Mood, 3.0)));
            a.effects.push((c.me.id, Delta::Relation { with: person, d: 0.03 }));
            a.effects.push((person, Delta::Relation { with: c.me.id, d: 0.03 }));
            a.note = format!("hired {} at {:.0} UAH a month", p.name, offer_now / 100.0);
        } else {
            a.note = format!("{} turned down the offer", p.name);
        }
    }

    fn apply_for_job(&self, c: &Ctx, rng: &mut Rng, business: BusinessId, a: &mut ResolvedAction) {
        let Some(b) = c.world.businesses.get(&business).filter(|b| b.open && b.owner != c.me.id) else {
            a.note = "there is no such business to apply to".into();
            return;
        };
        if c.me.employer == Some(business) {
            a.note = format!("already works at {}", b.name);
            return;
        }
        if b.employees.len() as u32 >= b.target_staff {
            a.note = format!("{} has no openings", b.name);
            return;
        }
        a.ok = true;
        a.minutes = 90;
        let offer_base = (b.wage_minor as f64 * rng.lognormal(1.0, 0.2)).round() as i64;
        if c.me.wage_minor > 0 && (offer_base as f64) < c.me.wage_minor as f64 * 1.1 {
            a.note = format!("{} offered no better than the current job", b.name);
            return;
        }
        let jobless = c.me.employer.is_none() && c.me.wage_minor <= 0;
        let chance = 0.25 + c.me.skill as f64 / 250.0 + if jobless { 0.25 } else { 0.0 };
        if rng.chance(chance) {
            a.effects.push((c.me.id, Delta::Employ { business, wage_minor: offer_base }));
            a.effects.push((c.me.id, stat(Stat::Mood, 6.0)));
            a.note = format!("got a job at {}", b.name);
        } else {
            a.note = format!("was not hired by {}", b.name);
        }
    }

    fn advertise(&self, c: &Ctx, business: BusinessId, budget_uah: f64, a: &mut ResolvedAction) {
        let Some(b) = self.owned_business(c, business) else {
            a.note = "that is not your open business".into();
            return;
        };
        let budget = uah_to_minor(budget_uah);
        if budget < 10_000 || c.cash < budget {
            a.note = "not enough money for that advertising budget".into();
            return;
        }
        let arch = self.pack.archetype(&b.archetype).or_else(|| self.pack.archetype("other")).expect("other archetype");
        let reference = arch.revenue_median_uah * 100.0 * 0.1;
        let boost = (0.5 * (budget as f64 / reference).min(1.0)) as f32;
        a.ok = true;
        a.minutes = 60;
        a.effects.push((c.me.id, Delta::Cash { amount: -budget }));
        a.effects.push((c.me.id, Delta::BusinessMarketing { id: business, boost }));
        a.note = format!("spent {:.0} UAH advertising {}", budget as f64 / 100.0, b.name);
    }

    fn close_business(&self, c: &Ctx, business: BusinessId, a: &mut ResolvedAction) {
        let Some(b) = self.owned_business(c, business) else {
            a.note = "that is not your open business".into();
            return;
        };
        a.ok = true;
        a.minutes = 60;
        a.effects.push((c.me.id, Delta::CloseBiz { id: business }));
        a.effects.push((c.me.id, stat(Stat::Mood, -5.0)));
        a.note = format!("closed {}", b.name);
    }
}
