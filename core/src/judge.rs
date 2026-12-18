//! The judge turns a resident's free-text wish into consequences.
//!
//! Pipeline: the mind decomposes the wish into basic actions; code then checks time, money,
//! place and who is reachable; prices come from the world pack; dice are keyed, not shared.
//! The model is consulted for one open-ended judgement only (does a social move land well).
//! Everything is reduced to the same few resources: time, money, place, body, relationships.

use crate::legal::{self, Right};
use crate::market::{self, Pick};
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

pub(crate) fn raise_block(me: &Resident, at: SimTime) -> Option<&'static str> {
    if me.profession.is_none() || me.wage_minor <= 0 {
        Some("has no job to ask a raise in")
    } else if me.job_since.is_some_and(|s| at.0 - s.0 < 180 * MIN_PER_DAY) {
        Some("too soon: less than six months in this job")
    } else if me.last_raise.is_some_and(|s| at.0 - s.0 < 270 * MIN_PER_DAY) {
        Some("had a raise less than nine months ago")
    } else {
        None
    }
}

pub(crate) fn wage_cap(pack: &Pack, me: &Resident) -> i64 {
    pack.profession(me.profession.as_deref().unwrap_or(""))
        .map(|p| uah_to_minor(pack.local_wage(&me.city, p) * libm::exp(2.0 * p.wage_sigma)))
        .unwrap_or(i64::MAX)
}

// Improvise can change cash and mood but cannot create a bank ledger entry.
// Catch explicit savings claims in the supported narration languages.
fn claims_deposit(outcome: &str) -> bool {
    let text = outcome.to_lowercase().replace('ё', "е");
    ["на сберегательн", "на накопительн", "на депозит", "на банковский вклад",
     "into a savings account", "to a savings account", "deposited money", "aufs sparkonto"]
        .iter().any(|term| text.contains(term))
}

pub struct Judge<'a> {
    pub pack: &'a Pack,
    pub brain: &'a Brain,
    pub store: &'a Store,
}

struct Ctx<'w> {
    world: &'w World,
    me: &'w Resident,
    view: &'w JudgeView<'w>,
    at: SimTime,
    cash: i64,
}

// This snapshot is private to a single call to resolve(). World and the
// resident's original decision context are immutable for its full lifetime.
// No cache spans residents, actions, days, worlds, or model calls.
struct JudgeView<'a> {
    cell: std::cell::OnceCell<ResidentView>,
    world: &'a World,
    who: ResidentId,
    at: SimTime,
    context: &'a DecisionContext,
    profile: Option<&'a crate::profiling180::Counters>,
}
impl JudgeView<'_> {
    fn get(&self) -> &ResidentView {
        self.cell.get_or_init(|| {
            let start = crate::profiling180::start(self.profile);
            // Preserve the original judge projection (including its as-of
            // semantics); this is not a truncated copy of the reflection.
            let mut view = self.world.view(self.who, self.at);
            if !self.context.inbox.is_empty() {
                view.inbox = self.context.inbox.clone();
            }
            view.destinations = self.context.destinations.clone();
            view.move_plan = self.context.move_plan.clone();
            view.finance = self.context.finance.clone();
            crate::profiling180::finish(self.profile, crate::profiling180::Stage::JudgeView, start);
            view
        })
    }
}

/// Ids handed out while resolving one wish, so two new things in the same wish never collide.
struct Alloc {
    post: PostId,
    biz: BusinessId,
    /// Tracked things (property, vehicles) and loans taken in this wish.
    assets: u32,
    loans: u32,
}

fn clip(s: &str, n: usize) -> String {
    s.trim().chars().take(n).collect()
}

fn words(s: &str) -> std::collections::BTreeSet<String> {
    s.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| w.chars().count() > 2).map(String::from).collect()
}

/// How alike two texts are, 0..1 (shared words over all words).
fn similarity(a: &str, b: &str) -> f64 {
    let (x, y) = (words(a), words(b));
    if x.is_empty() || y.is_empty() {
        return 0.0;
    }
    x.intersection(&y).count() as f64 / x.union(&y).count() as f64
}

fn stat(s: Stat, d: f32) -> Delta {
    Delta::Stat { stat: s, d }
}

