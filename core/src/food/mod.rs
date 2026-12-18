//! №159. Fictional, local-only restaurant service. The R6 journal is the
//! source of truth; there is no HTTP endpoint, second clock or balance.
mod journal;
pub(crate) use journal::SEAL;
pub use journal::{Access, Outcome};

use crate::{
    events::Event,
    life,
    model::{Delta, Primitive, Stat},
    sim::weekly_phase,
    time::{MIN_PER_WEEK, SimTime},
    world::{Business, Product, Resident, World},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const CLOSE: i64 = 21 * 60;
const MAX_REQUESTS: usize = 25_000;
const MAX_REV: i64 = (1 << 53) - 1;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Platform {
    Glovo,
    Wolt,
}

impl Platform {
    // Explicit lab policies, not descriptions of live platforms.
    fn wait_limit(self) -> i64 {
        match self {
            Self::Glovo => 60,
            Self::Wolt => 30,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Method {
    Delivery,
    Pickup,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    /// One daily allocation per product from an existing kitchen.
    Stock {
        business: u32,
        product: u32,
        portions: u8,
        price_minor: i64,
    },
    Order {
        lot: i64,
        platform: Platform,
        method: Method,
        total_minor: i64,
    },
    Invite {
        order: i64,
        courier: u32,
    },
    /// A specific, consenting fictional courier. Not inferred from occupation.
    Volunteer {
        order: i64,
    },
    Pickup {
        order: i64,
    },
    Cancel {
        order: i64,
    },
    Pay {
        order: i64,
        total_minor: i64,
        ready_minute: i64,
    },
    Eat {
        order: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub expected_seed: u64,
    pub actor: u32,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub action: Action,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub lot: i64,
    pub order_id: Option<i64>,
    pub payment_ref: Option<i64>,
    pub kitchen_start_minute: Option<i64>,
    pub ready_minute: Option<i64>,
    pub arrival_minute: Option<i64>,
    pub charged_minor: i64,
    pub courier_minor: i64,
    pub cost_minutes: i64,
    pub courier_minutes: i64,
    pub cold: Option<bool>,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
    receipt: Receipt,
}

#[derive(Clone, Debug)]
struct Lot {
    business: u32,
    owner: u32,
    product: u32,
    portions: u8,
    price_minor: i64,
    base_minor: i64,
    allocations: Vec<i64>,
    closes: i64,
    city: String,
    district: String,
}
#[derive(Clone, Debug)]
struct Order {
    lot: i64,
    buyer: u32,
    platform: Platform,
    method: Method,
    home: String,
    created: i64,
    invited: Option<u32>,
    courier: Option<u32>,
    cancelled: bool,
    paid: Option<(i64, Receipt)>,
    eaten: Option<i64>,
}
impl Order {
    fn held(&self, now: i64) -> bool {
        !self.cancelled && self.paid.is_none() && now < self.created + 15
    }
    fn leg(&self, lot: &Lot) -> i64 {
        if self.home == lot.district { 15 } else { 50 }
    }
    fn fee(&self, lot: &Lot) -> i64 {
        if self.method == Method::Pickup {
            0
        } else {
            100 * self.leg(lot)
        }
    }
}

#[derive(Default, Clone, Debug)]
pub struct Book {
    revision: i64,
    id: Option<String>,
    initial_seed: Option<u64>,
    last: i64,
    seal: u64,
    receipts: BTreeMap<String, Record>,
    lots: BTreeMap<i64, Lot>,
    orders: BTreeMap<i64, Order>,
    kitchen: BTreeMap<u32, i64>,
    native_until: BTreeMap<u32, i64>,
    busy_until: BTreeMap<u32, i64>,
    last_meal: BTreeMap<u32, i64>,
}

fn valid_key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && !matches!(s, "." | "..")
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b))
}

fn person(w: &World, actor: u32, t: SimTime) -> Result<&Resident> {
    w.residents
        .get(&actor)
        .filter(|r| {
            !r.real
                && r.age(t) >= 18
                && life::available(r, t)
                && !r.city.is_empty()
                && !r.district.is_empty()
                && r.away_now(t).is_none()
        })
        .context("Участник недоступен")
}

// Positive list of prepared dishes from the Kyiv pack. Never turn a drink,
// catering booking or a free-text name into a meal by fuzzy matching.
fn dish(p: &Product) -> bool {
    matches!(
        p.category.as_str(),
        "breakfast_set"
            | "omelette_plate"
            | "porridge_bowl"
            | "business_lunch"
            | "soup_borscht"
            | "soup_other"
            | "salad_side"
            | "salad_caesar"
            | "varenyky_plate"
            | "deruny_plate"
            | "chicken_kyiv"
            | "cutlet_garnish"
            | "burger_restaurant"
            | "steak_beef"
            | "steak_premium_ribeye"
            | "pasta_plate"
            | "pizza_30cm"
            | "pizza_40cm"
            | "risotto_plate"
            | "fish_main"
            | "salmon_steak"
            | "shashlik_pork"
            | "chicken_grilled"
            | "shawarma_item"
            | "hotdog_item"
            | "fast_food_combo"
            | "fries_portion"
            | "nuggets_nine"
            | "wrap_street"
            | "sandwich_cafe"
            | "sushi_roll_eight"
            | "sushi_set_large"
            | "ramen_bowl"
            | "pho_bowl"
            | "wok_noodles"
            | "dim_sum_basket"
            | "poke_bowl"
            | "sashimi_plate"
    )
}

fn venue(w: &World, business: u32, product: u32, t: SimTime) -> Result<(&Business, &Product)> {
    let b = w
        .businesses
        .get(&business)
        .filter(|b| {
            b.open
                && b.archetype == "food_venue"
                && b.founded <= t
                && !b.city.is_empty()
                && !b.district.is_empty()
        })
        .context("Ресторан недоступен")?;
    person(w, b.owner, t)?;
    let mut ps = b.products.iter().filter(|p| p.id == product);
    let p = ps
        .next()
        .filter(|p| dish(p) && (1..=1_000_000_000).contains(&p.price_minor))
        .context("Нет такого блюда")?;
    ensure!(ps.next().is_none(), "Неоднозначный продукт");
    Ok((b, p))
}

fn sticker(p: &Product, pack: &crate::pack::Pack, t: SimTime) -> i64 {
    (p.price_minor as f64 * pack.inflation_at(t)).round() as i64
}
impl Request {
    fn price(&self, w: &World, pack: &crate::pack::Pack, t: SimTime) -> Result<()> {
        ensure!(pack.world.currency == "UAH", "Только UAH");
        if let Action::Stock {
            business,
            product,
            price_minor,
            ..
        } = self.action
        {
            let (_, p) = venue(w, business, product, t)?;
            ensure!(price_minor == sticker(p, pack, t), "Перепроверьте меню");
        }
        Ok(())
    }
}
impl Record {
    pub(crate) fn price(&self, w: &World, pack: &crate::pack::Pack, t: SimTime) -> Result<()> {
        self.request.price(w, pack, t)
    }
}

fn current(w: &World, lot: &Lot, t: SimTime) -> Result<()> {
    ensure!(t.0 < lot.closes, "Кухня закрыта");
    let (b, p) = venue(w, lot.business, lot.product, t)?;
    ensure!(
        (b.owner, &b.city, &b.district, p.price_minor)
            == (lot.owner, &lot.city, &lot.district, lot.base_minor),
        "Меню изменилось"
    );
    Ok(())
}

// R6 has shift lengths, not exact starting hours. As in the #143 trial,
// conservatively hold the whole interval, including waiting, until return.
fn free(w: &World, id: u32, t: SimTime, minutes: i64) -> Result<()> {
    let r = person(w, id, t)?;
    let day = t.0 - t.minute_of_day();
    let end = t.0 + minutes;
    let shift = day + 9 * 60;
    let work = r.occupation.as_ref().map_or_else(
        || {
            if (r.profession.is_some() || r.employer.is_some()) && t.weekday() < 5 {
                480
            } else {
                0
            }
        },
        |job| job.schedule.minutes(t),
    );
    let busy = work
        + if r.studying.is_some() && t.weekday() < 5 {
            150
        } else {
            0
        };
    let hits = |u: SimTime| (t.0..end).contains(&u.0);
    ensure!(
        minutes > 0
            && t.minute_of_day() >= 7 * 60
            && end <= day + 22 * 60
            && !(busy > 0 && shift < end && shift + busy > t.0)
            && !w.food.blocks(id, t)
            && w.food.native_until.get(&id).is_none_or(|u| *u <= t.0)
            && !w
                .paths
                .get(&id)
                .and_then(|p| p.booking.as_ref())
                .is_some_and(|b| b.when.0.saturating_add(90) > t.0 && b.when.0 < end)
            && t.next_periodic(weekly_phase(id), MIN_PER_WEEK).0 >= end
            && !r.wake_at.is_some_and(hits)
            && !w
                .agendas
                .get(&id)
                .is_some_and(|a| a.active.iter().any(|p| hits(p.due))),
        "Нет свободного времени"
    );
    Ok(())
}

impl Book {
    // The studio replaces, rather than appends to, the initial draft births.
    pub(crate) fn drop_draft(&mut self, births: usize) {
        self.revision = self.revision.saturating_sub(births as i64);
    }
    pub(crate) fn digest(&self, original: u64) -> u64 {
        if self.id.is_none() {
            original
        } else {
            crate::rng::mix(original, self.seal)
        }
    }
    pub(crate) fn blocks(&self, id: u32, t: SimTime) -> bool {
        self.busy_until.get(&id).is_some_and(|end| t.0 < *end)
    }
    pub(crate) fn resume(&self, id: u32, t: SimTime) -> SimTime {
        SimTime(self.busy_until.get(&id).copied().unwrap_or(t.0).max(t.0))
    }
    fn remaining(&self, lot: i64, t: SimTime) -> u8 {
        let l = &self.lots[&lot];
        if l.closes <= t.0 {
            return 0;
        }
        let used = l
            .allocations
            .iter()
            .map(|id| &self.orders[id])
            .filter(|o| o.paid.is_some() || o.held(t.0))
            .count();
        l.portions.saturating_sub(used.min(255) as u8)
    }
    // Hunger is a local, explanatory projection, not a second Body. A
    // successful stock meal counts too. Unknown at the start => hungry.
    fn hunger(&self, id: u32, t: SimTime) -> i64 {
        self.last_meal
            .get(&id)
            .filter(|at| **at <= t.0)
            .map_or(100, |at| t.0.saturating_sub(*at).clamp(0, 300) / 3)
    }
    fn start(&self, lot: &Lot, t: SimTime) -> i64 {
        self.kitchen
            .get(&lot.business)
            .copied()
            .unwrap_or(t.0)
            .max(t.0)
    }
    fn ready(&self, lot: &Lot, t: SimTime) -> i64 {
        let start = self.start(lot, t);
        let prep = if (720..840).contains(&SimTime(start).minute_of_day()) {
            20
        } else {
            12
        };
        start + prep
    }
    pub(crate) fn occupied(&mut self, id: u32, end: i64) {
        let until = self.native_until.entry(id).or_default();
        *until = (*until).max(end);
    }
    pub(crate) fn observe(&mut self, t: SimTime, ev: &Event) {
        self.revision += 1;
        if let Event::ActionResolved { id, actions, .. } = ev {
            let mut end = t.0;
            for a in actions {
                end = end.saturating_add(a.minutes.max(0));
                if let Primitive::Meet { who, .. } = a.primitive {
                    if a.ok && a.effects.iter().any(|(target, _)| *target == who) {
                        self.occupied(who, end);
                    }
                }
                if a.ok
                    && matches!(&a.primitive,Primitive::Buy{category,..}
                    if matches!(category.as_str(),"restaurant_meal"|"fast_food_meal"|"food_delivery"))
                {
                    let at = self.last_meal.entry(*id).or_default();
                    *at = (*at).max(end);
                }
            }
            if end > t.0 {
                self.occupied(*id, end);
            }
        }
    }
}

fn plan(w: &World, t: SimTime, q: &Request) -> Result<Receipt> {
    use Action::*;
    let book = &w.food;
    let id = q.actor;
    ensure!(
        valid_key(&q.world_id)
            && valid_key(&q.request_id)
            && w.seed == q.expected_seed
            && book.initial_seed.is_none_or(|seed| seed == w.seed)
            && book.id.as_ref().is_none_or(|key| key == &q.world_id)
            && !book.receipts.contains_key(&q.request_id),
        "Недоступный запрос"
    );
    ensure!(
        q.expected_revision == book.revision
            && q.expected_minute == t.0
            && (book.last..=SimTime::from_ymd(9999, 12, 30).0).contains(&t.0),
        "Обновите состояние мира"
    );
    ensure!(
        book.revision < MAX_REV
            && (book.receipts.len() < MAX_REQUESTS
                || matches!(q.action, Eat { .. } | Cancel { .. })),
        "Лимит эксперимента"
    );
    let actor = person(w, id, t)?;
    let seq = book.revision + 1;
    let mut e = Receipt {
        lot: seq,
        order_id: None,
        payment_ref: None,
        kitchen_start_minute: None,
        ready_minute: None,
        arrival_minute: None,
        charged_minor: 0,
        courier_minor: 0,
        cost_minutes: 1,
        courier_minutes: 0,
        cold: None,
    };
    match q.action {
        Stock {
            business,
            product,
            portions,
            price_minor,
        } => {
            let (b, _) = venue(w, business, product, t)?;
            ensure!(
                b.owner == id && actor.city == b.city,
                "Только владелец местной кухни"
            );
            ensure!(
                (540..CLOSE - 12).contains(&t.minute_of_day()),
                "Кухня закрыта"
            );
            ensure!(
                (1..=1_000_000_000).contains(&price_minor)
                    && (1..=8).contains(&portions)
                    && !book
                        .lots
                        .values()
                        .any(|l| l.business == business && l.product == product && l.closes > t.0),
                "Неверная или повторная партия"
            );
            e.cost_minutes = 5;
        }
        Order {
            lot,
            platform,
            method,
            total_minor,
        } => {
            let l = book.lots.get(&lot).context("Партия недоступна")?;
            current(w, l, t)?;
            ensure!(
                id != l.owner && actor.city == l.city,
                "Не местный покупатель"
            );
            ensure!(book.remaining(lot, t) > 0, "Порции закончились");
            ensure!(book.ready(l, t) < l.closes, "Кухня не успеет");
            ensure!(
                !book.orders.values().any(|o| o.buyer == id
                    && (o.held(t.0)
                        || (o.eaten.is_none()
                            && o.paid
                                .as_ref()
                                .is_some_and(|(_, p)| t.0 <= p.ready_minute.unwrap() + 180)))),
                "Уже есть заказ"
            );
            let order = self::Order::new(lot, id, platform, method, actor, t);
            ensure!(
                l.price_minor + order.fee(l) == total_minor,
                "Проверьте сумму"
            );
            ensure!(actor.cash_minor >= total_minor, "Недостаточно денег");
            e.lot = lot;
            e.order_id = Some(seq);
            e.cost_minutes = 2;
        }
        Invite { order, .. }
        | Volunteer { order }
        | Pickup { order }
        | Cancel { order }
        | Pay { order, .. }
        | Eat { order } => {
            let o = book
                .orders
                .get(&order)
                .filter(|o| match q.action {
                    Volunteer { .. } => o.invited == Some(id),
                    _ => o.buyer == id,
                })
                .context("Заказ недоступен")?;
            let l = &book.lots[&o.lot];
            e.lot = o.lot;
            e.order_id = Some(order);
            if !matches!(q.action, Eat { .. }) {
                ensure!(o.held(t.0), "Нет действующего резерва");
                if !matches!(q.action, Cancel { .. }) {
                    current(w, l, t)?;
                    let buyer = person(w, o.buyer, t)?;
                    ensure!(
                        buyer.city == l.city && buyer.district == o.home,
                        "Адрес изменён"
                    );
                }
            }
            match q.action {
                Invite { courier, .. } => {
                    ensure!(
                        o.method == Method::Delivery
                            && courier != id
                            && courier != l.owner
                            && o.courier.is_none()
                            && o.invited != Some(courier),
                        "Рейс недоступен"
                    );
                    let d = person(w, courier, t)?;
                    ensure!(
                        d.city == l.city && d.district == l.district,
                        "Рейс недоступен"
                    );
                }
                Volunteer { .. } => {
                    ensure!(
                        id != o.buyer
                            && id != l.owner
                            && actor.city == l.city
                            && actor.district == l.district
                            && o.method == Method::Delivery
                            && o.courier.is_none(),
                        "Рейс недоступен"
                    );
                    free(w, id, t, book.ready(l, t) - t.0 + 2 * o.leg(l) + 5)?;
                }
                Pickup { .. } => ensure!(o.method == Method::Delivery, "Уже самовывоз"),
                Cancel { .. } => {
                    e.cost_minutes = 0;
                    return Ok(e);
                }
                Pay {
                    total_minor,
                    ready_minute,
                    ..
                } => {
                    let ready = book.ready(l, t);
                    ensure!(
                        ready == ready_minute && ready < l.closes,
                        "Перепроверьте время кухни"
                    );
                    ensure!(
                        ready - t.0 <= o.platform.wait_limit(),
                        "Очередь слишком длинная"
                    );
                    let fee = o.fee(l);
                    ensure!(total_minor == l.price_minor + fee, "Перепроверьте цену");
                    ensure!(actor.cash_minor >= total_minor, "Недостаточно денег");
                    let b = &w.businesses[&l.business];
                    ensure!(
                        b.cash_minor.checked_add(l.price_minor).is_some()
                            && b.sales_month.checked_add(l.price_minor).is_some(),
                        "Предел выручки"
                    );
                    let leg = o.leg(l);
                    let arrival = if o.method == Method::Pickup {
                        ready + 2 * leg + 5
                    } else {
                        let driver = o
                            .courier
                            .context("Нет курьера. Выберите самовывоз или отмените заказ")?;
                        let d = person(w, driver, t)?;
                        ensure!(
                            d.city == l.city
                                && d.district == l.district
                                && d.cash_minor.checked_add(fee).is_some(),
                            "Курьер недоступен"
                        );
                        e.courier_minutes = ready + 2 * leg + 5 - t.0;
                        free(w, driver, t, e.courier_minutes)?;
                        ready + leg
                    };
                    free(w, id, t, arrival + 15 - t.0)?;
                    e.payment_ref = Some(seq);
                    e.kitchen_start_minute = Some(book.start(l, t));
                    e.ready_minute = Some(ready);
                    e.arrival_minute = Some(arrival);
                    e.cost_minutes = arrival - t.0;
                    e.charged_minor = total_minor;
                    e.courier_minor = fee;
                }
                Eat { .. } => {
                    let (_, p) = o.paid.as_ref().context("Не оплачено")?;
                    let ready = p.ready_minute.unwrap();
                    ensure!(
                        actor.city == l.city && actor.district == o.home,
                        "Адрес изменён"
                    );
                    ensure!(
                        o.eaten.is_none() && t.0 >= p.arrival_minute.unwrap() && t.0 <= ready + 180,
                        "Ещё в пути, уже выдано или истёк срок"
                    );
                    ensure!(book.hunger(id, t) >= 20, "Житель уже сыт");
                    e.payment_ref = p.payment_ref;
                    e.cold = Some(t.0 - ready >= 45);
                    e.cost_minutes = 15;
                }
                _ => unreachable!(),
            }
        }
    }
    free(w, id, t, e.cost_minutes)?;
    Ok(e)
}

impl Order {
    fn new(
        lot: i64,
        buyer: u32,
        platform: Platform,
        method: Method,
        r: &Resident,
        t: SimTime,
    ) -> Self {
        Self {
            lot,
            buyer,
            platform,
            method,
            home: r.district.clone(),
            created: t.0,
            invited: None,
            courier: None,
            cancelled: false,
            paid: None,
            eaten: None,
        }
    }
}

impl Record {
    pub(crate) fn check(&self, w: &World, t: SimTime, seq: i64) -> Result<()> {
        ensure!(
            self.payload_version == 1
                && seq == w.food.revision + 1
                && plan(w, t, &self.request)? == self.receipt,
            "Неверная квитанция кухни"
        );
        Ok(())
    }
    pub(crate) fn apply(&self, w: &mut World, t: SimTime) -> Vec<(u32, Delta)> {
        use Action::*;
        let seq = w.food.revision + 1;
        if self.check(w, t, seq).is_err() {
            return vec![];
        }
        let book = &mut w.food;
        let q = &self.request;
        let e = &self.receipt;
        let id = q.actor;
        let mut fx = vec![];
        if e.cost_minutes > 0 {
            book.busy_until.insert(id, t.0 + e.cost_minutes);
        }
        match q.action {
            Stock {
                business,
                product,
                portions,
                price_minor,
            } => {
                let b = &w.businesses[&business];
                let p = b.products.iter().find(|p| p.id == product).unwrap();
                book.lots.insert(
                    seq,
                    Lot {
                        business,
                        owner: id,
                        product,
                        portions,
                        base_minor: p.price_minor,
                        price_minor,
                        allocations: vec![],
                        closes: t.0 - t.minute_of_day() + CLOSE,
                        city: b.city.clone(),
                        district: b.district.clone(),
                    },
                );
            }
            Order {
                lot,
                platform,
                method,
                ..
            } => {
                book.lots.get_mut(&lot).unwrap().allocations.push(seq);
                book.orders.insert(
                    seq,
                    self::Order::new(lot, id, platform, method, &w.residents[&id], t),
                );
            }
            Invite { order, courier } => {
                book.orders.get_mut(&order).unwrap().invited = Some(courier)
            }
            Volunteer { order } => book.orders.get_mut(&order).unwrap().courier = Some(id),
            Pickup { order } => {
                let o = book.orders.get_mut(&order).unwrap();
                o.method = Method::Pickup;
                o.invited = None;
                o.courier = None;
            }
            Cancel { order } => book.orders.get_mut(&order).unwrap().cancelled = true,
            Pay { order, .. } => {
                let o = book.orders.get_mut(&order).unwrap();
                let lot = &book.lots[&o.lot];
                o.paid = Some((t.0, e.clone()));
                book.kitchen.insert(lot.business, e.ready_minute.unwrap());
                fx.push((
                    id,
                    Delta::Cash {
                        amount: -e.charged_minor,
                    },
                ));
                fx.push((
                    id,
                    Delta::Sale {
                        business: lot.business,
                        amount_minor: lot.price_minor,
                    },
                ));
                if let Some(driver) = o.courier {
                    book.busy_until.insert(driver, t.0 + e.courier_minutes);
                    fx.push((
                        driver,
                        Delta::Cash {
                            amount: e.courier_minor,
                        },
                    ));
                }
            }
            Eat { order } => {
                book.orders.get_mut(&order).unwrap().eaten = Some(seq);
                book.last_meal.insert(id, t.0);
                let cold = e.cold.unwrap();
                fx.push((
                    id,
                    Delta::Stat {
                        stat: Stat::Energy,
                        d: if cold { 3. } else { 5. },
                    },
                ));
                fx.push((
                    id,
                    Delta::Stat {
                        stat: Stat::Mood,
                        d: if cold { -2. } else { 4. },
                    },
                ));
                fx.push((
                    id,
                    Delta::Remember {
                        text: format!(
                            "{}: заказ №{} · {}",
                            t,
                            order,
                            if cold {
                                "блюдо остыло"
                            } else {
                                "горячий обед"
                            }
                        ),
                    },
                ));
            }
        }
        book.initial_seed.get_or_insert(w.seed);
        book.id.get_or_insert_with(|| q.world_id.clone());
        book.last = t.0;
        book.seal = book.chain(self);
        book.receipts.insert(q.request_id.clone(), self.clone());
        fx
    }
}

#[cfg(test)]
#[path = "../../../lab/internet-2027/159-food/tests.rs"]
mod tests;
