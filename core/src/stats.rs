//! Statistics of the world: net worth, Forbes-style rankings by many criteria, and aggregates.
//! Everything here is a pure read of the world state; nothing is written to the log.

use crate::model::Marital;
use crate::pack::Pack;
use crate::time::SimTime;
use crate::world::{Business, Resident, World};
use serde_json::{Value, json};
use std::collections::BTreeMap;

/// A flat in Kyiv in 2019 cost about 1.2 million hryvnias; scaled by the district's price index.
/// An estimate, not a measured value.
const HOME_BASE_UAH: f64 = 1_200_000.0;

#[derive(Clone, Debug, Default)]
pub struct NetWorth {
    pub cash_uah: f64,
    pub own_businesses_uah: f64,
    pub stakes_uah: f64,
    pub home_uah: f64,
    pub total_uah: f64,
}

/// What a business would sell for: its cash, two years of profit and some of a year's sales.
pub fn valuation_uah(b: &Business) -> f64 {
    if !b.open {
        return 0.0;
    }
    let profit = (b.profit_last as f64 / 100.0).max(0.0);
    let revenue = b.revenue_last as f64 / 100.0;
    (b.cash_minor as f64 / 100.0).max(0.0) + 24.0 * profit + 1.5 * revenue
}

pub fn net_worth(world: &World, pack: &Pack, r: &Resident) -> NetWorth {
    let cash = r.cash_minor as f64 / 100.0;
    let mut own = 0.0;
    let mut stakes = 0.0;
    for b in world.businesses.values().filter(|b| b.open) {
        if b.owner == r.id {
            own += valuation_uah(b) * b.owner_share() as f64;
        }
        if let Some(s) = b.stakes.get(&r.id) {
            stakes += valuation_uah(b) * *s as f64;
        }
    }
    let home = if r.owns_home {
        match pack.item_or_standard("apartment_buy_1br", crate::model::Tier::Standard) {
            Some(it) => pack.expected_minor(it, &r.district, world.now) / 100.0,
            None => {
                let idx = pack.district(&r.district).map(|d| d.price_index).unwrap_or(1.0);
                HOME_BASE_UAH * idx * world.price_level.max(1.0)
            }
        }
    } else {
        0.0
    };
    let deposit = r.deposit_minor as f64 / 100.0;
    let debt: f64 = r.loans.iter().map(|l| l.principal_minor as f64 / 100.0).sum();
    NetWorth { cash_uah: cash + deposit, own_businesses_uah: own, stakes_uah: stakes, home_uah: home, total_uah: cash + deposit + own + stakes + home - debt }
}

/// Hryvnias per US dollar around a date (the nearest year in the pack's table).
pub fn usd_rate(pack: &Pack, t: SimTime) -> f64 {
    let year = t.ymd().0;
    pack.migration
        .fx
        .iter()
        .filter(|f| f.currency == "USD")
        .min_by_key(|f| (f.year - year).abs())
        .map(|f| f.uah_per_unit)
        .unwrap_or(27.0)
}

fn round2(x: f64) -> f64 {
    (x * 100.0).round() / 100.0
}

struct Row {
    id: u32,
    name: String,
    value: f64,
    detail: String,
}

fn rank(rows: Vec<Row>, limit: usize, id: &str, title: &str, unit: &str, note: &str) -> Value {
    let mut rows = rows;
    rows.sort_by(|a, b| b.value.partial_cmp(&a.value).unwrap_or(std::cmp::Ordering::Equal).then(a.id.cmp(&b.id)));
    rows.truncate(limit);
    json!({
        "id": id, "title": title, "unit": unit, "note": note,
        "rows": rows.iter().enumerate().map(|(i, r)| json!({"place": i + 1, "id": r.id, "name": r.name, "value": round2(r.value), "detail": r.detail})).collect::<Vec<_>>(),
    })
}

fn city_name(pack: &Pack, id: &str) -> String {
    pack.city(id).map(|c| c.name.clone()).unwrap_or_else(|| id.to_string())
}

