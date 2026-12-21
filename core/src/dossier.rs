//! A full file on one person: everything the world knows about them, in numbers and in words.

use crate::events::Event;
use crate::model::*;
use crate::pack::Pack;
use crate::stats::{net_worth, usd_rate, valuation_uah};
use crate::time::SimTime;
use crate::world::{Resident, World};
use serde_json::{Value, json};

fn tier_ru(t: Tier) -> &'static str {
    match t {
        Tier::Budget => "экономный",
        Tier::Standard => "обычный",
        Tier::Premium => "достаточный и выше",
    }
}

fn level(x: f32, words: [&str; 3]) -> &str {
    if x < 0.35 { words[0] } else if x < 0.65 { words[1] } else { words[2] }
}

fn years_word(n: u32) -> String {
    let w = if n % 100 / 10 == 1 { "лет" } else { match n % 10 { 1 => "год", 2..=4 => "года", _ => "лет" } };
    format!("{n} {w}")
}

fn city(pack: &Pack, id: &str) -> String {
    pack.city(id).map(|c| c.name.clone()).unwrap_or_else(|| id.to_string())
}

fn lang_name(code: &str) -> &str {
    match code { "uk" => "украинский", "ru" => "русский", "en" => "английский", "de" => "немецкий", "pl" => "польский", "cs" => "чешский", "fr" => "французский", "es" => "испанский", "tr" => "турецкий", "ka" => "грузинский", "it" => "итальянский", "ja" => "японский", other => other }
}

/// A short life story written from the facts, in Russian.
pub fn biography(world: &World, pack: &Pack, r: &Resident) -> String {
    let now = world.now;
    let usd = usd_rate(pack, now);
    let nw = net_worth(world, pack, r);
    let he = r.sex == Sex::Male;
    let (verb_live, verb_work) = if he { ("живёт", "работает") } else { ("живёт", "работает") };
    let mut p: Vec<String> = vec![];
    let age = r.age(now);
    let mut first = format!("{}, {}. {} {} в городе {} ({}).", r.name, years_word(age), if he { "Мужчина" } else { "Женщина" }, verb_live, city(pack, &r.city), r.district);
    if !r.alive {
        first = format!("{}, прожил{} {}. Умер{} {}.", r.name, if he { "" } else { "а" }, years_word(age), if he { "" } else { "а" }, r.died.map(|d| d.date_string()).unwrap_or_default());
    }
    p.push(first);
    let t = &r.traits;
    p.push(format!(
        "Характер: {}, {}, {}, {}, {}.",
        level(t.openness, ["консервативный", "уравновешенный в отношении нового", "любопытный и открытый новому"]),
        level(t.conscientiousness, ["непоседливый и нерегулярный", "в меру организованный", "дисциплинированный"]),
        level(t.extraversion, ["замкнутый", "общительный в меру", "душа компании"]),
        level(t.agreeableness, ["жёсткий в общении", "ровный в общении", "мягкий и доброжелательный"]),
        level(t.neuroticism, ["спокойный", "иногда тревожный", "тревожный"]),
    ));
    let work = match (&r.profession, r.employer.and_then(|b| world.businesses.get(&b))) {
        (_, Some(b)) => format!("{} в компании «{}» ({:.0} грн в месяц в ценах 2019 года).", verb_work, b.name, r.wage_minor as f64 / 100.0),
        (Some(pr), None) => format!("{} как {} ({:.0} грн в месяц в ценах 2019 года).", verb_work, pack.profession(pr).map(|x| x.title.clone()).unwrap_or_else(|| pr.clone()).to_lowercase(), r.wage_minor as f64 / 100.0),
        (None, None) => "Сейчас без работы.".to_string(),
    };
    p.push(work);
    let own: Vec<String> = world.businesses.values().filter(|b| b.open && b.owner == r.id).map(|b| format!("«{}» (оценка {:.0} грн)", b.name, valuation_uah(b))).collect();
    if !own.is_empty() {
        p.push(format!("Владеет бизнесом: {}.", own.join(", ")));
    }
    let inv: Vec<String> = world.businesses.values().filter(|b| b.open && b.stakes.contains_key(&r.id)).map(|b| format!("«{}» ({:.0}%)", b.name, b.stakes[&r.id] * 100.0)).collect();
    if !inv.is_empty() {
        p.push(format!("Инвестирует в: {}.", inv.join(", ")));
    }
    p.push(format!(
        "Состояние — {:.0} грн (≈{:.0} $){}. Образ жизни {}.",
        nw.total_uah, nw.total_uah / usd,
        if r.cash_minor < 0 { ", при этом в долгах" } else { "" },
        tier_ru(r.lifestyle)
    ));
    if r.followers > 0 {
        p.push(format!("В соцсети {} подписчиков, написано {} постов, получено {} лайков.", r.followers, r.life.posts, r.life.likes_received));
    }
    if r.city != r.home_city || r.citizenship != "UA" {
        let cz = pack.country(&r.citizenship).map(|c| c.name.clone()).unwrap_or_else(|| r.citizenship.clone());
        p.push(format!("Гражданство: {cz}.{}", match &r.permit { Some(pm) => format!(" Вид на жительство: {} до {}.", pack.country(&pm.country).map(|c| c.name.clone()).unwrap_or_else(|| pm.country.clone()), pm.until.date_string()), None => String::new() }));
    }
    if r.life.trips + r.life.moves > 0 {
        p.push(format!("За жизнь в симуляции съездил{} в {} поездок и переезжал{} {} раз.", if he { "" } else { "а" }, r.life.trips, if he { "" } else { "а" }, r.life.moves));
    }
    if let Some(m) = r.diary.last() {
        p.push(format!("Последняя запись в дневнике: {m}"));
    }
    p.join(" ")
}

