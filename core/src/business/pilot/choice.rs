//! A resident can independently request a workshop, an ordinary tutor, or neither.
//! Price fields confirm a quote. Only the simulation sets the amounts posted.
use super::{Alternative, Record, Terms, Trial};
use crate::{
    events::Event,
    initiatives::{Card, Stage},
    life,
    model::{BusinessId, Delta, ResidentId, Stat},
    sim::Sim,
    time::MIN_PER_HOUR,
    world::{Business, Resident, World},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};

const HOUR: &str = "tutor_hour_university";
const CAPACITY: u8 = 3;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Launch {
        owner: ResidentId,
        idea: u32,
        setup_minor: i64,
        price_minor: i64,
    },
    Stop {
        owner: ResidentId,
        idea: u32,
    },
    Respond {
        buyer: ResidentId,
        idea: u32,
        bid: Bid,
    },
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Bid {
    Refuse {},
    Workshop {
        subject: String,
        price_minor: i64,
    },
    Tutor {
        seller: Alternative,
        price_minor: i64,
    },
}

#[derive(Clone, Debug, Serialize)]
pub struct Quote {
    pub seller: Alternative,
    pub name: String,
    pub price_minor: i64,
    pub quality: f32,
}

/// Keep totals well within integer arithmetic and the JSON safe range.
/// No free offering from a missing category or an invalid pack.
fn minor(value: f64) -> Option<i64> {
    let n = value.round();
    (1.0..=1_000_000_000.0).contains(&n).then_some(n as i64)
}

fn here<'a>(world: &'a World, b: &Business, who: ResidentId) -> Option<&'a Resident> {
    let t = world.now;
    world.residents.get(&who).filter(|r| {
        life::available(r, t)
            && r.age(t) >= 18
            && r.city == b.city
            && !b.city.is_empty()
            && r.away_now(t).is_none()
    })
}

fn source(world: &World, owner: ResidentId, idea: u32) -> Option<&Card> {
    let c = &world.initiatives.items.get(&idea)?.card;
    (c.id == idea
        && c.owner == owner
        && c.partner.is_none()
        && c.parent.is_none()
        && c.invite.is_none()
        && c.stage == Stage::Published
        && c.updated <= world.now
        && c.owner_work
        && c.fee_uah == 0
        && life::SUBJECTS.iter().any(|s| s.0 == c.field))
    .then_some(c)
}

fn terms(sim: &Sim, b: &Business, idea: u32) -> Option<Terms> {
    let w = &sim.world;
    let r = here(w, b, b.owner)?;
    let c = source(w, b.owner, idea)?;
    if !b.open
        || r.body.energy < 22.0
        || w.pilots.get(b.id).is_some()
        || w.pilots.claimed.contains(&idea)
    {
        return None;
    }
    let cat = sim.pack.category(HOUR).filter(|c| c.leaf)?;
    let quality = (0.35 + 0.6 * life::effective(w, r, &c.field, w.now) / 100.0).min(0.95);
    let price_minor = minor(
        sim.pack
            .category_price_base_minor(cat, quality, &b.district)
            * sim.pack.inflation_at(w.now),
    )?;
    let setup_minor = minor(price_minor as f64 * cat.cogs_ratio * f64::from(CAPACITY))?;
    let tax = sim.pack.social.business_tax_rate;
    if !(0.0..=1.0).contains(&cat.cogs_ratio) || !(0.0..=0.98).contains(&tax) {
        return None;
    }
    // The two fees are rounded independently. At extreme tax rates, the sum
    // can exceed a very small price by a kopiyka even if the rates sum to 1.
    let commission_minor = (price_minor * 2 + 50) / 100;
    let tax_minor = (price_minor as f64 * tax).round() as i64;
    if tax_minor + commission_minor > price_minor {
        return None;
    }
    Some(Terms {
        idea,
        owner: b.owner,
        price_minor,
        setup_minor,
        seats: CAPACITY,
        commission_minor,
        tax_minor,
    })
}

/// Only the owner's own registry, never a scan of all published works.
pub fn proposals<'a>(sim: &'a Sim, b: &'a Business) -> impl Iterator<Item = Terms> + 'a {
    sim.world
        .initiatives
        .personal(b.owner)
        .filter_map(move |i| terms(sim, b, i.card.id))
}