fn money(uah: f64, usd: f64) -> String {
    format!("{:.0} грн (≈{:.0} $)", uah, uah / usd)
}

pub fn rankings(world: &World, pack: &Pack, limit: usize) -> Value {
    let now = world.now;
    let usd = usd_rate(pack, now);
    let alive: Vec<&Resident> = world.residents.values().filter(|r| r.alive).collect();
    let nw: BTreeMap<u32, NetWorth> = alive.iter().map(|r| (r.id, net_worth(world, pack, r))).collect();
    let name = |r: &Resident| r.name.clone();
    let mut lists: Vec<Value> = vec![];

    let mk = |f: &dyn Fn(&Resident) -> (f64, String)| -> Vec<Row> { alive.iter().map(|r| { let (value, detail) = f(r); Row { id: r.id, name: name(r), value, detail } }).collect() };

    lists.push(rank(mk(&|r| { let n = &nw[&r.id]; (n.total_uah, format!("{} · наличные {:.0} · бизнес {:.0} · доли {:.0} · жильё {:.0}", money(n.total_uah, usd), n.cash_uah, n.own_businesses_uah, n.stakes_uah, n.home_uah)) }), limit, "net_worth", "Самые богатые (чистый капитал)", "грн", "Деньги + доля в бизнесах по оценке + доли инвестора + жильё (оценка)."));
    lists.push(rank(mk(&|r| (r.cash_minor as f64 / 100.0, format!("{}", money(r.cash_minor as f64 / 100.0, usd)))), limit, "cash", "Больше всего наличных", "грн", ""));
    lists.push(rank(mk(&|r| { let l = &r.life; let t = (l.earned_wages + l.earned_dividends + l.earned_creator + l.earned_business_payout) as f64 / 100.0; (t, format!("зарплата {:.0} · дивиденды {:.0} · спонсоры {:.0}", l.earned_wages as f64 / 100.0, l.earned_dividends as f64 / 100.0, l.earned_creator as f64 / 100.0)) }), limit, "income_total", "Заработали за всё время", "грн", ""));
    lists.push(rank(mk(&|r| { let l = &r.life; let t = (l.spent_living + l.spent_consumption) as f64 / 100.0; (t, format!("жильё и еда {:.0} · покупки {:.0}", l.spent_living as f64 / 100.0, l.spent_consumption as f64 / 100.0)) }), limit, "spent_total", "Потратили за всё время", "грн", ""));
    lists.push(rank(mk(&|r| (r.wage_minor as f64 / 100.0, r.profession.clone().unwrap_or_else(|| "без работы".into()))), limit, "wage", "Самая высокая зарплата сейчас", "грн/мес", "В ценах базового года."));
    lists.push(rank(mk(&|r| ((-(r.cash_minor as f64) / 100.0).max(0.0), format!("долг {}", money((-(r.cash_minor as f64) / 100.0).max(0.0), usd)))).into_iter().filter(|x| x.value > 0.0).collect::<Vec<_>>(), limit, "debt", "Самые большие долги", "грн", ""));
    lists.push(rank(mk(&|r| (r.followers as f64, format!("пик {} · постов {}", r.life.peak_followers, r.life.posts))), limit, "followers", "Самая большая аудитория", "подписчиков", ""));
    lists.push(rank(mk(&|r| (r.life.likes_received as f64, format!("комментариев {}", r.life.comments_received))), limit, "likes", "Больше всего лайков", "лайков", ""));
    lists.push(rank(mk(&|r| (r.life.posts as f64, String::new())), limit, "posts", "Самые активные блогеры", "постов", ""));
    lists.push(rank(mk(&|r| (r.life.messages_sent as f64, format!("получил {}", r.life.messages_received))), limit, "messages", "Самые разговорчивые", "сообщений", ""));
    // Popularity: how many others hold a warm relation towards this person.
    let mut fans: BTreeMap<u32, u32> = BTreeMap::new();
    for o in &alive {
        for (to, c) in &o.relations {
            if *c > 0.3 {
                *fans.entry(*to).or_default() += 1;
            }
        }
    }
    lists.push(rank(mk(&|r| (fans.get(&r.id).copied().unwrap_or(0) as f64, format!("друзей у него: {}", r.relations.values().filter(|c| **c > 0.3).count()))), limit, "popular", "Самые любимые (тёплые отношения у других)", "человек", ""));
    lists.push(rank(mk(&|r| (r.relations.values().filter(|c| **c > 0.3).count() as f64, String::new())), limit, "friends", "Больше всего друзей", "человек", ""));
    lists.push(rank(mk(&|r| (r.life.trips as f64, format!("переездов {}", r.life.moves))), limit, "trips", "Больше всех путешествовали", "поездок", ""));
    lists.push(rank(mk(&|r| (r.languages.values().filter(|v| **v >= 0.5).count() as f64, r.languages.iter().filter(|(_, v)| **v >= 0.3).map(|(l, v)| format!("{l} {:.0}%", v * 100.0)).collect::<Vec<_>>().join(", "))), limit, "polyglots", "Полиглоты", "языков", "Языки на уровне 50% и выше."));
    lists.push(rank(mk(&|r| (r.skill as f64, r.profession.clone().unwrap_or_default())), limit, "skill", "Самые опытные", "навык 0–100", ""));
    lists.push(rank(mk(&|r| (r.body.health as f64, String::new())), limit, "health", "Самые здоровые", "здоровье 0–100", ""));
    lists.push(rank(mk(&|r| (r.body.fitness as f64, String::new())), limit, "fitness", "Самые спортивные", "форма 0–100", ""));
    lists.push(rank(mk(&|r| (r.body.appearance as f64, String::new())), limit, "appearance", "Самые привлекательные", "внешность 0–100", ""));
    lists.push(rank(mk(&|r| (r.body.mood as f64, String::new())), limit, "mood_top", "Самые счастливые", "настроение 0–100", ""));
    lists.push(rank(mk(&|r| (100.0 - r.body.mood as f64, String::new())), limit, "mood_low", "Самые несчастные", "хандра 0–100", ""));
    lists.push(rank(mk(&|r| (r.age(now) as f64, String::new())), limit, "oldest", "Самые старшие", "лет", ""));
    lists.push(rank(mk(&|r| (-(r.age(now) as f64), format!("{} лет", r.age(now)))), limit, "youngest", "Самые младшие", "", ""));
    lists.push(rank(mk(&|r| (r.life.businesses_founded as f64, format!("открытых сейчас {}", world.businesses.values().filter(|b| b.open && b.owner == r.id).count()))), limit, "founders", "Серийные предприниматели", "бизнесов", ""));
    lists.push(rank(mk(&|r| { let staff: usize = world.businesses.values().filter(|b| b.open && b.owner == r.id).map(|b| b.employees.len()).sum(); (staff as f64, String::new()) }), limit, "job_creators", "Создатели рабочих мест", "сотрудников", ""));
    lists.push(rank(mk(&|r| { let n: f64 = world.businesses.values().filter(|b| b.open).filter_map(|b| b.stakes.get(&r.id).map(|s| valuation_uah(b) * *s as f64)).sum(); (n, format!("в {} компаниях", world.businesses.values().filter(|b| b.open && b.stakes.contains_key(&r.id)).count())) }), limit, "investors", "Крупнейшие инвесторы (стоимость долей)", "грн", ""));
    lists.push(rank(mk(&|r| (r.degree_level as f64 * 10.0 + r.skill as f64 / 10.0, format!("{}{}", crate::education::level_ru(r.degree_level), r.studying.as_ref().map(|x| format!(" · учится: {}", x.program)).unwrap_or_default()))), limit, "education", "Самые образованные", "уровень", "Диплом и навык."));
    lists.push(rank(mk(&|r| (r.deposit_minor as f64 / 100.0, format!("кредитов: {} · рейтинг {:.0}", r.loans.len(), r.credit))), limit, "deposits", "Самые крупные вклады", "грн", ""));
    lists.push(rank(mk(&|r| (r.loans.iter().map(|l| l.principal_minor as f64 / 100.0).sum::<f64>(), format!("кредитов: {} · дефолтов {}", r.loans.len(), r.life.defaults))).into_iter().filter(|x| x.value > 0.0).collect::<Vec<_>>(), limit, "loans", "Самые большие кредиты", "грн", ""));
    lists.push(rank(mk(&|r| (r.record.len() as f64, r.record.iter().map(|o| crate::law::ru(&o.kind).to_string()).collect::<Vec<_>>().join(", "))).into_iter().filter(|x| x.value > 0.0).collect::<Vec<_>>(), limit, "offenders", "Судимости", "приговоров", ""));
    lists.push(rank(mk(&|r| (r.works.iter().map(|w| w.income_minor as f64 / 100.0).sum::<f64>(), r.works.iter().filter(|w| w.published.is_some()).map(|w| format!("«{}»", w.title)).collect::<Vec<_>>().join(", "))).into_iter().filter(|x| x.value > 0.0).collect::<Vec<_>>(), limit, "creators", "Самые успешные авторы", "грн", "Доходы от книг, музыки, игр, фильмов."));
    lists.push(rank(mk(&|r| (r.conditions.iter().map(|c| c.severity as f64).sum::<f64>(), r.conditions.iter().map(|c| crate::health::kind(&c.kind).map(|k| k.ru.to_string()).unwrap_or_default()).collect::<Vec<_>>().join(", "))).into_iter().filter(|x| x.value > 0.0).collect::<Vec<_>>(), limit, "sick", "Самые больные", "тяжесть", "Сумма тяжести болезней."));
    lists.push(rank(mk(&|r| (r.children.len() as f64, r.children.iter().filter_map(|k| world.residents.get(k)).map(|k| k.name.clone()).collect::<Vec<_>>().join(", "))), limit, "children", "Самые большие семьи", "детей", ""));
    lists.push(rank(mk(&|r| (r.life.cases_approved as f64, format!("отказов {}", r.life.cases_refused))), limit, "paperwork", "Победители бюрократии", "одобрений", "Визы, ВНЖ, гражданство."));
    for (key, title, f) in [
        ("openness", "Самые открытые новому", (|r: &Resident| r.traits.openness) as fn(&Resident) -> f32),
        ("conscientiousness", "Самые организованные", |r| r.traits.conscientiousness),
        ("extraversion", "Самые общительные по характеру", |r| r.traits.extraversion),
        ("agreeableness", "Самые доброжелательные", |r| r.traits.agreeableness),
        ("neuroticism", "Самые тревожные", |r| r.traits.neuroticism),
    ] {
        lists.push(rank(mk(&|r| (f(r) as f64, String::new())), limit, key, title, "0–1", "Черта характера (Big Five)."));
    }

    // Love life: adults only; closeness and counts are computed by the world, never described.
    let adults: Vec<&Resident> = alive.iter().copied().filter(|r| r.age(now) >= 18).collect();
    let months_seen = ((now.0 - world.start.0) as f64 / (30.44 * 1440.0)).max(1.0);
    let days_since = |r: &Resident| ((now.0 - r.life.last_intimacy.unwrap_or(world.start).0) / 1440).max(0) as f64;
    let arow = |f: &dyn Fn(&Resident) -> (f64, String)| -> Vec<Row> { adults.iter().map(|r| { let (value, detail) = f(r); Row { id: r.id, name: r.name.clone(), value, detail } }).collect() };
    let partner_name = |r: &Resident| r.partner.and_then(|p| world.residents.get(&p)).map(|p| p.name.clone()).unwrap_or_else(|| "—".into());
    let mut love: Vec<Value> = vec![];
    love.push(rank(arow(&|r| (days_since(r) + (100.0 - r.body.mood as f64) / 1000.0, match r.life.last_intimacy { Some(t) => format!("{} · последний раз {}", r.marital.ru(), t.date_string()), None => format!("{} · за время наблюдения ни разу", r.marital.ru()) })), limit, "love_dry", "Дольше всех без близости", "дней", "С начала наблюдения или с последнего раза."));
    love.push(rank(arow(&|r| (r.life.intimate_times as f64, format!("{} · партнёр: {}", r.marital.ru(), partner_name(r)))), limit, "love_total", "Самая насыщенная личная жизнь", "раз", "Сколько раз за всё время."));
    love.push(rank(arow(&|r| (r.life.intimate_times as f64 / months_seen, r.marital.ru().to_string())), limit, "love_rate", "Чаще всего в месяц", "раз/мес", ""));
    love.push(rank(arow(&|r| (r.partner_since.map(|s| ((now.0 - s.0) / 1440) as f64).unwrap_or(0.0), format!("{} с {}", r.marital.ru(), partner_name(r)))).into_iter().filter(|x| x.value > 0.0).collect(), limit, "love_longest", "Самые долгие отношения", "дней", ""));
    love.push(rank(arow(&|r| (r.life.partners_total as f64, format!("браков {} · расставаний {}", r.life.marriages, r.life.breakups))), limit, "love_partners", "Больше всего партнёров", "человек", ""));
    love.push(rank(arow(&|r| (r.life.breakups as f64, String::new())), limit, "love_breakups", "Больше всего расставаний", "раз", ""));
    let mut couples: Vec<Row> = vec![];
    for r in adults.iter().filter(|r| r.partner.is_some_and(|p| p > r.id)) {
        if let Some(p) = r.partner.and_then(|p| world.residents.get(&p)).filter(|p| p.alive) {
            let close = (r.relations.get(&p.id).copied().unwrap_or(0.0) + p.relations.get(&r.id).copied().unwrap_or(0.0)) as f64 / 2.0 * 100.0;
            couples.push(Row { id: r.id, name: format!("{} + {}", r.name, p.name), value: close, detail: format!("{} · {} дней вместе", r.marital.ru(), r.partner_since.map(|s| (now.0 - s.0) / 1440).unwrap_or(0)) });
        }
    }
    love.push(rank(couples, limit, "love_couples", "Самые близкие пары", "близость", "Средняя близость партнёров, 0–100."));
    let mut lonely: Vec<Row> = adults.iter().filter(|r| !r.marital.paired()).map(|r| Row { id: r.id, name: r.name.clone(), value: 100.0 - r.body.mood as f64, detail: format!("{} · настроение {:.0}", r.marital.ru(), r.body.mood) }).collect();
    lonely.sort_by(|a, b| b.value.partial_cmp(&a.value).unwrap());
    love.push(rank(lonely, limit, "love_lonely", "Самые одинокие и несчастные", "хандра", "Не в отношениях, с самым плохим настроением."));

    let businesses: Vec<&Business> = world.businesses.values().filter(|b| b.open).collect();
    let owner = |b: &Business| world.residents.get(&b.owner).map(|r| r.name.clone()).unwrap_or_default();
    let brow = |f: &dyn Fn(&Business) -> f64| -> Vec<Row> { businesses.iter().map(|b| Row { id: b.id, name: b.name.clone(), value: f(b), detail: format!("{} · владелец {} · {}", b.archetype, owner(b), city_name(pack, &b.city)) }).collect() };
    let mut biz: Vec<Value> = vec![];
    biz.push(rank(brow(&|b| valuation_uah(b)), limit, "b_value", "Самые дорогие компании", "грн", "Оценка: касса + 2 года прибыли + 1,5 месячной выручки."));
    biz.push(rank(brow(&|b| b.revenue_last as f64 / 100.0), limit, "b_revenue", "Самая большая выручка (месяц)", "грн", ""));
    biz.push(rank(brow(&|b| b.profit_last as f64 / 100.0), limit, "b_profit", "Самая большая прибыль (месяц)", "грн", ""));
    biz.push(rank(brow(&|b| b.employees.len() as f64), limit, "b_staff", "Крупнейшие работодатели", "сотрудников", ""));
    biz.push(rank(brow(&|b| b.reputation as f64), limit, "b_rep", "Лучшая репутация", "0–100", ""));
    biz.push(rank(brow(&|b| b.months_open(now)), limit, "b_age", "Самые старые", "мес.", ""));

    json!({"residents": lists, "love": love, "businesses": biz, "usd_rate": usd, "date": now.date_string()})
}