fn timeline_entry(pack: &Pack, t: SimTime, ev: &Event, who: ResidentId) -> Option<Value> {
    let (icon, text) = match ev {
        Event::Born { .. } => ("🎂", "Появился в мире".to_string()),
        // A placeholder in a named resident's timeline would still identify a participant.
        Event::ActionResolved { actions, .. } if crate::society::institutions::internal_receipt(actions) => return None,
        Event::ActionResolved { intent, actions, .. } => {
            let ok = actions.iter().any(|a| a.ok);
            let notes: Vec<&str> = actions.iter().filter(|a| !a.note.is_empty()).map(|a| a.note.as_str()).collect();
            let boring = actions.iter().all(|a| matches!(a.primitive, Primitive::Noop | Primitive::SpendTime { .. } | Primitive::Move { .. } | Primitive::Buy { .. } | Primitive::Say { .. } | Primitive::Follow { .. }));
            if boring {
                return None;
            }
            (if ok { "✔" } else { "✖" }, format!("{intent} — {}", notes.first().copied().unwrap_or(if ok { "готово" } else { "не вышло" })))
        }
        Event::CaseDecided { approved, note, .. } => (if *approved { "📜" } else { "🚫" }, format!("Решение по заявлению: {note}")),
        Event::StatusLost { reason, city: c, .. } => ("🛂", format!("Пришлось вернуться в {}: {reason}", city(pack, c))),
        Event::Distress { .. } => ("⚠", "Финансовые трудности".to_string()),
        Event::CreatorIncome { amount_minor, followers, .. } => ("💸", format!("Спонсоры заплатили {:.0} грн ({followers} подписчиков)", *amount_minor as f64 / 100.0)),
        Event::Died { cause, .. } => ("✝", format!("Умер: {cause}")),
        Event::God { ops, note, targets, .. } if targets.contains(&who) => ("⚡", format!("Вмешательство Бога: {}{}", ops.iter().map(|o| o.describe()).collect::<Vec<_>>().join(", "), if note.is_empty() { String::new() } else { format!(" ({note})") })),
        Event::Reflected { internal_club:Some(true), .. } => return None,
        Event::Reflected { thought, .. } => ("💭", thought.clone()),
        _ => return None,
    };
    Some(json!({"date": t.date_string(), "icon": icon, "text": text}))
}