/// Same category, ordinary cash flow. Never resolve by product name or array
/// position: shops can offer multiple lessons with identical titles.
fn quote(sim: &Sim, b: &Business, seller: Alternative) -> Option<Quote> {
    let infl = sim.pack.inflation_at(sim.world.now);
    match seller {
        Alternative::Outside {} => {
            let cat = sim.pack.category(HOUR).filter(|c| c.leaf)?;
            let price_minor =
                minor(sim.pack.category_price_base_minor(cat, 0.5, &b.district) * infl)?;
            Some(Quote {
                seller,
                name: "Внешний преподаватель".into(),
                price_minor,
                quality: 0.5,
            })
        }
        Alternative::Product { business, product } => {
            let firm = sim
                .world
                .businesses
                .get(&business)
                .filter(|o| o.open && o.city == b.city)?;
            let p = firm
                .products
                .iter()
                .find(|p| p.id == product && p.category == HOUR)?;
            let price_minor = minor(p.price_minor as f64 * infl)?;
            Some(Quote {
                seller,
                name: format!("{} · {} №{}", firm.name, p.name, p.id),
                price_minor,
                quality: p.quality,
            })
        }
    }
}

/// Bound the working set and response even in a city full of teachers.
/// Ties keep the stable order: external option, business ID, product order.
pub fn alternatives(sim: &Sim, b: &Business) -> (Vec<Quote>, usize) {
    const LIMIT: usize = 24;
    let mut choices: Vec<Quote> = Vec::with_capacity(LIMIT + 1);
    let mut count = 0;
    let local = sim
        .world
        .businesses
        .values()
        .filter(|firm| firm.open && firm.city == b.city)
        .flat_map(|firm| {
            firm.products
                .iter()
                .filter(|p| p.category == HOUR)
                .map(|p| Alternative::Product {
                    business: firm.id,
                    product: p.id,
                })
        });
    for q in std::iter::once(Alternative::Outside {})
        .chain(local)
        .filter_map(|seller| quote(sim, b, seller))
    {
        count += 1;
        let pos = choices.partition_point(|a| a.price_minor <= q.price_minor);
        if pos < LIMIT {
            choices.insert(pos, q);
            choices.truncate(LIMIT);
        }
    }
    (choices, count)
}

/// A closed or suspended trial retains its previous receipts, not permission to sell.
pub fn status(w: &World, b: &Business, trial: &Trial) -> Result<(), &'static str> {
    if !b.open {
        return Err("Компания закрыта");
    }
    if trial.stopped.is_some() {
        return Err("Пилот остановлен");
    }
    if trial.sold >= trial.terms.seats {
        return Err("Места закончились");
    }
    if b.owner != trial.terms.owner || source(w, b.owner, trial.terms.idea).is_none() {
        return Err("Нет прав на разработку");
    }
    if here(w, b, b.owner).is_none() {
        return Err("Автор недоступен в городе компании");
    }
    Ok(())
}