impl Judge<'_> {
    /// `context` is what the resident had in front of them when they decided (their mail, the places
    /// they could go): a wish like "reply to Ihor" can only be carried out knowing what Ihor wrote.
    pub fn resolve(&self, world: &World, who: ResidentId, intent: &str, planned: &[Primitive], at: SimTime, context: &DecisionContext) -> Result<Vec<ResolvedAction>> {
        self.resolve_profiled(world, who, intent, planned, at, context, false, None)
    }
    pub(crate) fn resolve_profiled(&self, world: &World, who: ResidentId, intent: &str, planned: &[Primitive], at: SimTime, context: &DecisionContext, lazy_view: bool, profile: Option<&crate::profiling180::Counters>) -> Result<Vec<ResolvedAction>> {
        let me = &world.residents[&who];
        if me.deployed {
            let mut a = ResolvedAction::new(Primitive::Noop);
            a.note = "is serving in the army".into();
            return Ok(vec![a]);
        }
        if let Some(until) = me.jail_until.filter(|u| *u > at) {
            let mut a = ResolvedAction::new(Primitive::Noop);
            a.note = format!("is in prison until {}", until.date_string());
            return Ok(vec![a]);
        }
        let view = JudgeView { cell: Default::default(), world, who, at, context, profile };
        if !lazy_view {
            view.get();
        }
        // A plan of nothing but "noop" (or actions the reader could not make sense of) is no plan.
        let planned: Vec<Primitive> = planned.iter().filter(|p| !matches!(p, Primitive::Noop)).cloned().collect();
        let prims = if planned.is_empty() {
            self.brain.decompose(self.store, &DecomposeRequest { view: view.get().clone(), intent: intent.to_string() })?
        } else {
            planned
        };
        // Something the catalog does not sell is still something a person can buy: the arbiter
        // prices it.
        let prims: Vec<Primitive> = prims
            .into_iter()
            .map(|p| match &p {
                Primitive::Buy { category, tier, .. } if self.pack.item_or_standard(category, *tier).is_none() && self.pack.nearest_category(category).is_none() => Primitive::Improvise { wish: format!("buy {category}") },
                _ => p,
            })
            .collect();
        // Nothing in the rules covers this wish: an arbiter says what plausibly happens, and code
        // keeps the answer within what one wish can do.
        let prims = if prims.is_empty() { vec![Primitive::Improvise { wish: intent.to_string() }] } else { prims };

        let ih = fnv1a(intent.as_bytes());
        let mut alloc = Alloc { post: world.next_post_id(), biz: world.next_business_id(), assets: 0, loans: 0 };
        let mut cash = me.cash_minor;
        let mut changed_plan = false;
        let mut leisure = false;
        let mut initiative = false;
        let mut changed_project = false;
        let mut changed_society = false;
        let mut used = 0i64;
        let mut out = Vec::new();
        for (i, p) in prims.into_iter().take(MAX_PRIMITIVES).enumerate() {
            let mut rng = Rng::keyed(world.seed, &[who as u64, at.0 as u64, i as u64, ih]);
            let mut a = ResolvedAction::new(p.clone());
            if initiative {
                a.note = "После инициативы нужен отдельный ход".into();
                out.push(a);
                continue;
            }
            if used >= MIN_PER_DAY {
                a.note = "no time left today".into();
                out.push(a);
                continue;
            }
            let c = Ctx { world, me, view: &view, at, cash };
            let social = matches!(p, Primitive::Society { .. } | Primitive::CreateGroup { .. }
                | Primitive::JoinGroup { .. } | Primitive::LeaveGroup { .. });
            if leisure && matches!(p,Primitive::SpendTime{activity:Activity::Study,..}){
                a.note="На сегодня уже есть планы".into();out.push(a);continue
            }
            if social && changed_society {
                a.note = "Один шаг по общественным делам на намерение".into();
                out.push(a);
                continue;
            }
            match &p {
                Primitive::Society { action } => {
                    use crate::society::{Action, Change};
                    match world.society.validate(world, who, at, cash, action) {
                        Err(reason) => a.note = reason.into(),
                        Ok(Change::Found(id, name)) => {
                            a.ok = true;
                            a.minutes = 120;
                            a.note = format!("Создана организация «{name}»");
                            a.effects.push((who, Delta::GroupCreate { id, name, topic: "по приглашению".into() }));
                        }
                        Ok(Change::Local(note)) => {
                            a.ok = true;
                            a.minutes = 20;
                            a.note = note;
                        }
                        Ok(Change::Mail(to, text)) => {
                            self.message(&c, to, &text, &mut a);
                            if a.ok {
                                a.note = text;
                                if matches!(action, Action::Deliver { .. }) {
                                    a.minutes += 60;
                                    a.effects.push((who, stat(Stat::Energy, -6.0)));
                                    if let Some(job) = &c.me.occupation
                                        && job.schedule == WorkSchedule::Freelance
                                    {
                                        a.effects.push((who, crate::life::experience(c.world, c.me, c.at, &job.field, "work", 60)));
                                    }
                                }
                            }
                        }
                        Ok(Change::Payment(to, amount)) => {
                            a.ok = true;
                            a.minutes = 10;
                            a.note = format!("Работа принята · оплачено {} ₴", amount / 100);
                            a.effects.push((who, Delta::Cash { amount: -amount }));
                            a.effects.push((to, Delta::Cash { amount }));
                            a.effects.push((to, Delta::Remember { text: a.note.clone() }));
                            for (id, with) in [(who, to), (to, who)] {
                                a.effects.push((id, Delta::Relation { with, d: 0.05 }));
                            }
                        }
                        Ok(Change::Publish(text, topic)) => {
                            self.post(&c, &mut rng, &mut alloc, &text, &topic, &mut a);
                            if a.ok { a.note = format!("Решение опубликовано · {text}"); }
                        }
                    }
                    if a.ok && used + a.minutes > MIN_PER_DAY {
                        a = ResolvedAction::new(p.clone());
                        a.note = "Сегодня уже не хватит времени".into();
                    }
                }
                Primitive::Leisure { choice } => {
                    if leisure { a.note = "На сегодня уже есть планы".into(); }
                    else {
                        crate::life::resolve(world,me,at,cash,choice,&mut a);
                        if used+a.minutes>MIN_PER_DAY{a=ResolvedAction::new(p.clone());a.note="Не хватит времени".into();}
                        leisure=a.ok;
                    }
                }
                Primitive::Buy { category, tier, seller } => self.buy(&c, &mut rng, category, *tier, *seller, &mut a),
                Primitive::SpendTime { activity, minutes } => self.spend_time(&c, &mut rng, *activity, *minutes, &mut a),
                Primitive::Move { to } => self.mv(&c, &mut rng, to, &mut a),
                Primitive::Say { to, text } => self.say(&c, &mut rng, *to, text, &mut a)?,
                Primitive::Meet { who, place } => self.meet(&c, &mut rng, *who, place, &mut a),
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
                Primitive::AddProduct { business, name, category, price_uah, quality } => self.add_product(&c, *business, name, category, *price_uah, *quality, &mut a),
                Primitive::SetPrice { business, product, price_uah } => self.set_price(&c, *business, product, *price_uah, &mut a),
                Primitive::Research { country } => self.research(&c, country, &mut a),
                Primitive::Travel { city, days } => self.travel(&c, city, *days, &mut a),
                Primitive::ApplyVisa { country } => self.apply_visa(&c, &mut rng, country, &mut a),
                Primitive::ApplyResidence { path } => self.apply_residence(&c, &mut rng, path, &mut a),
                Primitive::SeekForeignJob { country } => self.seek_foreign_job(&c, &mut rng, country, &mut a),
                Primitive::Relocate { city } => self.relocate(&c, &mut rng, city, &mut a),
                Primitive::PlanMove { city } => self.plan_move(&c, city, &mut a),
                Primitive::DropMovePlan => self.drop_move_plan(&c, &mut a),
                Primitive::StudyLanguage { language, minutes } => self.study_language(&c, language, *minutes, &mut a),
                Primitive::ApplyCitizenship { country } => self.apply_citizenship(&c, &mut rng, country, &mut a),
                Primitive::Date { who } => self.date(&c, &mut rng, *who, &mut a),
                Primitive::Propose { who } => self.propose(&c, &mut rng, *who, &mut a),
                Primitive::Breakup => self.breakup(&c, &mut a),
                Primitive::SeeDoctor => self.see_doctor(&c, &mut a),
                Primitive::CreateGroup { name, topic } => {
                    let mine = c.world.groups.values().filter(|g| g.members.contains(&c.me.id)).count();
                    let name = clip(name, 50);
                    if mine >= 4 {
                        a.note = "already in four groups: no time for more".into();
                    } else if name.trim().is_empty() {
                        a.note = "a group needs a name".into();
                    } else if c.world.groups.values().any(|g| g.name.eq_ignore_ascii_case(&name)) {
                        a.note = format!("a group called '{name}' already exists: join it instead");
                    } else {
                        let id = c.world.last_group + 1;
                        a.ok = true;
                        a.minutes = 120;
                        a.effects.push((c.me.id, Delta::GroupCreate { id, name: name.clone(), topic: clip(topic, 40) }));
                        a.note = format!("founded the group \"{name}\"");
                    }
                }
                Primitive::JoinGroup { group } => match c.world.groups.get(group) {
                    None => a.note = "there is no such group".into(),
                    Some(_) if !world.society.may_join(who, *group, at) => a.note = "Нужно действующее приглашение".into(),
                    Some(g) if g.members.len() >= 40 => a.note = "В группе нет мест".into(),
                    Some(g) if g.members.contains(&c.me.id) => a.note = format!("is already in {}", g.name),
                    Some(g) if c.world.groups.values().filter(|x| x.members.contains(&c.me.id)).count() >= 4 => a.note = format!("cannot join {}: already in four groups", g.name),
                    Some(g) => {
                        a.ok = true;
                        a.minutes = 60;
                        a.effects.push((c.me.id, Delta::GroupJoin { id: *group }));
                        a.note = format!("joined {} ({} members)", g.name, g.members.len() + 1);
                    }
                },
                Primitive::LeaveGroup { group } => {
                    if c.world.groups.get(group).is_some_and(|g| g.members.contains(&c.me.id)) {
                        a.ok = true;
                        a.minutes = 10;
                        a.effects.push((c.me.id, Delta::GroupLeave { id: *group }));
                        a.note = "left the group".into();
                    } else {
                        a.note = "is not in that group".into();
                    }
                }
                Primitive::CreateWork { work, title } => self.create_work(&c, work, title, &mut a),
                Primitive::Gift { to, category, tier } => self.gift(&c, &mut rng, *to, category, *tier, &mut a),
                Primitive::HostEvent { event, guests, budget_uah } => self.host_event(&c, &mut rng, event, guests, *budget_uah, &mut a),
                Primitive::BuyShares { business, amount_uah } => self.buy_shares(&c, *business, *amount_uah, &mut a),
                Primitive::SellShares { business, shares } => self.sell_shares(&c, *business, *shares, &mut a),
                Primitive::ListCompany { business, pct } => self.list_company(&c, *business, *pct, &mut a),
                Primitive::Crime { crime, victim } => self.commit_crime(&c, &mut rng, crime, *victim, &mut a),
                Primitive::PlanFamily { want } => {
                    a.ok = true;
                    a.minutes = 10;
                    a.effects.push((c.me.id, Delta::FamilyPlan { plan: if *want { FamilyPlan::Want } else { FamilyPlan::Avoid } }));
                    a.note = if *want { "decided to try for a child".into() } else { "decided to avoid having a child for now".into() };
                }
                Primitive::Quit => self.quit(&c, &mut a),
                Primitive::AskRaise => self.ask_raise(&c, &mut rng, &mut a),
                Primitive::ChangeProfession { profession } => self.change_profession(&c, &mut rng, profession, &mut a),
                Primitive::Enroll { program } => self.enroll(&c, program, &mut a),
                Primitive::DropOut => self.drop_out(&c, &mut a),
                Primitive::Borrow { amount_uah, months, purpose } => self.borrow(&c, *amount_uah, *months, purpose, &mut a),
                Primitive::Repay { amount_uah } => self.repay(&c, *amount_uah, &mut a),
                Primitive::Deposit { amount_uah } => self.deposit(&c, *amount_uah, &mut a),
                Primitive::Withdraw { amount_uah } => self.withdraw(&c, *amount_uah, &mut a),
                Primitive::BuyHome { district } => self.buy_home(&c, district, &mut a),
                Primitive::SellHome => self.sell_home(&c, &mut a),
                Primitive::BuyProperty { what, district } => self.buy_property(&c, &mut alloc, what, district, &mut a),
                Primitive::SellProperty { id } => self.sell_property(&c, *id, &mut a),
                Primitive::RentOut { id } => self.rent_out(&c, &mut rng, *id, &mut a),
                Primitive::EndRent { id } => self.end_rent(&c, *id, &mut a),
                Primitive::MoveInto { id } => self.move_into(&c, *id, &mut a),
                Primitive::BuyCar { class, used } => self.buy_car(&c, &mut rng, &mut alloc, class, *used, &mut a),
                Primitive::SellCar { id } => self.sell_car(&c, *id, &mut a),
                Primitive::Improvise { wish } => self.improvise(&c, wish, &mut a)?,
                Primitive::Discovery { action } => {
                    if i > 0 || used > 0 {
                        a.note = "Для научного шага нужно отдельное намерение".into();
                    } else {
                        match world.discovery.validate_at(world, at, who, MIN_PER_DAY - used, action) {
                            Ok(event) => {
                                a.minutes = event.cost().minutes;
                                a.effects = event.debits();
                                a.effects.push((who, Delta::Discovery { event: Box::new(event) }));
                                a.ok = true;
                                initiative = true;
                                a.note = match action {
                                    crate::discovery::Action::Register { id, .. } => format!("Исследование №{id} зарегистрировано"),
                                    crate::discovery::Action::Review { id, .. } => format!("Проведена независимая проверка №{id}"),
                                    crate::discovery::Action::Withdraw { id } => format!("Публикация №{id} отозвана"),
                                };
                            }
                            Err(reason) => a.note = reason.into(),
                        }
                    }
                }
                Primitive::Initiative { action } => {
                    if initiative || used > 0 || leisure {
                        a.note = "Выделите отдельное намерение для инициативы".into();
                    } else {
                        match crate::initiatives::resolve(world, who, at, cash, action) {
                            Ok(resolved) => {
                                a = resolved;
                                initiative = true;
                            }
                            Err(reason) => a.note = reason.into(),
                        }
                    }
                }
                Primitive::Collaborate { .. }
                | Primitive::ProjectReply { .. }
                | Primitive::Contribute { .. }
                | Primitive::StopProject { .. } => {
                    use crate::projects::Change;
                    if changed_project {
                        a.note = "Один шаг совместной работы на намерение".into();
                    } else {
                        match world.projects.validate(world, who, at, &p) {
                            Err(reason) => a.note = reason.into(),
                            Ok(Change::Mail(to, text)) => {
                                self.message(&c, to, &text, &mut a);
                                if a.ok {
                                    a.note = text;
                                }
                            }
                            Ok(Change::Work {
                                partner,
                                finished,
                                minutes,
                            }) => {
                                if used + i64::from(minutes) > MIN_PER_DAY {
                                    a.note = "Сегодня уже не хватит времени".into();
                                } else {
                                    a.minutes = minutes.into();
                                    a.ok = true;
                                    a.effects.push((who, stat(Stat::Energy, -(minutes as f32) / 10.0)));

                                    a.note = format!("Вклад в общий черновик · {minutes} мин");
                                    if finished {
                                        a.note.push_str(" · Работа завершена");
                                        for (id, with) in [(who, partner), (partner, who)] {
                                            a.effects.push((id, Delta::Relation { with, d: 0.06 }));
                                            a.effects.push((id, stat(Stat::Mood, 4.0)));
                                        }
                                    }
                                }
                            }
                        }
                        changed_project = a.ok;
                    }
                }
                Primitive::Plan { .. } | Primitive::Review { .. } => {
                    if changed_plan {
                        a.note = "Один шаг планирования на намерение".into();
                    } else {
                        self.plan(&c, &p, &mut a);
                        changed_plan = a.ok;
                    }
                }
                Primitive::Noop => a.note = "nothing to do".into(),
            }
            if a.ok {
                leisure |= matches!(p,Primitive::SpendTime{activity:Activity::Study,..});
                crate::life::enrich(world,me,at,&mut a);
                changed_society |= social;
                used += a.minutes;
                cash += a.cash_delta_for(who);
            }
            out.push(a);
        }
        Ok(out)
    }

    fn buy(&self, c: &Ctx, rng: &mut Rng, category: &str, tier: Tier, seller: Option<BusinessId>, a: &mut ResolvedAction) {
        // The model may name the thing in its own words: take the nearest real item.
        let resolved = if self.pack.item_or_standard(category, tier).is_some() { None } else { self.pack.nearest_category(category) };
        let category = resolved.as_deref().unwrap_or(category);
        let Some(item) = self.pack.item_or_standard(category, tier) else {
            a.note = format!("'{category}' is not sold in this world yet");
            return;
        };
        // Businesses run by residents compete for the sale with the world outside.
        if let Some(leaf) = self.pack.classify(&category.replace('_', " ")).map(|l| l.id.clone()) {
            let pick = match seller {
                Some(bid) => match c.world.businesses.get(&bid).filter(|b| b.open) {
                    Some(b) => match b.products.iter().find(|p| p.category == leaf) {
                        Some(p) => Pick::Business { id: bid, product: p.id, price_base_minor: p.price_minor, quality: p.quality },
                        None => {
                            a.note = format!("{} does not sell that", b.name);
                            return;
                        }
                    },
                    None => {
                        a.note = "that business is not open".into();
                        return;
                    }
                },
                None => market::choose_seller(self.pack, c.world, &c.me.city, &c.me.district, &leaf, rng),
            };
            if let Pick::Business { id: bid, price_base_minor, quality, .. } = pick {
                let b = &c.world.businesses[&bid];
                let price = (price_base_minor as f64 * self.pack.inflation_at(c.at)).round() as i64;
                a.minutes = item.minutes;
                if c.cash < price {
                    a.note = format!("could not afford {category} at {} ({:.0} UAH)", b.name, price as f64 / 100.0);
                    return;
                }
                a.ok = true;
                let id = c.me.id;
                a.effects.push((id, Delta::Cash { amount: -price }));
                a.effects.push((id, Delta::Sale { business: bid, amount_minor: price }));
                if item.owned {
                    a.effects.push((id, Delta::GainItem { category: item.category.clone(), tier: item.tier, valid_days: item.valid_days }));
                }
                // Better products please more.
                let scale = 0.6 + 0.8 * quality;
                for (k, v) in &item.effects {
                    if let Some(s) = Stat::parse(k).filter(|s| *s != Stat::Skill) {
                        a.effects.push((id, stat(s, *v * scale)));
                    }
                }
                a.price = Some(PriceInfo { category: category.to_string(), tier: item.tier, minor: price, provenance: Provenance::Derived, confidence: 0.5 });
                a.note = format!("bought {category} at {} for {:.0} UAH", b.name, price as f64 / 100.0);
                return;
            }
        }
        let price = self.pack.local_quote(&c.me.city, item, &c.me.district, c.at, rng,
            self.pack.city_price_factor(&c.me.city, 0.5));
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
                if let Some(s) = Stat::parse(k).filter(|s| *s != Stat::Skill) {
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
                let choice=crate::life::Choice{activity:"book".into(),subject:crate::life::field(c.me).into(),..Default::default()};
                a.ok=false;a.minutes=0;
                crate::life::resolve(c.world,c.me,c.at,c.cash,&choice,a);
                return;
            }
            Activity::WorkExtra => {
                if c.me.profession.is_none() || c.me.wage_minor <= 0 {
                    a.ok = false;
                    a.minutes = 0;
                    a.note = "has no job to take extra work in".into();
                    return;
                }
                let net = self.pack.world.demographics.net_wage_ratio;
                let monthly_hours = if c.me.occupation.as_ref().is_some_and(|j| j.schedule == WorkSchedule::PartTime) { 80.0 } else { 160.0 };
                let hourly = c.me.wage_minor as f64 * self.pack.inflation_at(c.at) * net / monthly_hours;
                let income = (hourly * h as f64 * 1.2).round() as i64;
                fx.push(Delta::Cash { amount: income });
                fx.push(stat(Stat::Energy, -6.0 * h));
                fx.push(stat(Stat::Mood, -0.5 * h));
                a.note = format!("worked extra, earned {:.0} UAH", income as f64 / 100.0);
            }
            Activity::JobSearch => {
                fx.push(stat(Stat::Energy, -2.0 * h));
                let p = (self.pack.world.labor.find_rate_per_hour * h as f64 * (1.0 + crate::life::effective(c.world,c.me,"networking",c.at) as f64 / 100.0)).min(0.7);
                if !rng.chance(p) {
                    a.note = "looked for a job, nothing came of it".into();
                } else {
                    let age = c.view.get().age;
                    // A job search turns up work close to what the person already does and earns: nobody goes from
                    // a security guard's post to a developer's chair in one afternoon.
                    let mine = (c.me.wage_minor as f64 / 100.0).max(6000.0);
                    let elig: Vec<&Profession> = self
                        .pack
                        .professions
                        .iter()
                        .filter(|p| p.hireable && p.min_age <= age && age <= p.max_age && crate::education::required_level(&p.id) <= c.me.degree_level)
                        .filter(|p| Some(&p.id) == c.me.profession.as_ref() || self.pack.local_wage(&c.me.city, p) <= 1.8 * mine)
                        .collect();
                    if elig.is_empty() {
                        a.note = "no jobs open to this resident".into();
                    } else {
                        let w: Vec<f64> = elig.iter().map(|p| p.weight).collect();
                        let prof = elig[rng.weighted(&w)];
                        // Wages follow the country; a newcomer without the language earns less at first.
                        let tongue = self.pack.country(self.pack.country_of_city(&c.me.city)).map(|k| k.languages.iter().map(|l| c.me.languages.get(l).copied().unwrap_or(0.0)).fold(0.0f32, f32::max)).unwrap_or(1.0) as f64;
                        let newcomer = if self.pack.country_of_city(&c.me.city) == c.me.citizenship { 1.0 } else { 0.55 + 0.45 * tongue };
                        let wage = uah_to_minor(rng.lognormal(self.pack.local_wage(&c.me.city, prof), prof.wage_sigma) * (1.0 + crate::life::effective(c.world,c.me,crate::life::profession_field(&prof.id),c.at) as f64 / 200.0) * (1.0 + 0.05 * c.me.degree_level as f64) * newcomer);
                        let wage = if c.me.wage_minor > 0 { wage.min((c.me.wage_minor as f64 * 1.6) as i64) } else { wage };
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

    /// Goes to see someone. Travel takes time and a little money; the other person may not be there
    /// (they never agreed, or something came up), which is what makes a plan made in chat worth keeping.
    fn meet(&self, c: &Ctx, rng: &mut Rng, who: ResidentId, place: &str, a: &mut ResolvedAction) {
        let id = c.me.id;
        let Some(t) = c.world.residents.get(&who).filter(|t| t.alive && who != id) else {
            a.note = "there is no such person to meet".into();
            return;
        };
        if t.city != c.me.city || c.me.away_now(c.at).is_some() || t.away_now(c.at).is_some() || t.deployed || t.jail_until.is_some_and(|u| u > c.at) {
            a.note = format!("{} is not here to meet", t.name);
            return;
        }
        let same = t.district == c.me.district;
        let travel = if same { 15 } else { 50 };
        let fare = if same { 0 } else { (6000.0 * self.pack.inflation_at(c.at)).round() as i64 };
        if c.cash < fare {
            a.note = format!("cannot afford the trip to {}", t.name);
            return;
        }
        let place = {
            let p = clip(place, 60);
            if p.is_empty() { "a cafe".to_string() } else { p }
        };
        let invited = c.world.paths.get(&id).and_then(|p|p.booking.as_ref())
            .is_some_and(|b|b.when==c.at&&(b.host==who||b.guest==who));
        let know = (c.me.relations.get(&who).copied().unwrap_or(0.0) + t.relations.get(&id).copied().unwrap_or(0.0)) as f64 / 2.0;
        let p_show = (0.30 + if invited { 0.40 } else { 0.0 } + 0.30 * know.max(0.0) + 0.20 * (t.traits.conscientiousness as f64 - 0.5)).clamp(0.05, 0.95);
        if !rng.chance(p_show) {
            a.ok = true;
            a.minutes = 2 * travel + 45;
            if fare > 0 {
                a.effects.push((id, Delta::Cash { amount: -fare }));
            }
            a.effects.push((id, stat(Stat::Mood, -2.0)));
            a.effects.push((id, stat(Stat::Energy, -2.0)));
            a.effects.push((id, Delta::Relation { with: who, d: -0.03 }));
            a.note = format!("went to {place} to see {}, but they did not turn up", t.name);
            return;
        }
        let warmth = 0.5 * (c.me.traits.agreeableness as f64 + t.traits.agreeableness as f64);
        let good = rng.chance((0.45 + 0.4 * warmth + 0.1 * know.max(0.0)).clamp(0.2, 0.95));
        a.ok = true;
        a.minutes = 2 * travel + 90;
        if fare > 0 {
            a.effects.push((id, Delta::Cash { amount: -fare }));
        }
        let (rel, mood) = if good { (0.10, 3.5) } else { (0.01, -0.5) };
        a.effects.push((id, Delta::Relation { with: who, d: rel }));
        a.effects.push((who, Delta::Relation { with: id, d: rel }));
        a.effects.push((id, stat(Stat::Mood, mood)));
        a.effects.push((who, stat(Stat::Mood, mood)));
        a.effects.push((id, stat(Stat::Energy, -3.0)));
        a.effects.push((who, stat(Stat::Energy, -2.0)));
        a.effects.push((who, Delta::Remember { text: format!("{} came to see me at {place}; it was {}.", c.me.name, if good { "a good meeting" } else { "a stiff, awkward meeting" }) }));
        a.note = format!("met {} at {place}: {}", t.name, if good { "it went well" } else { "it was awkward" });
    }

    fn say(&self, c: &Ctx, rng: &mut Rng, to: ResidentId, text: &str, a: &mut ResolvedAction) -> Result<()> {
        let id = c.me.id;
        match c.world.residents.get(&to) {
            Some(t) if c.me.can_talk_here(t, c.at) => {
                let p = self.brain.social(self.store, &SocialRequest { view: c.view.get().clone(), to, text: text.to_string() })?;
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

    fn plan(&self, c: &Ctx, p: &Primitive, a: &mut ResolvedAction) {
        let empty = crate::agenda::Agenda::default();
        let agenda = c.world.agendas.get(&c.me.id).unwrap_or(&empty);
        if let Err(reason) = agenda.validate(p) {
            a.note = reason.into();
            return;
        }
        let (to, note) = match p {
            Primitive::Plan { goal, next, days, to } => {
                let date = c.at.plus_days(*days as i64).date_string();
                (
                    *to,
                    format!("{goal} · К {date} сообщу, как идёт дело. Следующий шаг — {next}"),
                )
            }
            Primitive::Review { id, update, next, days } => {
                let old = agenda.active.iter().find(|x| x.id == *id).unwrap();
                let status = next
                    .as_ref()
                    .map(|s| format!("Дальше — {s}. Сверимся {}", c.at.plus_days(*days as i64).date_string()))
                    .unwrap_or_else(|| "Закрываю план".into());
                let recipient = old.to.filter(|id| c.world.residents.get(id).is_some_and(|r| r.alive));
                (recipient, format!("{} · {update}. {status}", old.goal))
            }
            _ => return,
        };
        if let Some(to) = to {
            if note.chars().count() > 400 {
                a.note = "Сократите сообщение до 400 символов".into();
                return;
            }
            if !c.me.relations.contains_key(&to) && !c.me.threads.contains_key(&to) {
                a.note = "Сначала познакомьтесь".into();
                return;
            }
            self.message(c, to, &note, a);
            if !a.ok {
                return;
            }
            if let Primitive::Review { id, .. } = p {
                let plan = agenda.active.iter().find(|x| x.id == *id).unwrap();
                if c.at.date_string() > plan.date {
                    a.effects.push((
                        to,
                        Delta::Relation {
                            with: c.me.id,
                            d: -0.05,
                        },
                    ));
                }
            }
        }
        a.ok = true;
        a.minutes += 5;
        a.note = note;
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
                // A chat is not a loop: after a few lines in a day, and for a line that repeats the last one,
                // the person has nothing new to say and the conversation rests.
                let mut fresh_chat = true;
                if let Some(th) = c.me.threads.get(&to) {
                    let day = c.at.0.div_euclid(MIN_PER_DAY);
                    let today_out = th.iter().filter(|m| m.out && m.at.0.div_euclid(MIN_PER_DAY) == day).count();
                    if today_out >= 4 {
                        a.note = format!("has already written to {} several times today; waiting for a reply or a meeting", t.name);
                        return;
                    }
                    if th.iter().rev().find(|m| m.out).is_some_and(|m| similarity(&m.text, &text) > 0.7) {
                        a.note = format!("just said almost the same to {}: nothing new to add", t.name);
                        return;
                    }
                    fresh_chat = !th.iter().any(|m| m.out && m.at >= c.at.plus_minutes(-720));
                }
                a.ok = true;
                a.minutes = (3 + text.chars().count() as i64 / 30).min(25);
                let shown = clip(&text, 110);
                a.effects.push((id, Delta::Message { to, text }));
                // Only a fresh conversation brings people closer; ten more lines of the same chat do not.
                if fresh_chat {
                    a.effects.push((id, Delta::Relation { with: to, d: 0.02 }));
                    a.effects.push((to, Delta::Relation { with: id, d: 0.02 }));
                }
                a.note = format!("wrote to {}: \"{}\"", t.name, shown);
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
        let craft = 0.7 * crate::life::effective(c.world, c.me, "writing", c.at)
            + 0.3 * crate::life::effective(c.world, c.me, "marketing", c.at);
        let e = social::engagement_at(&self.pack.social, c.me, craft, c.world.seed, rng);
        a.ok = true;
        a.minutes = (15 + text.chars().count() as i64 / 12).min(90);
        let id = alloc.post;
        alloc.post += 1;
        a.effects.push((c.me.id, Delta::Post { id, text, topic: clip(topic, 40), likes: e.likes, comments: e.comments, new_followers: e.new_followers }));
        let mood = (e.likes as f32 / 10.0).min(6.0) - if e.likes == 0 { 1.0 } else { 0.0 };
        a.effects.push((c.me.id, stat(Stat::Mood, mood)));
        a.note = format!("posted: {} likes, {} comments, {} new followers", e.likes, e.comments, e.new_followers);
    }

    fn create_work(&self, c: &Ctx, work: &str, title: &str, a: &mut ResolvedAction) {
        let Some(k) = crate::works::kind(work) else {
            a.note = format!("'{work}' is not a kind of work this world knows (poem, song, painting, album, book, app, game, film)");
            return;
        };
        if c.view.get().age < 14 {
            a.note = "too young to take on a project like that".into();
            return;
        }
        if c.me.works.iter().any(|w| w.published.is_none()) {
            a.note = "is already busy with another work".into();
            return;
        }
        a.ok = true;
        a.minutes = 240;
        let id = c.me.works.iter().map(|w| w.id).max().unwrap_or(0) + 1;
        let title = clip(title, 60);
        let title = if title.trim().is_empty() { format!("Untitled {}", k.id) } else { title };
        a.effects.push((c.me.id, Delta::StartWork { work: Work { id, title: title.clone(), kind: k.id.to_string(), quality: 0.0, months_left: k.months, published: None, income_minor: 0 } }));
        a.effects.push((c.me.id, stat(Stat::Mood, 2.0)));
        a.note = format!("started a {}: \"{title}\" (about {} months)", k.ru, k.months);
    }

    fn gift(&self, c: &Ctx, rng: &mut Rng, to: ResidentId, category: &str, tier: Tier, a: &mut ResolvedAction) {
        let Some(t) = c.world.residents.get(&to).filter(|t| t.alive && t.id != c.me.id) else {
            a.note = "there is nobody to give it to".into();
            return;
        };
        let cat = if self.pack.item_or_standard(category, tier).is_some() { Some(category.to_string()) } else { self.pack.nearest_category(category) };
        let Some(item) = cat.as_deref().and_then(|k| self.pack.item_or_standard(k, tier)) else {
            a.note = format!("'{category}' is not sold in this world yet");
            return;
        };
        let q = self.pack.quote(item, &c.me.district, c.at, rng);
        a.minutes = 60;
        if c.cash < q.minor {
            a.note = format!("cannot afford a present for {} ({:.0} UAH)", t.name, q.minor as f64 / 100.0);
            return;
        }
        a.ok = true;
        let me = c.me.id;
        let warm = if c.me.partner == Some(to) { 0.05 } else { 0.0 };
        a.effects.push((me, Delta::Cash { amount: -q.minor }));
        a.effects.push((me, Delta::Relation { with: to, d: 0.04 }));
        a.effects.push((to, Delta::Relation { with: me, d: 0.1 + warm }));
        a.effects.push((to, stat(Stat::Mood, 3.0)));
        a.effects.push((me, stat(Stat::Mood, 1.0)));
        a.note = format!("gave {} a present ({}, {:.0} UAH)", t.name, item.category, q.minor as f64 / 100.0);
    }

    fn host_event(&self, c: &Ctx, rng: &mut Rng, kind: &str, guests: &[ResidentId], budget_uah: f64, a: &mut ResolvedAction) {
        let me = c.me;
        let mut invited: Vec<&Resident> = guests.iter().filter_map(|g| c.world.residents.get(g)).filter(|g| g.alive && g.id != me.id && g.city == me.city).collect();
        invited.sort_by_key(|g| g.id);
        invited.dedup_by_key(|g| g.id);
        invited.truncate(12);
        if invited.is_empty() {
            a.note = "nobody to invite".into();
            return;
        }
        let cost = ((budget_uah.max(0.0) * 100.0).round() as i64).clamp(0, 5_000_000);
        let cost = cost.max(30_000 * invited.len() as i64 / 3);
        a.minutes = 300;
        if cost > c.cash {
            a.note = format!("cannot afford to host: about {:.0} UAH needed", cost as f64 / 100.0);
            return;
        }
        let mut came: Vec<ResidentId> = vec![];
        for g in &invited {
            let close = (me.relations.get(&g.id).copied().unwrap_or(0.0) + g.relations.get(&me.id).copied().unwrap_or(0.0)) as f64 / 2.0;
            if rng.chance((0.45 + 0.45 * close + 0.15 * g.traits.extraversion as f64).clamp(0.1, 0.95)) {
                came.push(g.id);
            }
        }
        a.ok = true;
        a.effects.push((me.id, Delta::Cash { amount: -cost }));
        for (i, x) in came.iter().enumerate() {
            a.effects.push((*x, stat(Stat::Mood, 3.0)));
            a.effects.push((*x, Delta::Relation { with: me.id, d: 0.08 }));
            a.effects.push((me.id, Delta::Relation { with: *x, d: 0.08 }));
            for y in &came[i + 1..] {
                a.effects.push((*x, Delta::Relation { with: *y, d: 0.04 }));
                a.effects.push((*y, Delta::Relation { with: *x, d: 0.04 }));
            }
        }
        a.effects.push((me.id, stat(Stat::Mood, if came.is_empty() { -4.0 } else { 3.0 + came.len() as f32 })));
        a.effects.push((me.id, stat(Stat::Energy, -8.0)));
        a.note = format!("hosted a {} for {:.0} UAH: {} of {} invited came", clip(kind, 30), cost as f64 / 100.0, came.len(), invited.len());
    }

    /// Buying from the public float at the market price plus a 1% spread.
    fn buy_shares(&self, c: &Ctx, business: BusinessId, amount_uah: f64, a: &mut ResolvedAction) {
        let Some(b) = c.world.businesses.get(&business).filter(|b| b.open) else {
            a.note = "that company is not listed".into();
            return;
        };
        let price = crate::exchange::price_minor(b) as f64;
        let ask = price * 1.01;
        let budget = ((amount_uah.max(0.0) * 100.0).round() as i64).min(c.cash.max(0));
        let want = (budget as f64 / ask).floor() as u32;
        let available = (b.float_pct as f64 * crate::exchange::SHARES).floor() as u32;
        a.minutes = 20;
        if want == 0 {
            a.note = format!("one share of {} costs {:.2} UAH: not enough money", b.name, ask / 100.0);
            return;
        }
        if available == 0 {
            a.note = format!("no shares of {} are for sale: the owner has not listed any", b.name);
            return;
        }
        let n = want.min(available);
        let cost = (ask * n as f64).round() as i64;
        let pct = n as f32 / crate::exchange::SHARES as f32;
        a.ok = true;
        a.effects.push((c.me.id, Delta::Cash { amount: -cost }));
        a.effects.push((c.me.id, Delta::Stake { business, pct }));
        a.effects.push((c.me.id, Delta::Float { business, d_pct: -pct }));
        a.note = format!("bought {n} shares of {} at {:.2} UAH ({:.0} UAH, {:.2}% of the company)", b.name, ask / 100.0, cost as f64 / 100.0, pct * 100.0);
    }

    fn sell_shares(&self, c: &Ctx, business: BusinessId, shares: u32, a: &mut ResolvedAction) {
        let Some(b) = c.world.businesses.get(&business) else {
            a.note = "no such company".into();
            return;
        };
        let held = (b.stakes.get(&c.me.id).copied().unwrap_or(0.0) as f64 * crate::exchange::SHARES + 1e-6).floor() as u32;
        a.minutes = 20;
        if !b.open {
            a.note = format!("{} has closed: its shares are worthless", b.name);
            return;
        }
        if held == 0 {
            a.note = format!("holds no shares of {}", b.name);
            return;
        }
        let n = shares.min(held).max(1);
        let bid = crate::exchange::price_minor(b) as f64 * 0.99;
        let pct = n as f32 / crate::exchange::SHARES as f32;
        let proceeds = (bid * n as f64).round() as i64;
        a.ok = true;
        a.effects.push((c.me.id, Delta::Cash { amount: proceeds }));
        a.effects.push((c.me.id, Delta::Stake { business, pct: -pct }));
        a.effects.push((c.me.id, Delta::Float { business, d_pct: pct }));
        a.note = format!("sold {n} shares of {} at {:.2} UAH ({:.0} UAH)", b.name, bid / 100.0, proceeds as f64 / 100.0);
    }

    /// An offering: the owner sells part of the company to the public. Needs a track record and the
    /// owner keeps the majority; the money goes to the company, less a 5% underwriting fee.
    fn list_company(&self, c: &Ctx, business: BusinessId, pct: f64, a: &mut ResolvedAction) {
        let Some(b) = self.owned_business(c, business) else {
            a.note = "that is not your open business".into();
            return;
        };
        a.minutes = 240;
        if b.months_open(c.at) < 6.0 || b.profit_last <= 0 {
            a.note = format!("{} is too young or not profitable enough for an offering", b.name);
            return;
        }
        let share = (pct / 100.0).clamp(0.02, 0.4) as f32;
        if b.owner_share() - share < 0.51 {
            a.note = "the owner must keep more than half of the company".into();
            return;
        }
        let proceeds = (crate::exchange::price_minor(b) as f64 * crate::exchange::SHARES * share as f64 * 0.95).round() as i64;
        a.ok = true;
        a.effects.push((c.me.id, Delta::Float { business, d_pct: share }));
        a.effects.push((c.me.id, Delta::BusinessCash { id: business, amount: proceeds }));
        a.effects.push((c.me.id, stat(Stat::Mood, 4.0)));
        a.note = format!("offered {:.1}% of {} to the public and raised {:.0} UAH", share * 100.0, b.name, proceeds as f64 / 100.0);
    }

    /// A crime: the dice are rolled here (success, being caught, the sentence). Failing means arrest;
    /// succeeding may still come to light later, through the monthly step.
    fn commit_crime(&self, c: &Ctx, rng: &mut Rng, crime: &str, victim: Option<ResidentId>, a: &mut ResolvedAction) {
        if c.me.real || victim.and_then(|v| c.world.residents.get(&v)).is_some_and(|v| v.real) {
            a.note = "this storyline is closed: a real person is involved".into();
            return;
        }
        let Some(k) = crate::law::crime(crime) else {
            a.note = format!("'{crime}' is not something this world has a name for (theft, fraud, drugs, violence)");
            return;
        };
        let me = c.me;
        let vic = victim.and_then(|v| c.world.residents.get(&v)).filter(|v| v.alive && v.id != me.id);
        if k.needs_victim && vic.is_none() {
            a.note = format!("{} needs someone to do it to", k.ru);
            return;
        }
        a.minutes = 240;
        a.ok = true;
        let infl = self.pack.inflation_at(c.at);
        let succeed = (k.success + 0.2 * (me.skill as f64 / 100.0 - 0.5) - 0.1 * me.traits.agreeableness as f64 + 0.05 * me.traits.conscientiousness as f64).clamp(0.15, 0.85);
        let mut caught = !rng.chance(succeed);
        let mut take = 0i64;
        if !caught {
            if k.take_uah > 0.0 {
                let mut t = (rng.lognormal(k.take_uah, k.take_sigma) * 100.0 * infl).round() as i64;
                if let Some(v) = vic {
                    t = t.min((v.cash_minor.max(0) as f64 * 0.3) as i64);
                    a.effects.push((v.id, Delta::Cash { amount: -t }));
                }
                take = t;
                a.effects.push((me.id, Delta::Cash { amount: t }));
            }
            if let Some(v) = vic {
                a.effects.push((v.id, Delta::Relation { with: me.id, d: -0.7 }));
                a.effects.push((v.id, stat(Stat::Mood, -8.0)));
                if k.id == "violence" {
                    a.effects.push((v.id, stat(Stat::Health, -(8.0 + 17.0 * rng.f64() as f32))));
                }
            }
            // A victim who knows the culprit often goes to the police.
            caught = rng.chance(0.04 + if vic.is_some() { 0.25 } else { 0.0 });
        }
        if caught {
            let (fine, months) = crate::law::sentence(k.id, me.record.len() as u32, rng);
            let fine_minor = (fine * 100.0 * infl).round() as i64;
            a.effects.push((me.id, Delta::Convict { kind: k.id.to_string(), fine_minor, prison_months: months, from_unsolved: false }));
            a.note = format!("{}: caught and convicted ({})", k.ru, if months > 0 { format!("{months} months in prison") } else { format!("fine {:.0} UAH", fine_minor as f64 / 100.0) });
        } else {
            a.effects.push((me.id, Delta::Unsolved { kind: k.id.to_string() }));
            a.effects.push((me.id, stat(Stat::Mood, -2.0 + 4.0 * (1.0 - me.traits.agreeableness))));
            a.note = format!("{}: got away with it{}", k.ru, if take > 0 { format!(" ({:.0} UAH)", take as f64 / 100.0) } else { String::new() });
        }
    }

    /// A doctor's visit: conditions are treated for the next five weeks, most severe first, as
    /// far as the money goes. Prices are estimates in base-year money.
    fn see_doctor(&self, c: &Ctx, a: &mut ResolvedAction) {
        let mut todo: Vec<&Condition> = c.me.conditions.iter().filter(|x| !crate::health::treated(x, c.at)).collect();
        a.minutes = 180;
        if c.me.conditions.is_empty() {
            a.note = "the doctor found nothing wrong".into();
            a.ok = true;
            a.effects.push((c.me.id, stat(Stat::Mood, 1.0)));
            return;
        }
        if todo.is_empty() {
            a.note = "already under treatment".into();
            return;
        }
        todo.sort_by_key(|x| std::cmp::Reverse(x.severity));
        let infl = self.pack.inflation_at(c.at);
        let (mut left, mut spent, mut kinds) = (c.cash.max(0), 0i64, vec![]);
        let mut public = vec![];
        for x in todo {
            let cost = (crate::health::treatment_minor(x) as f64 * infl).round() as i64;
            if cost <= left {
                left -= cost;
                spent += cost;
                kinds.push(x.kind.clone());
            } else if crate::health::kind(&x.kind).is_some_and(|k| k.treatment_uah <= 3000.0) {
                // The public clinic treats common illnesses for free (slowly, with queues).
                public.push(x.kind.clone());
            }
        }
        if kinds.is_empty() && public.is_empty() {
            a.note = "could not pay for treatment (the public clinic does not treat this)".into();
            return;
        }
        kinds.extend(public.clone());
        a.ok = true;
        a.effects.push((c.me.id, Delta::Cash { amount: -spent }));
        a.effects.push((c.me.id, Delta::Treated { kinds: kinds.clone(), until: c.at.plus_days(35) }));
        a.effects.push((c.me.id, stat(Stat::Mood, 2.0)));
        a.note = format!("saw a doctor: treating {} for {:.0} UAH{}", kinds.join(", "), spent as f64 / 100.0, if public.is_empty() { String::new() } else { format!(" ({} at the public clinic)", public.join(", ")) });
    }

    fn quit(&self, c: &Ctx, a: &mut ResolvedAction) {
        if c.me.profession.is_none() || (c.me.occupation.is_none() && c.me.wage_minor <= 0) {
            a.note = "has no job to quit".into();
            return;
        }
        a.ok = true;
        a.minutes = 60;
        a.effects.push((c.me.id, Delta::Quit));
        a.note = format!("quit the job ({})", c.me.profession.clone().unwrap_or_default());
    }

    /// Asking for a raise: needs half a year in the job and nine months since the last raise;
    /// the chance rises with skill and diligence. Business employees are paid by their employer.
    fn ask_raise(&self, c: &Ctx, rng: &mut Rng, a: &mut ResolvedAction) {
        let me = c.me;
        if let Some(reason) = raise_block(me, c.at) {
            a.note = reason.into();
            return;
        }
        a.minutes = 60;
        let p = (0.2 + 0.35 * crate::life::effective(c.world,me,"negotiation",c.at) as f64 / 100.0 + 0.15 * me.traits.conscientiousness as f64 + 0.05 * me.degree_level as f64 - if me.body.mood < 35.0 { 0.08 } else { 0.0 }).clamp(0.08, 0.75);
        if rng.chance(p) {
            let pct = 0.06 + 0.1 * rng.f64();
            let cap = wage_cap(self.pack, me);
            let new = ((me.wage_minor as f64 * (1.0 + pct)).round() as i64).min(cap.max(me.wage_minor));
            if new > me.wage_minor {
                a.ok = true;
                a.effects.push((me.id, Delta::Raise { wage_minor: new }));
                a.note = format!("got a raise: {:.0} -> {:.0} UAH a month (2019 money)", me.wage_minor as f64 / 100.0, new as f64 / 100.0);
                return;
            }
            a.note = "already paid at the top of the scale for this work".into();
            return;
        }
        a.effects.push((me.id, stat(Stat::Mood, -3.0)));
        a.note = "the boss said no".into();
    }

    fn change_profession(&self, c: &Ctx, rng: &mut Rng, profession: &str, a: &mut ResolvedAction) {
        let q = profession.trim().to_lowercase().replace(' ', "_");
        let Some(p) = self.pack.profession(&q).or_else(|| self.pack.professions.iter().find(|p| p.title.to_lowercase().contains(&profession.trim().to_lowercase()) || q.contains(&p.id))) else {
            a.note = format!("no such profession as '{profession}'");
            return;
        };
        let age = c.view.get().age;
        if !p.hireable || p.min_age > age || age > p.max_age {
            a.note = format!("cannot work as {} at this age", p.title);
            return;
        }
        let need = crate::education::required_level(&p.id);
        a.minutes = 240;
        if need > c.me.degree_level {
            a.note = format!("work as {} asks for education ({}), this person has {}", p.title, crate::education::level_ru(need), crate::education::level_ru(c.me.degree_level));
            return;
        }
        // Starting afresh in another trade: a lower start, and a real chance of not being hired.
        if !rng.chance((0.35 + 0.4 * crate::life::effective(c.world,c.me,crate::life::profession_field(&p.id),c.at) as f64 / 100.0).clamp(0.1, 0.8)) {
            a.note = format!("looked for work as {} but nobody hired them yet", p.title);
            return;
        }
        let wage = uah_to_minor(rng.lognormal(self.pack.local_wage(&c.me.city, p), p.wage_sigma) * 0.85 * (1.0 + 0.05 * c.me.degree_level as f64));
        a.ok = true;
        a.effects.push((c.me.id, Delta::SetJob { profession: Some(p.id.clone()), wage_minor: wage }));
        a.effects.push((c.me.id, stat(Stat::Mood, 4.0)));
        a.note = format!("changed trade: now works as {} at {:.0} UAH a month", p.title, wage as f64 / 100.0);
    }

    fn enroll(&self, c: &Ctx, program: &str, a: &mut ResolvedAction) {
        let me = c.me;
        let Some(p) = crate::education::program(program) else {
            a.note = format!("no such programme as '{program}' (course, vocational, bachelor, master, phd)");
            return;
        };
        if me.studying.is_some() {
            a.note = "already studying".into();
            return;
        }
        if c.view.get().age < p.min_age {
            a.note = format!("too young for {}", p.title_ru);
            return;
        }
        if p.level >= 3 && me.degree_level < 2 {
            a.note = format!("{} needs a bachelor's degree first", p.title_ru);
            return;
        }
        if p.level > 0 && p.level <= me.degree_level {
            a.note = "already has this level of education or higher".into();
            return;
        }
        let tuition = (p.tuition_year_uah * 100.0 / 12.0).round() as i64;
        let first = (tuition as f64 * self.pack.inflation_at(c.at)).round() as i64;
        a.minutes = 180;
        if first * 2 > c.cash {
            a.note = format!("cannot afford {} (about {:.0} UAH a month)", p.title_ru, first as f64 / 100.0);
            return;
        }
        a.ok = true;
        a.effects.push((me.id, Delta::Enroll { study: Study { program: p.id.to_string(), level: p.level, months_left: p.months, tuition_month_minor: tuition, skill_bonus: p.skill_bonus } }));
        a.effects.push((me.id, stat(Stat::Mood, 3.0)));
        a.note = format!("enrolled: {} ({} months, {:.0} UAH a month)", p.title_ru, p.months, first as f64 / 100.0);
    }

    fn drop_out(&self, c: &Ctx, a: &mut ResolvedAction) {
        if c.me.studying.is_none() {
            a.note = "is not studying".into();
            return;
        }
        a.ok = true;
        a.minutes = 30;
        a.effects.push((c.me.id, Delta::DropOut));
        a.note = "left the programme without a diploma".into();
    }

    fn income(&self, c: &Ctx) -> i64 {
        crate::bank::net_income(c.me, self.pack.world.demographics.net_wage_ratio, self.pack.inflation_at(c.at))
    }

    fn borrow(&self, c: &Ctx, amount_uah: f64, months: u32, purpose: &str, a: &mut ResolvedAction) {
        let amount = (amount_uah.clamp(0.0, 1_000_000.0) * 100.0).round() as i64;
        if amount < 100_000 {
            a.note = "the bank does not lend less than 1000 UAH".into();
            return;
        }
        let months = months.clamp(3, 60);
        let apr = crate::bank::CONSUMER_APR;
        let payment = crate::bank::annuity(amount, apr, months);
        a.minutes = 90;
        if let Some(why) = crate::bank::refusal(c.me, c.at, self.income(c), payment, 0.4) {
            a.note = format!("the bank refused a loan of {:.0} UAH: {why}", amount as f64 / 100.0);
            return;
        }
        a.ok = true;
        let id = crate::bank::new_loan_id(c.me);
        a.effects.push((c.me.id, Delta::Cash { amount }));
        a.effects.push((c.me.id, Delta::TakeLoan { loan: Loan { id, kind: "consumer".into(), principal_minor: amount, apr, payment_minor: payment, months_left: months, missed: 0 } }));
        a.note = format!("borrowed {:.0} UAH for {months} months at {:.0}% ({}): {:.0} UAH a month", amount as f64 / 100.0, apr * 100.0, clip(purpose, 40), payment as f64 / 100.0);
    }

    fn repay(&self, c: &Ctx, amount_uah: f64, a: &mut ResolvedAction) {
        if c.me.loans.is_empty() {
            a.note = "there are no loans to repay".into();
            return;
        }
        let mut left = ((amount_uah.max(0.0) * 100.0).round() as i64).min(c.cash.max(0));
        if left <= 0 {
            a.note = "no money to repay with".into();
            return;
        }
        let mut paid = 0;
        for l in &c.me.loans {
            if left <= 0 {
                break;
            }
            let p = left.min(l.principal_minor);
            a.effects.push((c.me.id, Delta::RepayLoan { id: l.id, amount_minor: p }));
            left -= p;
            paid += p;
        }
        a.ok = true;
        a.minutes = 20;
        a.effects.push((c.me.id, Delta::Cash { amount: -paid }));
        a.note = format!("repaid {:.0} UAH of loans", paid as f64 / 100.0);
    }

    fn deposit(&self, c: &Ctx, amount_uah: f64, a: &mut ResolvedAction) {
        let amount = (amount_uah.max(0.0) * 100.0).round() as i64;
        if amount < 10_000 || amount > c.cash {
            a.note = if amount > c.cash { "not enough cash for that deposit".into() } else { "the minimum deposit is 100 UAH".into() };
            return;
        }
        a.ok = true;
        a.minutes = 20;
        a.effects.push((c.me.id, Delta::DepositMove { amount_minor: amount }));
        a.note = format!("put {:.0} UAH on a deposit at {:.0}% a year", amount as f64 / 100.0, crate::bank::DEPOSIT_APR * 100.0);
    }

    fn withdraw(&self, c: &Ctx, amount_uah: f64, a: &mut ResolvedAction) {
        let amount = ((amount_uah.max(0.0) * 100.0).round() as i64).min(c.me.deposit_minor);
        if amount <= 0 {
            a.note = "there is nothing on the deposit".into();
            return;
        }
        a.ok = true;
        a.minutes = 20;
        a.effects.push((c.me.id, Delta::DepositMove { amount_minor: -amount }));
        a.note = format!("took {:.0} UAH from the deposit", amount as f64 / 100.0);
    }

    fn home_price(&self, district: &str, at: SimTime) -> Option<i64> {
        let item = self.pack.item_or_standard("apartment_buy_1br", Tier::Standard)?;
        Some(self.pack.expected_minor(item, district, at).round() as i64)
    }

    fn buy_home(&self, c: &Ctx, district: &str, a: &mut ResolvedAction) {
        if c.me.owns_home {
            a.note = "already owns a home".into();
            return;
        }
        let Some(d) = self.pack.district(district).filter(|_| c.me.city == self.pack.world.home_city) else {
            a.note = "no such district to buy in".into();
            return;
        };
        let Some(price) = self.home_price(&d.id, c.at) else {
            a.note = "no flats on the market".into();
            return;
        };
        let fees = (price as f64 * 0.025).round() as i64;
        let down = ((price as f64 * crate::bank::MIN_DOWN_PAYMENT).round() as i64).max((c.cash * 7 / 10).min(price));
        a.minutes = 480;
        if down + fees > c.cash {
            a.note = format!("a flat in {} costs {:.0} UAH; a 20% down payment plus fees ({:.0} UAH) is more than the cash at hand", d.name, price as f64 / 100.0, (down + fees) as f64 / 100.0);
            return;
        }
        let id = c.me.id;
        let mortgage = price - down;
        if mortgage > 0 {
            let months = 240;
            let payment = crate::bank::annuity(mortgage, crate::bank::MORTGAGE_APR, months);
            if let Some(why) = crate::bank::refusal(c.me, c.at, self.income(c), payment, 0.5) {
                a.note = format!("the bank refused a mortgage of {:.0} UAH: {why}", mortgage as f64 / 100.0);
                return;
            }
            let lid = crate::bank::new_loan_id(c.me);
            a.effects.push((id, Delta::TakeLoan { loan: Loan { id: lid, kind: "mortgage".into(), principal_minor: mortgage, apr: crate::bank::MORTGAGE_APR, payment_minor: payment, months_left: months, missed: 0 } }));
        }
        a.ok = true;
        a.effects.push((id, Delta::Cash { amount: -(down + fees) }));
        a.effects.push((id, Delta::Home { owns: true, value_minor: price, district: d.id.clone() }));
        a.effects.push((id, stat(Stat::Mood, 6.0)));
        a.note = format!("bought a flat in {} for {:.0} UAH ({:.0} down{})", d.name, price as f64 / 100.0, down as f64 / 100.0, if mortgage > 0 { format!(", mortgage {:.0}", mortgage as f64 / 100.0) } else { String::new() });
    }

    fn sell_home(&self, c: &Ctx, a: &mut ResolvedAction) {
        if !c.me.owns_home {
            a.note = "owns no home to sell".into();
            return;
        }
        let Some(price) = self.home_price(&c.me.district, c.at) else {
            a.note = "no market for flats".into();
            return;
        };
        let debt: i64 = c.me.loans.iter().filter(|l| l.kind == "mortgage").map(|l| l.principal_minor).sum();
        let fee = (price as f64 * 0.02).round() as i64;
        a.minutes = 480;
        if price - fee < debt {
            a.note = format!("selling would not cover the mortgage ({:.0} owed)", debt as f64 / 100.0);
            return;
        }
        let id = c.me.id;
        for l in c.me.loans.iter().filter(|l| l.kind == "mortgage") {
            a.effects.push((id, Delta::RepayLoan { id: l.id, amount_minor: l.principal_minor }));
        }
        a.ok = true;
        a.effects.push((id, Delta::Cash { amount: price - fee - debt }));
        a.effects.push((id, Delta::Home { owns: false, value_minor: 0, district: c.me.district.clone() }));
        a.note = format!("sold the flat for {:.0} UAH ({:.0} after the mortgage and fees); now rents", price as f64 / 100.0, (price - fee - debt) as f64 / 100.0);
    }

    // ---- real estate beyond the home, and vehicles ----

    /// (district id, display name, price index) of a district of the city where the person lives.
    fn local_district(&self, c: &Ctx, wanted: &str) -> Option<(String, String, f64)> {
        if c.me.city == self.pack.world.home_city {
            let d = self.pack.district(wanted).or_else(|| self.pack.district(&c.me.district))?;
            return Some((d.id.clone(), d.name.clone(), self.pack.district_index(&d.id)));
        }
        let city = self.pack.city(&c.me.city)?;
        let q = wanted.trim().to_lowercase();
        let name = city.districts.iter().find(|d| d.to_lowercase() == q).or_else(|| city.districts.iter().find(|d| d.to_lowercase() == c.me.district.to_lowercase())).or_else(|| city.districts.first()).cloned().unwrap_or_else(|| city.name.clone());
        Some((name.clone(), name, 1.0))
    }

    /// Market price of a kind of property in a district of `city`, in kopiykas of the day.
    fn property_price(&self, city: &str, kind: &crate::assets::PropertyKind, district: &str, idx: f64, at: SimTime) -> i64 {
        let base = if kind.price_item.is_empty() { kind.price * 100.0 } else { self.pack.item_or_standard(&kind.price_item, Tier::Standard).map(|i| i.median * 100.0).unwrap_or(kind.price * 100.0) };
        let _ = district;
        let spread = if kind.price_item.is_empty() { 0.6 + 0.4 * idx } else { idx };
        (base * spread * self.pack.inflation_at(at) * crate::assets::home_price_level(self.pack, city)).round() as i64
    }

    fn buy_property(&self, c: &Ctx, alloc: &mut Alloc, what: &str, district: &str, a: &mut ResolvedAction) {
        let cfg = &self.pack.assets;
        let Some(kind) = cfg.property(what) else {
            a.note = format!("'{what}' is not a kind of property that can be bought (flat, flat2, house, dacha, land)");
            return;
        };
        let Some((did, dname, idx)) = self.local_district(c, district) else {
            a.note = "no such district to buy in".into();
            return;
        };
        let price = self.property_price(&c.me.city, kind, &did, idx, c.at);
        let fees = (price as f64 * cfg.buy_fee).round() as i64;
        a.minutes = 480;
        let id = c.me.id;
        let mut loan = None;
        let mut down = price;
        if price + fees > c.cash {
            // Land and cottages are bought with savings; flats and houses can be mortgaged.
            if !matches!(kind.id.as_str(), "flat" | "flat2" | "house") {
                a.note = format!("a {} in {} costs {:.0} UAH plus fees; the cash at hand is {:.0}", kind.name, dname, price as f64 / 100.0, c.cash as f64 / 100.0);
                return;
            }
            down = ((price as f64 * (1.0 - cfg.investor_max_ltv)).round() as i64).max((c.cash * 7 / 10).min(price));
            if down + fees > c.cash {
                a.note = format!("a {} in {} costs {:.0} UAH; the down payment ({:.0}) plus fees is more than the cash at hand", kind.name, dname, price as f64 / 100.0, down as f64 / 100.0);
                return;
            }
            let mortgage = price - down;
            let months = 240u32;
            let payment = crate::bank::annuity(mortgage, crate::bank::MORTGAGE_APR, months);
            if let Some(why) = crate::bank::refusal(c.me, c.at, self.income(c), payment, 0.5) {
                a.note = format!("the bank refused a mortgage of {:.0} UAH: {why}", mortgage as f64 / 100.0);
                return;
            }
            let lid = crate::bank::new_loan_id(c.me) + alloc.loans;
            alloc.loans += 1;
            a.effects.push((id, Delta::TakeLoan { loan: Loan { id: lid, kind: "mortgage_inv".into(), principal_minor: mortgage, apr: crate::bank::MORTGAGE_APR, payment_minor: payment, months_left: months, missed: 0 } }));
            loan = Some(lid);
        }
        let pid = c.me.next_asset_id() + alloc.assets;
        alloc.assets += 1;
        a.ok = true;
        a.effects.push((id, Delta::Cash { amount: -(down + fees) }));
        let prop = crate::assets::Property { id: pid, kind: kind.id.clone(), city: c.me.city.clone(), district: did, area_m2: kind.area_m2 as f32, bought_at: c.at, paid_minor: price + fees, value_minor: price, loan, rent_minor: 0, vacant_months: 0 };
        a.effects.push((id, Delta::PropertyAdd { prop }));
        a.effects.push((id, stat(Stat::Mood, 4.0)));
        a.note = format!("bought a {} in {} for {:.0} UAH (property #{pid}; {:.0} paid now{})", kind.name, dname, price as f64 / 100.0, (down + fees) as f64 / 100.0, if loan.is_some() { format!(", mortgage {:.0}", (price - down) as f64 / 100.0) } else { String::new() });
    }

    fn sell_property(&self, c: &Ctx, pid: u32, a: &mut ResolvedAction) {
        let cfg = &self.pack.assets;
        let Some(p) = c.me.properties.iter().find(|p| p.id == pid) else {
            a.note = format!("owns no property #{pid} (see the list of what you own)");
            return;
        };
        let price = p.value_minor;
        let fee = (price as f64 * cfg.sell_fee).round() as i64;
        let held_years = c.at.years_since(p.bought_at);
        // Ukrainian rule: a flat sold within three years is taxed on the contract price, with no deduction of what was paid.
        let tax = if held_years < cfg.gains_tax_years { (price as f64 * cfg.gains_tax).round() as i64 } else { 0 };
        let debt: i64 = p.loan.and_then(|l| c.me.loans.iter().find(|x| x.id == l)).map(|l| l.principal_minor).unwrap_or(0);
        a.minutes = 480;
        if price - fee - tax < debt {
            a.note = format!("selling would not cover the mortgage ({:.0} owed)", debt as f64 / 100.0);
            return;
        }
        let id = c.me.id;
        if let Some(l) = p.loan.and_then(|l| c.me.loans.iter().find(|x| x.id == l)) {
            a.effects.push((id, Delta::RepayLoan { id: l.id, amount_minor: l.principal_minor }));
        }
        a.ok = true;
        a.effects.push((id, Delta::Cash { amount: price - fee - tax - debt }));
        a.effects.push((id, Delta::PropertyDrop { id: pid }));
        a.note = format!("sold property #{pid} for {:.0} UAH ({:.0} after fees{}{})", price as f64 / 100.0, (price - fee - tax - debt) as f64 / 100.0, if tax > 0 { format!(", gains tax {:.0}", tax as f64 / 100.0) } else { String::new() }, if debt > 0 { format!(", mortgage {:.0} repaid", debt as f64 / 100.0) } else { String::new() });
    }

    fn rent_out(&self, c: &Ctx, rng: &mut Rng, pid: u32, a: &mut ResolvedAction) {
        let cfg = &self.pack.assets;
        let Some(p) = c.me.properties.iter().find(|p| p.id == pid) else {
            a.note = format!("owns no property #{pid}");
            return;
        };
        let kind = cfg.property(&p.kind);
        if kind.map(|k| k.rent_yield).unwrap_or(0.0) <= 0.0 {
            a.note = "that cannot be let to tenants".into();
            return;
        }
        if p.rent_minor > 0 {
            a.note = "already let".into();
            return;
        }
        let y = kind.map(|k| k.rent_yield).unwrap_or(0.06);
        let rent = (p.value_minor as f64 * y / 12.0 * rng.lognormal(1.0, 0.08)).round() as i64;
        a.minutes = 180;
        a.ok = true;
        a.effects.push((c.me.id, Delta::PropertyRent { id: pid, rent_minor: rent, vacant_months: 1 + rng.range(0, 2) as u32 }));
        a.note = format!("put property #{pid} up for rent at {rent_uah:.0} UAH a month; a tenant is usually found within a couple of months", rent_uah = rent as f64 / 100.0);
    }

    fn end_rent(&self, c: &Ctx, pid: u32, a: &mut ResolvedAction) {
        let Some(p) = c.me.properties.iter().find(|p| p.id == pid) else {
            a.note = format!("owns no property #{pid}");
            return;
        };
        if p.rent_minor == 0 {
            a.note = "it is not let".into();
            return;
        }
        a.ok = true;
        a.minutes = 60;
        a.effects.push((c.me.id, Delta::PropertyRent { id: pid, rent_minor: 0, vacant_months: 0 }));
        a.note = format!("stopped letting property #{pid}");
    }

    fn move_into(&self, c: &Ctx, pid: u32, a: &mut ResolvedAction) {
        let Some(p) = c.me.properties.iter().find(|p| p.id == pid) else {
            a.note = format!("owns no property #{pid}");
            return;
        };
        if !matches!(p.kind.as_str(), "flat" | "flat2" | "house") {
            a.note = "one cannot live there".into();
            return;
        }
        if p.city != c.me.city {
            a.note = "it is in another city; move there first".into();
            return;
        }
        a.ok = true;
        a.minutes = 480;
        a.effects.push((c.me.id, Delta::MoveIntoProperty { id: pid }));
        a.note = format!("moved into own property #{pid}; no rent to pay now");
    }

    fn buy_car(&self, c: &Ctx, rng: &mut Rng, alloc: &mut Alloc, class: &str, used: bool, a: &mut ResolvedAction) {
        let cfg = &self.pack.assets;
        let Some(vc) = cfg.vehicle(class) else {
            a.note = format!("'{class}' is not a kind of car on sale (mini, compact, family, premium, van)");
            return;
        };
        if c.me.age(c.at) < 18 {
            a.note = "too young to drive".into();
            return;
        }
        let infl = self.pack.inflation_at(c.at);
        let new_price = vc.new_price * 100.0 * infl * crate::assets::car_price_level(self.pack, &c.me.city);
        let (km, cond, age) = if used {
            let age = rng.range(2, 11) as f64;
            let (km, cond) = crate::assets::used_profile(cfg, vc, age, rng);
            (km, cond, age)
        } else {
            (0, 1.0, 0.0)
        };
        let factor = crate::assets::value_factor(cfg, age, km as f64, vc.km_per_year, cond as f64);
        let price = (new_price * factor * rng.lognormal(1.0, if used { 0.08 } else { 0.02 })).round() as i64;
        let fees = (price as f64 * 0.02).round() as i64;
        a.minutes = 240;
        let id = c.me.id;
        let mut loan = None;
        let mut down = price;
        if price + fees > c.cash {
            down = ((price as f64 * 0.2).round() as i64).max((c.cash * 7 / 10).min(price));
            if down + fees > c.cash {
                a.note = format!("a {}{} costs {:.0} UAH; the cash at hand ({:.0}) does not even cover the down payment", if used { "used " } else { "new " }, vc.name, price as f64 / 100.0, c.cash as f64 / 100.0);
                return;
            }
            let credit = price - down;
            let apr = cfg.car_loan_apr as f32;
            let payment = crate::bank::annuity(credit, apr, cfg.car_loan_months);
            if let Some(why) = crate::bank::refusal(c.me, c.at, self.income(c), payment, cfg.car_loan_max_share) {
                a.note = format!("the bank refused a car loan of {:.0} UAH: {why}", credit as f64 / 100.0);
                return;
            }
            let lid = crate::bank::new_loan_id(c.me) + alloc.loans;
            alloc.loans += 1;
            a.effects.push((id, Delta::TakeLoan { loan: Loan { id: lid, kind: "car".into(), principal_minor: credit, apr, payment_minor: payment, months_left: cfg.car_loan_months, missed: 0 } }));
            loan = Some(lid);
        }
        let vid = c.me.next_asset_id() + alloc.assets;
        alloc.assets += 1;
        let year = c.at.ymd().0 - age as i32;
        let v = crate::assets::Vehicle { id: vid, class: vc.id.clone(), name: vc.name.clone(), model_year: year, age_bought: age as f32, new_price_minor: new_price.round() as i64, bought_at: c.at, bought_new: !used, paid_minor: price + fees, value_minor: price, km, condition: cond, insured: true, loan };
        a.ok = true;
        a.effects.push((id, Delta::Cash { amount: -(down + fees) }));
        a.effects.push((id, Delta::VehicleAdd { v }));
        a.effects.push((id, stat(Stat::Mood, if used { 3.0 } else { 5.0 })));
        a.note = format!("bought a {}{} (car #{vid}, {year}) for {:.0} UAH{}", if used { format!("used {}-year-old ", age as i32) } else { "new ".into() }, vc.name, price as f64 / 100.0, if loan.is_some() { format!(", on credit ({:.0} down)", down as f64 / 100.0) } else { String::new() });
    }

    fn sell_car(&self, c: &Ctx, vid: u32, a: &mut ResolvedAction) {
        let Some(v) = c.me.vehicles.iter().find(|v| v.id == vid) else {
            a.note = format!("owns no car #{vid}");
            return;
        };
        // A quick sale to a dealer or a buyer from the ads: a few percent under the fair value.
        let price = (v.value_minor as f64 * 0.94).round() as i64;
        let debt: i64 = v.loan.and_then(|l| c.me.loans.iter().find(|x| x.id == l)).map(|l| l.principal_minor).unwrap_or(0);
        a.minutes = 240;
        if price < debt {
            a.note = format!("the car is worth less than the loan on it ({:.0} owed)", debt as f64 / 100.0);
            return;
        }
        let id = c.me.id;
        if let Some(l) = v.loan.and_then(|l| c.me.loans.iter().find(|x| x.id == l)) {
            a.effects.push((id, Delta::RepayLoan { id: l.id, amount_minor: l.principal_minor }));
        }
        a.ok = true;
        a.effects.push((id, Delta::Cash { amount: price - debt }));
        a.effects.push((id, Delta::VehicleDrop { id: vid }));
        a.note = format!("sold car #{vid} for {:.0} UAH{}", price as f64 / 100.0, if debt > 0 { format!(" ({:.0} to the bank)", debt as f64 / 100.0) } else { String::new() });
    }

    fn improvise(&self, c: &Ctx, wish: &str, a: &mut ResolvedAction) -> Result<()> {
        let imp = self.brain.improvise(self.store, &ImproviseRequest { view: c.view.get().clone(), wish: clip(wish, 240) })?;
        let me = c.me.id;
        a.minutes = ((imp.hours.clamp(0.0, 24.0)) * 60.0).round() as i64;
        let outcome = clip(&imp.outcome, 200);
        if !imp.possible {
            a.note = format!("could not do it: {outcome}");
            return Ok(());
        }
        if claims_deposit(&imp.outcome) {
            a.note = "Деньги остались на руках. Для вклада укажите сумму в deposit {amount_uah}.".into();
            return Ok(());
        }
        let cost = (imp.cost_uah.clamp(0.0, 10_000_000.0) * 100.0).round() as i64;
        if cost > c.cash.max(0) {
            a.note = format!("cannot afford it ({:.0} UAH): {outcome}", cost as f64 / 100.0);
            a.minutes = 15;
            return Ok(());
        }
        // One wish can earn at most a quarter of a month's pay (at least 500 UAH).
        let cap = ((c.me.wage_minor as f64 * 0.25).max(50_000.0)) as i64;
        let income = (imp.income_uah.max(0.0) * 100.0).round() as i64;
        let income = income.min(cap);
        a.ok = true;
        if cost > 0 || income > 0 {
            a.effects.push((me, Delta::Cash { amount: income - cost }));
        }
        for (s, d, cap) in [(Stat::Mood, imp.mood, 8.0), (Stat::Energy, imp.energy, 15.0), (Stat::Health, imp.health, 3.0), (Stat::Fitness, imp.fitness, 2.0), (Stat::Appearance, imp.appearance, 2.0)] {
            let d = d.clamp(-cap, cap);
            if d.abs() > 0.05 {
                a.effects.push((me, stat(s, d)));
            }
        }
        a.note = outcome;
        Ok(())
    }

    /// Asking someone out: the chance comes from how well they know each other, looks, sociability,
    /// distance and age gap. The dice are rolled here; the answer goes into the log.
    fn date(&self, c: &Ctx, rng: &mut Rng, who: ResidentId, a: &mut ResolvedAction) {
        let me = c.me;
        let Some(t) = c.world.residents.get(&who).filter(|t| t.alive && t.id != me.id) else {
            a.note = "there is no such person".into();
            return;
        };
        if me.real || t.real {
            a.note = "romance is not simulated for real people".into();
            return;
        }
        let (my_age, their_age) = (me.age(c.at), t.age(c.at));
        if my_age < 18 || their_age < 18 {
            a.note = "only adults date".into();
            return;
        }
        if me.marital.paired() {
            a.note = format!("already in a relationship with {}", me.partner.and_then(|p| c.world.residents.get(&p)).map(|p| p.name.as_str()).unwrap_or("someone"));
            return;
        }
        if t.marital.paired() {
            a.note = format!("{} is already in a relationship", t.name);
            return;
        }
        if me.city != t.city || me.away_now(c.at).is_some() || t.away_now(c.at).is_some() {
            a.note = format!("{} is not here to meet", t.name);
            return;
        }
        let know = (me.relations.get(&who).copied().unwrap_or(0.0) + t.relations.get(&me.id).copied().unwrap_or(0.0)) as f64 / 2.0;
        if know < -0.2 {
            a.note = format!("{} does not like them enough", t.name);
            return;
        }
        let gap = (my_age as f64 - their_age as f64).abs();
        let p = (0.12 + 0.55 * know.max(0.0) + 0.25 * (me.body.appearance as f64 / 100.0) + 0.12 * me.traits.extraversion as f64
            + if me.district == t.district { 0.08 } else { 0.0 }
            - if gap > 10.0 { 0.15 } else { 0.0 }
            - if gap > 20.0 { 0.2 } else { 0.0 })
        .clamp(0.04, 0.9);
        a.minutes = 120;
        if rng.chance(p) {
            a.ok = true;
            a.effects.push((me.id, Delta::Couple { with: who, status: Marital::Dating }));
            a.note = format!("{} said yes: they are together now", t.name);
        } else {
            a.effects.push((me.id, Delta::Stat { stat: Stat::Mood, d: -3.0 }));
            a.effects.push((me.id, Delta::Relation { with: who, d: -0.05 }));
            a.note = format!("{} politely declined", t.name);
        }
    }

    fn propose(&self, c: &Ctx, rng: &mut Rng, who: ResidentId, a: &mut ResolvedAction) {
        let me = c.me;
        let Some(t) = c.world.residents.get(&who).filter(|t| t.alive) else {
            a.note = "there is no such person".into();
            return;
        };
        if me.partner != Some(who) || me.marital != Marital::Dating {
            a.note = "can propose only to the person they are dating".into();
            return;
        }
        if me.partner_since.is_none_or(|s| c.at.0 - s.0 < 90 * crate::time::MIN_PER_DAY) {
            a.note = "too early to propose: not even three months together".into();
            return;
        }
        let close = me.relations.get(&who).copied().unwrap_or(0.0) as f64;
        let p = (0.3 + 0.45 * close.max(0.0)).clamp(0.1, 0.85);
        a.minutes = 90;
        if rng.chance(p) {
            a.ok = true;
            a.effects.push((me.id, Delta::Couple { with: who, status: Marital::Married }));
            a.note = format!("{} said yes: they are married", t.name);
        } else {
            a.effects.push((me.id, Delta::Stat { stat: Stat::Mood, d: -6.0 }));
            a.note = format!("{} was not ready", t.name);
        }
    }

    fn breakup(&self, c: &Ctx, a: &mut ResolvedAction) {
        let Some(p) = c.me.partner.filter(|p| c.world.residents.contains_key(p)) else {
            a.note = "there is nobody to part with".into();
            return;
        };
        a.ok = true;
        a.minutes = 90;
        let name = c.world.residents[&p].name.clone();
        a.effects.push((c.me.id, Delta::Uncouple { with: p }));
        a.note = format!("ended things with {name}");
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
            .assess_business(self.store, &BusinessRequest { view: c.view.get().clone(), name: name.clone(), archetype: arch.id.clone(), pitch: pitch.clone(), capital_uah })?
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
                city: c.me.city.clone(),
                district: c.me.district.clone(),
                target_staff: arch.target_staff,
                wage_minor: uah_to_minor(arch.wage_uah),
            },
        ));
        let mut orng = Rng::keyed(c.world.seed, &[0xFE17, id as u64]);
        for (i, p) in self.pack.default_offerings(&arch.id, &c.me.district, &mut orng).into_iter().enumerate() {
            a.effects.push((c.me.id, Delta::AddProduct { business: id, id: i as u32 + 1, name: p.name, category: p.category, price_minor: p.price_minor, quality: p.quality }));
        }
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
        // A founder with a public float keeps the majority: no round may take control away.
        if b.float_pct > 0.0 && b.owner_share() - ((equity_pct / 100.0) as f32) < 0.51 {
            a.note = "a funding round would cost the founder control of a listed company".into();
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
        if b.float_pct > 0.0 && b.owner_share() - share < 0.51 {
            a.note = "the founder of a listed company keeps the majority".into();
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
        if p.age(c.at) < 16 {
            a.note = format!("{} is too young to work", p.name);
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
        chance *= 1.+0.004*(crate::life::effective(c.world,c.me,"hiring",c.at)-c.me.skill) as f64;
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
        let aptitude = crate::life::effective(c.world,c.me,"marketing",c.at);
        let boost = (0.5 * (budget as f64 / reference).min(1.0)) as f32 * (1.0 + (aptitude-c.me.skill)*0.009);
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

// Products and prices.
impl Judge<'_> {
    fn find_category(&self, hint: &str, name: &str) -> Option<&crate::pack::Category> {
        self.pack.category(hint.trim()).or_else(|| self.pack.classify(hint)).or_else(|| self.pack.classify(name))
    }

    #[allow(clippy::too_many_arguments)]
    fn add_product(&self, c: &Ctx, business: BusinessId, name: &str, hint: &str, price_uah: f64, quality: f64, a: &mut ResolvedAction) {
        let Some(b) = self.owned_business(c, business) else {
            a.note = "that is not your open business".into();
            return;
        };
        let name = clip(name, 60);
        if name.is_empty() {
            a.note = "a product needs a name".into();
            return;
        }
        if b.products.len() >= 12 {
            a.note = format!("{} already sells a dozen products", b.name);
            return;
        }
        let Some(cat) = self.find_category(hint, &name) else {
            a.note = format!("could not place '{name}' in the product catalog; describe it as a common kind of product, for example 'LED bulb', 'laptop' or 'espresso'");
            return;
        };
        // What you can make is limited by what you can do: better craft takes more skill.
        let cap = (0.35 + 0.6 * crate::life::effective(c.world,c.me,"product",c.at) as f64 / 100.0).min(0.95);
        let quality = (if quality <= 0.0 { 0.5 } else { quality }).clamp(0.1, 0.95).min(cap) as f32;
        let infl = self.pack.inflation_at(c.at);
        let reference = self.pack.category_price_base_minor(cat, quality, &b.district);
        let price_base = if price_uah <= 0.0 { reference } else { price_uah * 100.0 / infl };
        if price_base < reference * 0.25 || price_base > reference * 6.0 {
            a.note = format!(
                "a {} of that quality sells for about {:.0} UAH (buyers will not believe prices below {:.0} or above {:.0})",
                cat.title,
                reference * infl / 100.0,
                reference * 0.25 * infl / 100.0,
                reference * 6.0 * infl / 100.0
            );
            return;
        }
        let id = b.products.iter().map(|p| p.id).max().unwrap_or(0) + 1;
        a.ok = true;
        a.minutes = 90;
        a.effects.push((
            c.me.id,
            Delta::AddProduct { business, id, name: name.clone(), category: cat.id.clone(), price_minor: price_base.round() as i64, quality },
        ));
        a.note = format!("{} now sells {name} ({}) for {:.0} UAH, quality {:.0}%", b.name, cat.title, price_base * infl / 100.0, quality * 100.0);
    }

    fn set_price(&self, c: &Ctx, business: BusinessId, product: &str, price_uah: f64, a: &mut ResolvedAction) {
        let Some(b) = self.owned_business(c, business) else {
            a.note = "that is not your open business".into();
            return;
        };
        let wanted = product.trim().to_lowercase();
        let found = b.products.iter().find(|p| p.name.to_lowercase() == wanted || p.id.to_string() == wanted);
        let Some(p) = found else {
            a.note = format!("{} has no product '{product}'", b.name);
            return;
        };
        let infl = self.pack.inflation_at(c.at);
        let price_base = price_uah * 100.0 / infl;
        if let Some(cat) = self.pack.category(&p.category) {
            let reference = self.pack.category_price_base_minor(cat, p.quality, &b.district);
            if price_base < reference * 0.25 || price_base > reference * 6.0 {
                a.note = format!("a {} sells for about {:.0} UAH; {price_uah:.0} is not believable", cat.title, reference * infl / 100.0);
                return;
            }
        }
        if price_base < 1.0 {
            a.note = "a price must be positive".into();
            return;
        }
        a.ok = true;
        a.minutes = 20;
        a.effects.push((c.me.id, Delta::SetPrice { business, product: p.id, price_minor: price_base.round() as i64 }));
        a.note = format!("set the price of {} to {:.0} UAH", p.name, price_uah);
    }
}

// Borders, travel and moving between countries.
impl Judge<'_> {
    fn world_is_wide(&self) -> bool {
        !self.pack.migration.cities.is_empty()
    }

    fn resolve_city(&self, text: &str) -> Option<&crate::pack::CityCfg> {
        let q = text.trim().to_lowercase();
        self.pack.migration.cities.iter().find(|c| c.id == q || c.name.to_lowercase() == q)
    }

    fn resolve_country(&self, text: &str) -> Option<&crate::pack::Country> {
        let q = text.trim();
        self.pack
            .country(&q.to_uppercase())
            .or_else(|| self.pack.migration.countries.iter().find(|k| k.name.eq_ignore_ascii_case(q)))
            .or_else(|| self.resolve_city(q).and_then(|c| self.pack.country(&c.country)))
    }

    fn home_district(&self, city: &crate::pack::CityCfg) -> String {
        if city.id == self.pack.world.home_city {
            return self.pack.world.district[0].id.clone();
        }
        city.districts.first().cloned().unwrap_or_else(|| "center".to_string())
    }

    fn no_wider_world(&self, a: &mut ResolvedAction) -> bool {
        if self.world_is_wide() {
            return false;
        }
        a.note = "this world has no other countries yet".into();
        true
    }

    fn research(&self, c: &Ctx, country: &str, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(k) = self.resolve_country(country) else {
            let known: Vec<&str> = self.pack.migration.countries.iter().map(|k| k.id.as_str()).collect();
            a.note = format!("no such country '{country}'; known: {}", known.join(", "));
            return;
        };
        if legal::researched(&c.me.knowledge, &k.id) {
            a.note = format!("already knows the rules for {}; the next steps are seek_foreign_job, apply_visa, apply_residence or travel", k.name);
            return;
        }
        let note = clip(&legal::describe(self.pack, c.me, &k.id, c.at), 1100);
        a.ok = true;
        a.minutes = 45;
        a.effects.push((c.me.id, Delta::Learned { note }));
        a.note = format!("researched the rules for {}", k.name);
    }

    fn trip_cost_minor(&self, c: &Ctx, city: &crate::pack::CityCfg, days: i64) -> (i64, f64) {
        let infl = self.pack.inflation_at(c.at);
        let (price, hours) = match self.pack.route(&c.me.city, &city.id) {
            Some(r) => (r.price_uah_2019, r.hours),
            None => (6000.0, 8.0),
        };
        let stay = days as f64 * 1500.0 * self.pack.city_price_factor(&city.id, 0.3);
        (((price * 2.0 + stay) * 100.0 * infl).round() as i64, hours)
    }

    fn travel(&self, c: &Ctx, city: &str, days: i64, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(dest) = self.resolve_city(city) else {
            a.note = format!("no such city '{city}'");
            return;
        };
        if !(1..=60).contains(&days) {
            a.note = "a trip lasts from 1 to 60 days".into();
            return;
        }
        if dest.id == c.me.city {
            a.note = format!("already lives in {}", dest.name);
            return;
        }
        match legal::right_to_enter(self.pack, c.me, &dest.country, c.at) {
            Right::Citizen | Right::Permit { .. } => {}
            Right::Visitor { days: allowed, .. } if days <= allowed as i64 => {}
            Right::Visitor { days: allowed, .. } => {
                a.note = format!("may stay in {} only {allowed} days at a time", dest.name);
                return;
            }
            Right::NeedVisa { fee_uah, .. } => {
                a.note = format!("needs a visa for {} first (apply_visa, fee about {fee_uah:.0} UAH)", dest.name);
                return;
            }
            Right::Closed => {
                a.note = format!("the border to {} is closed to them at the moment", dest.name);
                return;
            }
            Right::Unknown => {
                a.note = format!("nothing is known about entering {}", dest.name);
                return;
            }
        }
        let (cost, hours) = self.trip_cost_minor(c, dest, days);
        if c.cash < cost {
            a.note = format!("cannot afford a {days}-day trip to {} ({:.0} UAH)", dest.name, cost as f64 / 100.0);
            return;
        }
        a.ok = true;
        a.minutes = (hours * 60.0) as i64;
        a.effects.push((c.me.id, Delta::Cash { amount: -cost }));
        a.effects.push((c.me.id, Delta::Trip { city: dest.id.clone(), until: c.at.plus_days(days) }));
        a.effects.push((c.me.id, stat(Stat::Mood, (2.0 + days as f32 / 2.0).min(9.0))));
        a.effects.push((c.me.id, stat(Stat::Energy, -4.0)));
        a.note = format!("travelled to {} for {days} days ({:.0} UAH)", dest.name, cost as f64 / 100.0);
    }

    fn apply_visa(&self, c: &Ctx, rng: &mut Rng, country: &str, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(k) = self.resolve_country(country) else {
            a.note = format!("no such country '{country}'");
            return;
        };
        match legal::right_to_enter(self.pack, c.me, &k.id, c.at) {
            Right::NeedVisa { fee_uah, days, success } => {
                if c.me.cases.iter().any(|x| x.open && x.kind == "visa" && x.country == k.id) {
                    a.note = format!("already waiting for a visa to {}", k.name);
                    return;
                }
                let fee = uah_to_minor(fee_uah * self.pack.inflation_at(c.at));
                if c.cash < fee {
                    a.note = format!("cannot afford the visa fee for {} ({fee_uah:.0} UAH)", k.name);
                    return;
                }
                let chance = (success * (0.85 + 0.15 * c.me.skill as f64 / 100.0)).clamp(0.02, 0.98);
                let wait = (days as f64 * rng.lognormal(1.0, 0.25)).round().max(1.0) as i64;
                let case = Case { id: c.me.cases.iter().map(|x| x.id).max().unwrap_or(0) + 1, kind: "visa".into(), path: k.id.clone(), country: k.id.clone(), filed: c.at, decide_at: c.at.plus_days(wait), chance: chance as f32, open: true };
                a.ok = true;
                a.minutes = 150;
                a.effects.push((c.me.id, Delta::Cash { amount: -fee }));
                a.effects.push((c.me.id, Delta::FileCase { case }));
                a.note = format!("applied for a visa to {} (fee {fee_uah:.0} UAH, decision in about {wait} days)", k.name);
            }
            Right::Citizen => a.note = format!("is a citizen of {}", k.name),
            Right::Permit { .. } | Right::Visitor { .. } => a.note = format!("needs no visa for {} right now", k.name),
            Right::Closed => a.note = format!("{} is closed to them; a visa cannot be applied for", k.name),
            Right::Unknown => a.note = format!("nothing is known about visas for {}", k.name),
        }
    }

    fn apply_residence(&self, c: &Ctx, rng: &mut Rng, path: &str, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(p) = self.pack.migration.paths.iter().find(|x| x.id.eq_ignore_ascii_case(path.trim())) else {
            a.note = format!("no residence route '{path}'; research the country to learn the route ids");
            return;
        };
        if p.kind == "citizenship" {
            a.note = "that is a citizenship route: use apply_citizenship".into();
            return;
        }
        if c.at < p.start_t || c.at > p.end_t || !p.from_countries.iter().any(|f| f == &c.me.citizenship || f == "*") {
            a.note = format!("route {} is not open to them now", p.id);
            return;
        }
        if c.me.permit.as_ref().is_some_and(|x| x.country == p.to && x.until > c.at) {
            a.note = format!("already has a residence permit for {}", p.to);
            return;
        }
        if c.me.cases.iter().filter(|x| x.open).count() >= 2 {
            a.note = "already has two applications waiting".into();
            return;
        }
        let gaps = legal::unmet(p, c.me, c.cash, c.at);
        if !gaps.is_empty() {
            a.note = format!("cannot apply by {} yet: needs {}", p.id, gaps.join("; "));
            return;
        }
        let fee = uah_to_minor(p.fee_uah);
        let chance = legal::success_chance(p, c.me);
        let months = p.processing_months * rng.lognormal(1.0, 0.25);
        let case = Case { id: c.me.cases.iter().map(|x| x.id).max().unwrap_or(0) + 1, kind: "residence".into(), path: p.id.clone(), country: p.to.clone(), filed: c.at, decide_at: c.at.plus_days((months * 30.44).round().max(1.0) as i64), chance: chance as f32, open: true };
        a.ok = true;
        a.minutes = 240;
        a.effects.push((c.me.id, Delta::Cash { amount: -fee }));
        a.effects.push((c.me.id, Delta::FileCase { case }));
        a.note = format!("applied for residence in {} by {} (fee {:.0} UAH, about {months:.1} months, {:.0}% chance)", p.to, p.id, p.fee_uah, chance * 100.0);
    }

    fn seek_foreign_job(&self, c: &Ctx, rng: &mut Rng, country: &str, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(k) = self.resolve_country(country) else {
            a.note = format!("no such country '{country}'");
            return;
        };
        if k.id == c.me.citizenship {
            a.note = "that is the home country: use job_search".into();
            return;
        }
        if c.me.offer.as_ref().is_some_and(|o| o.country == k.id && o.until > c.at) {
            a.note = format!("already holds a job offer from {}", k.name);
            return;
        }
        let tongue = k.languages.iter().map(|l| c.me.languages.get(l).copied().unwrap_or(0.0)).fold(0.0f32, f32::max) as f64;
        let english = c.me.languages.get("en").copied().unwrap_or(0.0) as f64;
        let chance = (0.05 + 0.35 * c.me.skill as f64 / 100.0 + 0.2 * tongue.max(english * 0.8)).clamp(0.02, 0.8);
        a.ok = true;
        a.minutes = 240;
        a.effects.push((c.me.id, stat(Stat::Energy, -3.0)));
        if rng.chance(chance) {
            let wage_factor = k.wage_level * (0.6 + 0.4 * tongue.max(english * 0.8)) * (0.8 + 0.4 * c.me.skill as f64 / 100.0);
            a.effects.push((c.me.id, Delta::GrantOffer { country: k.id.clone(), until: c.at.plus_days(90), wage_factor: wage_factor as f32 }));
            a.effects.push((c.me.id, stat(Stat::Mood, 6.0)));
            a.note = format!("got a job offer in {} (valid 90 days)", k.name);
        } else {
            a.note = format!("looked for work in {}; no offer yet", k.name);
        }
    }

    fn relocate(&self, c: &Ctx, rng: &mut Rng, city: &str, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(dest) = self.resolve_city(city) else {
            a.note = format!("no such city '{city}'");
            return;
        };
        if dest.id == c.me.city {
            a.note = format!("already lives in {}", dest.name);
            return;
        }
        let right = legal::right_to_enter(self.pack, c.me, &dest.country, c.at);
        let (visitor_days, may_work) = match &right {
            Right::Citizen => (None, true),
            Right::Permit { allows_work } => (None, *allows_work),
            Right::Visitor { days, work } => (Some(*days as i64), *work),
            Right::NeedVisa { .. } => {
                a.note = format!("cannot move to {}: a visa or a residence permit is needed first", dest.name);
                return;
            }
            Right::Closed => {
                a.note = format!("cannot move to {}: the border is closed to them", dest.name);
                return;
            }
            Right::Unknown => {
                a.note = format!("cannot move to {}: nothing is known about the rules", dest.name);
                return;
            }
        };
        // Moving costs the journey, a mover's bill and the first month's rent.
        let cost = legal::relocation_cost(self.pack, c.me, dest, c.at);
        if c.cash < cost {
            a.note = format!("cannot afford to move to {} ({:.0} UAH for the journey, movers and the first rent)", dest.name, cost as f64 / 100.0);
            return;
        }
        a.ok = true;
        a.minutes = 1200;
        a.effects.push((c.me.id, Delta::Cash { amount: -cost }));
        a.effects.push((c.me.id, Delta::MoveCity { city: dest.id.clone(), district: self.home_district(dest) }));
        a.effects.push((c.me.id, Delta::VisitorUntil { until: visitor_days.map(|d| c.at.plus_days(d)) }));
        let mut note = format!("moved to {}", dest.name);
        match c.me.offer.as_ref().filter(|o| o.country == dest.country && o.until > c.at) {
            Some(o) if may_work => {
                let base = rng.lognormal(14_000.0, 0.25) * o.wage_factor as f64;
                a.effects.push((c.me.id, Delta::SetJob { profession: Some("abroad_employee".into()), wage_minor: uah_to_minor(base) }));
                note.push_str(&format!(" and started a job there at about {:.0} UAH a month", base));
            }
            Some(_) => note.push_str("; the job offer cannot be taken up without the right to work"),
            None => note.push_str("; no job yet"),
        }
        if let Some(d) = visitor_days {
            note.push_str(&format!("; may stay {d} days without a permit"));
        }
        a.note = note;
    }

    fn plan_move(&self, c: &Ctx, city: &str, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(dest) = self.resolve_city(city) else {
            a.note = format!("no such city '{city}'");
            return;
        };
        if dest.id == c.me.city {
            a.note = format!("already lives in {}", dest.name);
            return;
        }
        a.ok = true;
        a.minutes = 30;
        a.effects.push((c.me.id, Delta::MovePlan { city: Some(dest.id.clone()) }));
        a.effects.push((c.me.id, stat(Stat::Mood, 1.0)));
        let step = legal::next_step(self.pack, c.me, &dest.id, c.at).map(|s| s.text).unwrap_or_default();
        a.note = format!("decided to move to {}. {step}", dest.name);
    }

    fn drop_move_plan(&self, c: &Ctx, a: &mut ResolvedAction) {
        if c.me.move_plan.is_none() {
            a.note = "has no move planned".into();
            return;
        }
        a.ok = true;
        a.minutes = 5;
        a.effects.push((c.me.id, Delta::MovePlan { city: None }));
        a.note = "gave up the plan to move".into();
    }

    fn study_language(&self, c: &Ctx, language: &str, minutes: i64, a: &mut ResolvedAction) {
        let lang = language.trim().to_lowercase();
        if lang.len() < 2 || lang.len() > 3 || !lang.chars().all(|ch| ch.is_ascii_lowercase()) {
            a.note = format!("'{language}' is not a language code (use e.g. en, de, pl)");
            return;
        }
        let minutes = minutes.clamp(30, 240);
        let hours = minutes as f32 / 60.0;
        let current = c.me.languages.get(&lang).copied().unwrap_or(0.0);
        a.ok = true;
        a.minutes = minutes;
        // Diminishing returns as the language gets good; curious people learn a little faster.
        let gain = 0.012 * hours * (0.6 + 0.4 * c.me.traits.openness) * (1.0 - current).max(0.1);
        a.effects.push((c.me.id, Delta::Language { lang: lang.clone(), d: gain }));
        a.effects.push((c.me.id, stat(Stat::Energy, -2.0 * hours)));

        a.note = format!("studied {lang} for {hours:.1}h (level {:.2})", current + gain);
    }

    fn apply_citizenship(&self, c: &Ctx, rng: &mut Rng, country: &str, a: &mut ResolvedAction) {
        if self.no_wider_world(a) {
            return;
        }
        let Some(k) = self.resolve_country(country) else {
            a.note = format!("no such country '{country}'");
            return;
        };
        let Some(p) = c.me.permit.as_ref().filter(|p| p.country == k.id && p.until > c.at) else {
            a.note = format!("needs a valid residence permit in {} first", k.name);
            return;
        };
        if p.years_to_citizenship <= 0.0 {
            a.note = format!("this permit in {} does not lead to citizenship", k.name);
            return;
        }
        let lived = c.at.years_since(p.since);
        let mut gaps = Vec::new();
        if lived < p.years_to_citizenship as f64 {
            gaps.push(format!("{:.1} more years of residence", p.years_to_citizenship as f64 - lived));
        }
        let tongue = k.languages.iter().map(|l| c.me.languages.get(l).copied().unwrap_or(0.0)).fold(0.0f32, f32::max);
        if tongue < 0.5 {
            gaps.push(format!("a language level of 0.5 in {} (has {tongue:.2})", k.languages.join("/")));
        }
        if c.me.cases.iter().any(|x| x.open && x.kind == "citizenship") {
            gaps.push("the earlier application to be decided".to_string());
        }
        let fee = uah_to_minor(6000.0);
        if c.cash < fee {
            gaps.push("the fee of 6000 UAH".to_string());
        }
        if !gaps.is_empty() {
            a.note = format!("cannot apply for {} citizenship yet: needs {}", k.name, gaps.join("; "));
            return;
        }
        let wait = (270.0 * rng.lognormal(1.0, 0.2)).round() as i64;
        let case = Case { id: c.me.cases.iter().map(|x| x.id).max().unwrap_or(0) + 1, kind: "citizenship".into(), path: k.id.clone(), country: k.id.clone(), filed: c.at, decide_at: c.at.plus_days(wait), chance: 0.85, open: true };
        a.ok = true;
        a.minutes = 300;
        a.effects.push((c.me.id, Delta::Cash { amount: -fee }));
        a.effects.push((c.me.id, Delta::FileCase { case }));
        a.note = format!("applied for {} citizenship (decision in about {} months)", k.name, wait / 30);
    }
}

#[cfg(test)]
mod narration_tests {
    #[test]
    fn narrated_savings_need_a_real_transaction() {
        assert!(super::claims_deposit("Я перевела часть накоплений на сберегательный счёт."));
        assert!(!super::claims_deposit("Сравнила проценты по разным вкладам."));
    }
}