fn gini(sorted: &[f64]) -> f64 {
    let n = sorted.len() as f64;
    let sum: f64 = sorted.iter().sum();
    if n < 2.0 || sum <= 0.0 {
        return 0.0;
    }
    let mut acc = 0.0;
    for (i, v) in sorted.iter().enumerate() {
        acc += (2.0 * (i as f64 + 1.0) - n - 1.0) * v;
    }
    acc / (n * sum)
}

fn percentile(sorted: &[f64], p: f64) -> f64 {
    if sorted.is_empty() {
        return 0.0;
    }
    sorted[((sorted.len() - 1) as f64 * p).round() as usize]
}

fn counts<K: Ord + Clone>(it: impl Iterator<Item = K>) -> BTreeMap<K, u32> {
    let mut m = BTreeMap::new();
    for k in it {
        *m.entry(k).or_insert(0) += 1;
    }
    m
}

pub fn aggregates(world: &World, pack: &Pack) -> Value {
    let now = world.now;
    let usd = usd_rate(pack, now);
    let alive: Vec<&Resident> = world.residents.values().filter(|r| r.alive).collect();
    let dead = world.residents.len() - alive.len();
    let by_city = counts(alive.iter().map(|r| city_name(pack, &r.city)));
    let by_country = counts(alive.iter().map(|r| pack.country_of_city(&r.city).to_string()));
    let by_citizenship = counts(alive.iter().map(|r| r.citizenship.clone()));
    let band = |a: u32| match a { 0..=17 => "0–17", 18..=29 => "18–29", 30..=44 => "30–44", 45..=59 => "45–59", 60..=74 => "60–74", _ => "75+" };
    let by_age = counts(alive.iter().map(|r| band(r.age(now))));
    let by_sex = counts(alive.iter().map(|r| format!("{:?}", r.sex)));
    let by_district = counts(alive.iter().map(|r| r.district.clone()));

    let mut worth: Vec<f64> = alive.iter().map(|r| net_worth(world, pack, r).total_uah).collect();
    worth.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let total: f64 = worth.iter().sum();
    let top = |k: usize| worth.iter().rev().take(k).sum::<f64>();
    let n = alive.len().max(1);
    let decile = (n / 10).max(1);

    let workers: Vec<&&Resident> = alive.iter().filter(|r| (18..=64).contains(&r.age(now))).collect();
    let jobless = workers.iter().filter(|r| r.profession.is_none() && r.employer.is_none()).count();

    let open: Vec<&Business> = world.businesses.values().filter(|b| b.open).collect();
    let closed = world.businesses.len() - open.len();
    let by_arch = counts(open.iter().map(|b| b.archetype.clone()));
    let staff: usize = open.iter().map(|b| b.employees.len()).sum();
    let biz_value: f64 = open.iter().map(|b| valuation_uah(b)).sum();

    let abroad = alive.iter().filter(|r| r.city != r.home_city).count();
    let with_permit = alive.iter().filter(|r| r.permit.is_some()).count();
    let foreigners = alive.iter().filter(|r| r.citizenship != "UA").count();
    let speakers = {
        let mut m: BTreeMap<String, u32> = BTreeMap::new();
        for r in &alive {
            for (l, v) in &r.languages {
                if *v >= 0.5 {
                    *m.entry(l.clone()).or_default() += 1;
                }
            }
        }
        m
    };
    let avg = |f: &dyn Fn(&Resident) -> f64| alive.iter().map(|r| f(r)).sum::<f64>() / n as f64;
    let incomes: Vec<f64> = { let mut v: Vec<f64> = alive.iter().map(|r| r.wage_minor as f64 / 100.0).collect(); v.sort_by(|a, b| a.partial_cmp(b).unwrap()); v };

    json!({
        "date": now.date_string(),
        "usd_rate": usd,
        "population": {"alive": alive.len(), "dead": dead, "by_city": by_city, "by_country": by_country, "by_citizenship": by_citizenship, "by_age": by_age, "by_sex": by_sex, "by_district": by_district, "mean_age": round2(avg(&|r| r.age(now) as f64))},
        "wealth": {
            "total_uah": round2(total), "mean_uah": round2(total / n as f64), "median_uah": round2(percentile(&worth, 0.5)),
            "p10_uah": round2(percentile(&worth, 0.1)), "p90_uah": round2(percentile(&worth, 0.9)),
            "gini": round2(gini(&worth)), "top1_share": round2(top(1) / total.max(1.0)), "top10pct_share": round2(top(decile) / total.max(1.0)),
            "in_debt": alive.iter().filter(|r| r.cash_minor < 0).count(),
        },
        "income": {"median_wage_uah": round2(percentile(&incomes, 0.5)), "p90_wage_uah": round2(percentile(&incomes, 0.9)), "jobless_share": round2(jobless as f64 / workers.len().max(1) as f64), "workers": workers.len()},
        "business": {"open": open.len(), "closed": closed, "staff": staff, "total_value_uah": round2(biz_value), "by_archetype": by_arch},
        "migration": {"abroad": abroad, "with_permit": with_permit, "foreign_citizens": foreigners, "trips_total": alive.iter().map(|r| r.life.trips as u64).sum::<u64>(), "moves_total": alive.iter().map(|r| r.life.moves as u64).sum::<u64>(), "deportations": alive.iter().map(|r| r.life.deportations as u64).sum::<u64>()},
        "social": {"followers_total": alive.iter().map(|r| r.followers as u64).sum::<u64>(), "posts_total": alive.iter().map(|r| r.life.posts as u64).sum::<u64>(), "messages_total": alive.iter().map(|r| r.life.messages_sent as u64).sum::<u64>(), "likes_total": alive.iter().map(|r| r.life.likes_received).sum::<u64>()},
        "wellbeing": {"mood": round2(avg(&|r| r.body.mood as f64)), "health": round2(avg(&|r| r.body.health as f64)), "fitness": round2(avg(&|r| r.body.fitness as f64)), "energy": round2(avg(&|r| r.body.energy as f64))},
        "languages": speakers,
        "love": {
            "single": alive.iter().filter(|r| r.age(now) >= 18 && matches!(r.marital, Marital::Single)).count(),
            "dating": alive.iter().filter(|r| r.marital == Marital::Dating).count(),
            "married": alive.iter().filter(|r| r.marital == Marital::Married).count(),
            "divorced": alive.iter().filter(|r| r.marital == Marital::Divorced).count(),
            "widowed": alive.iter().filter(|r| r.marital == Marital::Widowed).count(),
            "couples": alive.iter().filter(|r| r.partner.is_some()).count() / 2,
            "intimacy_total": alive.iter().map(|r| r.life.intimate_times as u64).sum::<u64>() / 2,
            "breakups_total": alive.iter().map(|r| r.life.breakups as u64).sum::<u64>() / 2,
            "children": alive.iter().filter(|r| r.age(now) < 18).count(),
            "expecting": alive.iter().filter(|r| r.pregnant.is_some()).count(),
            "marriages_total": alive.iter().map(|r| r.life.marriages as u64).sum::<u64>() / 2,
        },
    })
}