impl Sim {
    /// Serialized by the same single-writer simulation thread as player turns.
    /// One INSERT, then replay that exact event. No split ordinary/pilot checkout.
    pub fn city_pilot(&mut self, id: BusinessId, action: Action) -> Result<i64> {
        let w = &self.world;
        let b = w.businesses.get(&id).context("Компания не найдена")?;
        let mut effects = vec![];
        let (who, record) = match action {
            Action::Launch {
                owner,
                idea,
                setup_minor,
                price_minor,
            } => {
                ensure!(owner == b.owner, "Запуск доступен только владельцу");
                let terms = terms(self, b, idea)
                    .context("Запуск недоступен: проверьте автора, публикацию, город и силы")?;
                ensure!(
                    setup_minor == terms.setup_minor && price_minor == terms.price_minor,
                    "Условия изменились, откройте карточку заново"
                );
                ensure!(
                    b.cash_minor >= terms.setup_minor,
                    "В кассе не хватает денег на подготовку"
                );
                effects.push((
                    owner,
                    Delta::BusinessCash {
                        id,
                        amount: -terms.setup_minor,
                    },
                ));
                effects.push((
                    owner,
                    Delta::Stat {
                        stat: Stat::Energy,
                        d: -12.0,
                    },
                ));
                (owner, Record::Launch { terms })
            }
            Action::Stop { owner, idea } => {
                let x = w.pilots.get(id).context("Нет пилота")?;
                ensure!(
                    b.open
                        && b.owner == owner
                        && x.terms.owner == owner
                        && x.terms.idea == idea
                        && x.stopped.is_none()
                        && x.sold < x.terms.seats
                        && w.residents
                            .get(&owner)
                            .is_some_and(|r| life::available(r, w.now)),
                    "Остановить этот пилот нельзя"
                );
                (owner, Record::Stop)
            }
            Action::Respond { buyer, idea, bid } => {
                let trial = w.pilots.get(id).context("Нет пилота")?;
                status(w, b, trial).map_err(anyhow::Error::msg)?;
                ensure!(
                    trial.terms.idea == idea && buyer != b.owner,
                    "Проверьте предложение и покупателя"
                );
                ensure!(!trial.answered(buyer), "Ответ уже зарегистрирован");
                let r = here(w, b, buyer).context("Нужен взрослый житель в городе компании")?;
                let record = match bid {
                    Bid::Refuse {} => Record::Refuse,
                    choice => self.checkout(b, trial, r, choice, &mut effects)?,
                };
                (buyer, record)
            }
        };
        effects.push((
            who,
            Delta::Pilot {
                business: id,
                record: Box::new(record),
            },
        ));
        let event = Event::Effects {
            id: who,
            cause: "Практикум по опубликованной разработке".into(),
            effects,
        };
        let seq = self.store.append(w.now, &event)?;
        self.world.apply(self.world.now, &event);
        self.stats.events += 1;
        Ok(seq)
    }

    fn checkout(
        &self,
        b: &Business,
        trial: &Trial,
        buyer: &Resident,
        bid: Bid,
        effects: &mut Vec<(ResidentId, Delta)>,
    ) -> Result<Record> {
        let w = &self.world;
        let now = w.now;
        let who = buyer.id;
        ensure!(
            buyer.body.energy >= 16.0,
            "Не хватает сил для часового занятия"
        );
        ensure!(
            w.pilots
                .last_study
                .get(&who)
                .is_none_or(|last| now.0.saturating_sub(last.0) >= MIN_PER_HOUR),
            "Уже идёт занятие"
        );
        let (price, subject, format, record) = match bid {
            Bid::Workshop {
                subject,
                price_minor,
            } => {
                let t = &trial.terms;
                let card = &w.initiatives.items[&t.idea].card;
                ensure!(subject == card.field, "Навык не соответствует запросу");
                ensure!(price_minor == t.price_minor, "Проверьте цену практикума");
                let amount = t.price_minor - t.commission_minor - t.tax_minor;
                ensure!(b.cash_minor.checked_add(amount).is_some(), "Лимит кассы");
                effects.push((who, Delta::BusinessCash { id: b.id, amount }));
                (
                    t.price_minor,
                    card.field.as_str(),
                    "course",
                    Record::Sale {
                        price_minor: t.price_minor,
                        commission_minor: t.commission_minor,
                        tax_minor: t.tax_minor,
                    },
                )
            }
            Bid::Tutor {
                seller,
                price_minor,
            } => {
                let q = quote(self, b, seller).context("Нет такого предложения")?;
                ensure!(price_minor == q.price_minor, "Изменилась цена занятия");
                if let Alternative::Product { business, .. } = seller {
                    let other = &w.businesses[&business];
                    ensure!(other.owner != who, "Нельзя купить у самого себя");
                    ensure!(
                        other.cash_minor.checked_add(q.price_minor).is_some()
                            && other.sales_month.checked_add(q.price_minor).is_some(),
                        "Лимит кассы"
                    );
                    effects.push((
                        who,
                        Delta::Sale {
                            business,
                            amount_minor: q.price_minor,
                        },
                    ));
                }
                (
                    q.price_minor,
                    "learning",
                    "mentor",
                    Record::Other {
                        seller,
                        price_minor: q.price_minor,
                    },
                )
            }
            Bid::Refuse {} => unreachable!(),
        };
        ensure!(buyer.cash_minor >= price, "Не хватает денег у покупателя");
        effects.push((who, Delta::Cash { amount: -price }));
        effects.push((
            who,
            Delta::Stat {
                stat: Stat::Energy,
                d: -6.0,
            },
        ));
        effects.push((
            who,
            life::experience(w, buyer, now, subject, format, MIN_PER_HOUR),
        ));
        Ok(record)
    }
}