pub fn dossier(world: &World, pack: &Pack, id: ResidentId, events: &[(SimTime, Event)]) -> Option<Value> {
    let r = world.residents.get(&id)?;
    let now = world.now;
    let usd = usd_rate(pack, now);
    let nw = net_worth(world, pack, r);
    let local_market = pack.city_catalog.get(&r.city).map(|catalog| {
        let inflation = pack.inflation_at(now);
        let prices: Vec<_> = catalog.prices.iter().map(|(key, obs)| {
            json!({"category":key, "uah":obs.uah * inflation, "confidence":obs.confidence,
                "sources":obs.sources})
        }).collect();
        let wage = r.profession.as_ref().and_then(|key| catalog.wages.get(key)).map(|obs| {
            json!({"uah":obs.uah * inflation, "scope":obs.scope, "sources":obs.sources})
        });
        json!({"prices":prices, "wage":wage})
    });
    let name = |i: ResidentId| if i == 0 { "Голос свыше".to_string() } else { world.residents.get(&i).map(|x| x.name.clone()).unwrap_or_else(|| format!("#{i}")) };
    let mut rel: Vec<(&ResidentId, &f32)> = r.relations.iter().collect();
    rel.sort_by(|a, b| b.1.partial_cmp(a.1).unwrap());
    let relations: Vec<Value> = rel.iter().map(|(i, c)| json!({"id": i, "name": name(**i), "closeness": c})).collect();
    let owned: Vec<Value> = world.businesses.values().filter(|b| b.owner == r.id).map(|b| json!({"id": b.id, "name": b.name, "archetype": b.archetype, "open": b.open, "value_uah": valuation_uah(b), "staff": b.employees.len(), "revenue_last_uah": b.revenue_last as f64 / 100.0, "profit_last_uah": b.profit_last as f64 / 100.0, "founded": b.founded.date_string(), "closed": b.closed.map(|t| t.date_string())})).collect();
    let stakes: Vec<Value> = world.businesses.values().filter_map(|b| b.stakes.get(&r.id).map(|s| json!({"id": b.id, "name": b.name, "pct": s * 100.0, "value_uah": valuation_uah(b) * *s as f64, "open": b.open}))).collect();
    let l = &r.life;
    let posts: Vec<Value> = world.posts.iter().rev().filter(|p| p.author == r.id).take(10).map(|p| json!({"date": p.at.date_string(), "text": p.text, "likes": p.likes, "comments": p.comments})).collect();
    let timeline: Vec<Value> = events.iter().rev().filter_map(|(t, e)| timeline_entry(pack, *t, e, id)).take(80).collect();
    let languages: Vec<Value> = r.languages.iter().map(|(c, v)| json!({"code": c, "name": lang_name(c), "level": v})).collect();
    let country = pack.country(&r.citizenship).map(|c| c.name.clone()).unwrap_or_else(|| r.citizenship.clone());
    let mut society = world.society.view(world,id,now,true);
    // Spectator dossiers contain aggregate outcomes only. Individual ballots and the
    // member discussion belong to the non-public decision context.
    let charters:Vec<_>=std::mem::take(&mut society.charters).into_iter().filter(|x|x.serial>0).map(|v|json!({
        "group":v.group,"version":v.current.number,"floor":v.current.floor,"since":v.current.since.date_string(),
        "phase":v.phase,"proposed_floor":v.proposed_floor,"quorum_percent":v.quorum_percent,"deadline":v.deadline.map(|d|d.to_string()),
        "effective_if_passed":v.effective_if_passed.map(|d|d.to_string()),
        "yes":v.yes,"no":v.no,"abstained":v.abstained,"required":v.required
    })).collect();
    Some(json!({
        "id": r.id, "name": r.name, "sex": r.sex, "age": r.age(now), "born": r.born.date_string(), "alive": r.alive, "died": r.died.map(|d| d.date_string()),
        "biography": r.portrait.as_ref().map(|p| p.biography.clone()).filter(|b| !b.is_empty()).unwrap_or_else(|| biography(world, pack, r)),
        "facts": biography(world, pack, r),
        "portrait": r.portrait,
        "society":society, "club_charters":charters,
        "initiatives":world.initiatives.personal(id).filter(|i|i.card.updated<=now).take(24).collect::<Vec<_>>(),
        "initiative_details":crate::initiative_runtime::details(world,id,now),
        "initiative_sources":world.initiatives.source_ids(id,now),
        "initiative_shelf":world.initiatives.view(id,now),
        "projects":world.projects.for_member(id).filter(|p|p.open()).chain(
            world.projects.for_member(id).filter(|p|!p.open()).take(6)
        ).collect::<Vec<_>>(),
        "plans":world.agendas.get(&id).map(|a|&a.active),
        "expecting":world.expected_reports(id),
        "episodes":world.agendas.get(&id).map(|a|a.history()),
        "today":world.now.date_string(),
        "personal":crate::life::dossier(world,r),
        "beliefs":crate::beliefs::derive(r),
        "stipend":r.stipend,"observed":r.observed, "attention":r.attention,
        "mail": r.inbox.iter().rev().filter(|m|m.at<=now).take(12).map(|m|json!({"sender":name(m.from),"text":m.text,"date":m.at.date_string()})).collect::<Vec<_>>(),
        "reflection": events.iter().rev().find_map(|(t,e)|match e{
            Event::Reflected{id:who,thought,intents,reason,recalled,source,lookup,internal_club} if *who==id && *internal_club!=Some(true)=>Some(json!({"date":t.date_string(),"reason":reason,"lookup":lookup,"recalled":recalled,"source":source,"thought":thought,"intents":intents})),
            _=>None
        }),
        "local_market": local_market,
        "residence": {"city": city(pack, &r.city), "city_id": r.city, "district": r.district, "home_city": city(pack, &r.home_city), "owns_home": r.owns_home, "away": r.away_now(now).map(|c| city(pack, c))},
        "body": r.body, "traits": r.traits, "skill": r.skill, "lifestyle": r.lifestyle,
        "work": {"occupation": r.occupation, "profession": r.profession, "profession_title": r.profession.as_ref().and_then(|p| pack.profession(p)).map(|p| p.title.clone()), "wage_uah": r.wage_minor as f64 / 100.0, "employer": r.employer.and_then(|b| world.businesses.get(&b)).map(|b| json!({"id": b.id, "name": b.name}))},
        "finance": {"cash_uah": nw.cash_uah, "own_businesses_uah": nw.own_businesses_uah, "stakes_uah": nw.stakes_uah, "home_uah": nw.home_uah, "net_worth_uah": nw.total_uah, "net_worth_usd": nw.total_uah / usd, "usd_rate": usd,
            "earned_wages_uah": l.earned_wages as f64 / 100.0, "earned_dividends_uah": l.earned_dividends as f64 / 100.0, "earned_creator_uah": l.earned_creator as f64 / 100.0, "earned_business_payout_uah": l.earned_business_payout as f64 / 100.0,
            "deposit_uah": r.deposit_minor as f64 / 100.0, "loans": r.loans, "credit_score": r.credit, "defaults": l.defaults, "interest_paid_uah": l.interest_paid as f64 / 100.0, "interest_earned_uah": l.interest_earned as f64 / 100.0, "bankrupt_until": r.bankrupt_until.map(|t| t.date_string()),
            "spent_living_uah": l.spent_living as f64 / 100.0, "spent_consumption_uah": l.spent_consumption as f64 / 100.0, "peak_cash_uah": l.peak_cash as f64 / 100.0},
        "businesses": owned, "stakes": stakes,
        "social": {"followers": r.followers, "following": r.following.len(), "posts": l.posts, "likes": l.likes_received, "comments": l.comments_received, "messages_sent": l.messages_sent, "messages_received": l.messages_received, "peak_followers": l.peak_followers, "unread": r.unread().count(), "recent_posts": posts},
        "relations": relations,
        "legal": {"citizenship": r.citizenship, "citizenship_name": country, "permit": r.permit, "visas": r.visas, "open_cases": r.cases.iter().filter(|c| c.open).collect::<Vec<_>>(), "offer": r.offer, "visitor_until": r.visitor_until.map(|t| t.date_string()), "cases_approved": l.cases_approved, "cases_refused": l.cases_refused, "deportations": l.deportations},
        "mobility": {"trips": l.trips, "moves": l.moves},
        "service": {"deployed": r.deployed},
        "groups": world.groups.values().filter(|g| g.members.contains(&r.id)).map(|g| json!({"id": g.id, "name": g.name, "topic": g.topic, "members": g.members.len(), "founder": g.founder == r.id})).collect::<Vec<_>>(),
        "works": r.works.iter().map(|w| json!({"id": w.id, "title": w.title, "kind": w.kind, "ru": crate::works::ru(&w.kind), "quality": w.quality, "published": w.published.map(|t| t.date_string()), "months_left": w.months_left, "income_uah": w.income_minor as f64 / 100.0})).collect::<Vec<_>>(),
        "law": {"record": r.record.iter().map(|o| json!({"kind": o.kind, "ru": crate::law::ru(&o.kind), "date": o.at.date_string(), "fine_uah": o.fine_minor as f64 / 100.0, "prison_months": o.prison_months})).collect::<Vec<_>>(), "in_prison_until": r.jail_until.map(|t| t.date_string()), "unsolved": r.unsolved.len(), "crimes": l.crimes, "jail_days": l.jail_days},
        "health": {"conditions": r.conditions.iter().map(|c| json!({"kind": c.kind, "ru": crate::health::kind(&c.kind).map(|k| k.ru), "severity": c.severity, "severity_ru": crate::health::severity_ru(c.severity), "since": c.since.date_string(), "chronic": c.chronic, "treated": crate::health::treated(c, now)})).collect::<Vec<_>>()},
        "family": {
            "mother": r.mother.and_then(|p| world.residents.get(&p)).map(|p| json!({"id": p.id, "name": p.name, "alive": p.alive})),
            "father": r.father.and_then(|p| world.residents.get(&p)).map(|p| json!({"id": p.id, "name": p.name, "alive": p.alive})),
            "children": r.children.iter().filter_map(|k| world.residents.get(k)).map(|k| json!({"id": k.id, "name": k.name, "age": k.age(now), "alive": k.alive})).collect::<Vec<_>>(),
            "pregnant_due": r.pregnant.map(|(d, _)| d.date_string()), "plan": r.family_plan,
        },
        "education": {"level": r.degree_level, "level_ru": crate::education::level_ru(r.degree_level), "program": r.degree_program, "studying": r.studying.as_ref().map(|s| json!({"program": s.program, "months_left": s.months_left, "level": s.level})), "job_since": r.job_since.map(|t| t.date_string()), "last_raise": r.last_raise.map(|t| t.date_string())},
        "love": {
            "status": r.marital, "status_ru": r.marital.ru(), "adult": r.age(now) >= 18,
            "partner": r.partner.and_then(|p| world.residents.get(&p)).map(|p| json!({"id": p.id, "name": p.name})),
            "since": r.partner_since.map(|s| s.date_string()),
            "intimacy_total": l.intimate_times,
            "last_intimacy": l.last_intimacy.map(|t| t.date_string()),
            "days_since_intimacy": ((now.0 - l.last_intimacy.unwrap_or(world.start).0) / 1440).max(0),
            "never_observed": l.last_intimacy.is_none(),
            "partners_total": l.partners_total, "marriages": l.marriages, "breakups": l.breakups,
        },
        "languages": languages,
        "possessions": r.items.iter().map(|i| json!({"category": i.category, "tier": i.tier, "since": i.bought_at.date_string()})).collect::<Vec<_>>(),
        "knowledge": r.knowledge,
        "diary": r.diary,
        "life": l,
        "timeline": timeline,
    }))
}
