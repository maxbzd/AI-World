//! The newspaper: headlines made from what happened in the world. Rule-based and deterministic;
//! a model can later write the chronicle on top of these items.

use crate::events::Event;
use crate::model::*;
use crate::pack::Pack;
use crate::time::SimTime;
use crate::world::World;
use serde_json::{Value, json};

struct Item {
    seq: i64,
    n: u32,
    t: SimTime,
    kind: &'static str,
    icon: &'static str,
    importance: u8,
    headline: String,
    body: String,
    people: Vec<ResidentId>,
    businesses: Vec<BusinessId>,
}

fn verb(sex: Sex, m: &str, f: &str) -> String {
    if sex == Sex::Male { m.to_string() } else { f.to_string() }
}

fn money(uah: f64) -> String {
    if uah >= 1_000_000.0 { format!("{:.1} млн грн", uah / 1_000_000.0) } else if uah >= 1000.0 { format!("{:.0} тыс. грн", uah / 1000.0) } else { format!("{uah:.0} грн") }
}

pub fn news(world: &World, pack: &Pack, events: &[(i64, SimTime, Event)], quotes: &[(SimTime, Vec<(u32, i64)>)], limit: usize) -> Vec<Value> {
    let who = |id: ResidentId| world.residents.get(&id);
    let name = |id: ResidentId| who(id).map(|r| r.name.clone()).unwrap_or_else(|| format!("#{id}"));
    let sex = |id: ResidentId| who(id).map(|r| r.sex).unwrap_or(Sex::Male);
    let biz = |id: BusinessId| world.businesses.get(&id).map(|b| b.name.clone()).unwrap_or_else(|| format!("#{id}"));
    let city = |c: &str| pack.city(c).map(|x| x.name.clone()).unwrap_or_else(|| c.to_string());
    let country = |c: &str| pack.country(c).map(|x| x.name.clone()).unwrap_or_else(|| c.to_string());
    let mut items: Vec<Item> = vec![];
    for (seq, t, ev) in events {
        let mut n = 0;
        let mut push = |items: &mut Vec<Item>, kind, icon, importance, headline: String, body: String, people: Vec<ResidentId>, businesses: Vec<BusinessId>| {
            items.push(Item { seq: *seq, n, t: *t, kind, icon, importance, headline, body, people, businesses });
            n += 1;
        };
        match ev {
            Event::ActionResolved { actions, .. } => {
                for a in actions.iter().filter(|a| a.ok) {
                    for (rid, d) in &a.effects {
                        match d {
                            Delta::FoundBusiness { id, name: bn, archetype, pitch, capital_minor, city: c, .. } => {
                                let cap = *capital_minor as f64 / 100.0;
                                push(&mut items, "company", "🏢", if cap >= 500_000.0 { 2 } else { 1 }, format!("{} открыл{} компанию «{}»", name(*rid), verb(sex(*rid), "", "а"), bn), format!("{} в городе {}. Стартовый капитал {}. {}", crate::i18n::archetype_ru(archetype), city(c), money(cap), pitch), vec![*rid], vec![*id]);
                            }
                            Delta::Float { business, d_pct } if *d_pct >= 0.02 && actions.iter().any(|x| x.effects.iter().any(|(_, e)| matches!(e, Delta::BusinessCash { .. }))) => {
                                push(&mut items, "market", "🔔", 3, format!("«{}» выходит на биржу: {:.0}% акций", biz(*business), d_pct * 100.0), format!("Владелец {}", name(*rid)), vec![*rid], vec![*business]);
                            }
                            Delta::Stake { business, pct } if *pct > 0.0 => {
                                push(&mut items, "invest", "💰", if *pct >= 0.15 { 2 } else { 1 }, format!("{} вложил{} в «{}»: доля {:.0}%", name(*rid), verb(sex(*rid), "ся", "ась"), biz(*business), pct * 100.0), String::new(), vec![*rid], vec![*business]);
                            }
                            Delta::Convict { kind, prison_months, fine_minor, .. } => {
                                push(&mut items, "crime", "⚖", 3, format!("{} задержан{} и осуждён{}: {}", name(*rid), verb(sex(*rid), "", "а"), verb(sex(*rid), "", "а"), crate::law::ru(kind)), if *prison_months > 0 { format!("{prison_months} мес. лишения свободы") } else { format!("штраф {}", money(*fine_minor as f64 / 100.0)) }, vec![*rid], vec![]);
                            }
                            Delta::Couple { with, status } => {
                                let married = *status == Marital::Married;
                                push(&mut items, "love", if married { "💍" } else { "💞" }, if married { 3 } else { 2 }, format!("{} и {} {}", name(*rid), name(*with), if married { "поженились" } else { "теперь пара" }), String::new(), vec![*rid, *with], vec![]);
                            }
                            Delta::Uncouple { with } => {
                                push(&mut items, "love", "💔", 2, format!("{} и {} расстались", name(*rid), name(*with)), String::new(), vec![*rid, *with], vec![]);
                            }
                            Delta::MoveCity { city: c, .. } => {
                                let abroad = who(*rid).map(|r| *c != r.home_city).unwrap_or(false);
                                push(&mut items, "move", "🧳", if abroad { 3 } else { 2 }, format!("{} переехал{} в {}", name(*rid), verb(sex(*rid), "", "а"), city(c)), if abroad { "Переезд за границу".into() } else { String::new() }, vec![*rid], vec![]);
                            }
                            Delta::Post { text, likes, new_followers, .. } if *likes >= 100 || *new_followers >= 50 => {
                                push(&mut items, "social", "📣", if *likes >= 1000 { 3 } else { 2 }, format!("Пост {} набрал {} лайков", name(*rid), likes), text.chars().take(160).collect(), vec![*rid], vec![]);
                            }
                            _ => {}
                        }
                    }
                }
            }
            Event::Born { id, name: cname, mother: Some(m), father, .. } => {
                let parents: Vec<ResidentId> = [Some(*m), *father].into_iter().flatten().collect();
                push(&mut items, "family", "👶", 2, format!("У {} родился{} ребёнок: {}", name(*m), "", cname), format!("{}", parents.iter().map(|p| name(*p)).collect::<Vec<_>>().join(" и ")), parents, vec![]);
                let _ = id;
            }
            Event::HealthMonthly { id, new, .. } => {
                for c in new.iter().filter(|c| matches!(c.kind.as_str(), "cancer" | "heart_disease")) {
                    let ru = crate::health::kind(&c.kind).map(|k| k.ru).unwrap_or("болезнь");
                    push(&mut items, "health", "🏥", 3, format!("У {} диагностировали: {}", name(*id), ru), String::new(), vec![*id], vec![]);
                }
            }
            Event::WorkMonthly { id, work, finished_quality: Some(q), .. } => {
                if let Some(w) = who(*id).and_then(|r| r.works.iter().find(|w| w.id == *work)) {
                    push(&mut items, "culture", "🎨", if *q >= 85.0 { 3 } else { 2 }, format!("{} выпустил{}: {} «{}»", name(*id), verb(sex(*id), "", "а"), crate::works::ru(&w.kind), w.title), format!("Оценка критиков: {:.0}/100", q), vec![*id], vec![]);
                }
            }
            Event::Estate { from, transfers } => {
                let total: i64 = transfers.iter().map(|(_, a)| *a).sum();
                push(&mut items, "family", "📜", 2, format!("{} оставил{} наследство: {}", name(*from), verb(sex(*from), "", "а"), money(total as f64 / 100.0)), transfers.iter().map(|(h, _)| name(*h)).collect::<Vec<_>>().join(", "), transfers.iter().map(|(h, _)| *h).collect(), vec![]);
            }
            Event::Effects { effects, .. } => {
                for (rid, d) in effects {
                    if let Delta::Convict { kind, prison_months, fine_minor, .. } = d {
                        push(&mut items, "crime", "⚖", 3, format!("{} осуждён{}: {}", name(*rid), verb(sex(*rid), "", "а"), crate::law::ru(kind)), if *prison_months > 0 { format!("{prison_months} мес. лишения свободы") } else { format!("штраф {}", money(*fine_minor as f64 / 100.0)) }, vec![*rid], vec![]);
                    }
                    if let Delta::Uncouple { with } = d {
                        push(&mut items, "love", "💔", 2, format!("{} и {} расстались", name(*rid), name(*with)), "Отношения остыли".into(), vec![*rid, *with], vec![]);
                    }
                }
            }
            Event::CaseDecided { id, approved: true, permit, citizenship, visa, .. } => {
                if let Some(c) = citizenship {
                    push(&mut items, "legal", "🛂", 3, format!("{} получил{} гражданство: {}", name(*id), verb(sex(*id), "", "а"), country(c)), String::new(), vec![*id], vec![]);
                } else if let Some(p) = permit {
                    push(&mut items, "legal", "📜", 2, format!("{} получил{} вид на жительство: {}", name(*id), verb(sex(*id), "", "а"), country(&p.country)), format!("Действует до {}", p.until.date_string()), vec![*id], vec![]);
                } else if let Some(v) = visa {
                    push(&mut items, "legal", "🛂", 1, format!("{} получил{} визу: {}", name(*id), verb(sex(*id), "", "а"), country(&v.country)), String::new(), vec![*id], vec![]);
                }
            }
            Event::StatusLost { id, reason, city: c, .. } => {
                push(&mut items, "legal", "🚫", 2, format!("{} вынужден{} вернуться в {}", name(*id), verb(sex(*id), "", "а"), city(c)), crate::i18n::reason_ru(reason), vec![*id], vec![]);
            }
            Event::Died { id, cause, .. } => {
                let age = who(*id).map(|r| r.age(*t)).unwrap_or(0);
                push(&mut items, "death", "🕯", 3, format!("Умер{} {}, {} лет", verb(sex(*id), "", "ла"), name(*id), age), crate::i18n::reason_ru(cause), vec![*id], vec![]);
            }
            Event::BusinessClosed { id, reason, .. } => {
                push(&mut items, "company", "📉", 2, format!("Компания «{}» закрылась", biz(*id)), crate::i18n::reason_ru(reason), world.businesses.get(id).map(|b| vec![b.owner]).unwrap_or_default(), vec![*id]);
            }
            Event::CreatorIncome { id, amount_minor, followers } if *amount_minor >= 5_000_000 => {
                push(&mut items, "social", "🎙", 2, format!("Блогер {} зарабатывает на спонсорах: {} за месяц", name(*id), money(*amount_minor as f64 / 100.0)), format!("{followers} подписчиков"), vec![*id], vec![]);
            }
            _ => {}
        }
    }
    // The real history of the days: quarantine, elections, war.
    for (i, m) in crate::history::timeline().into_iter().enumerate() {
        if m.at <= world.now {
            items.push(Item { seq: i64::MAX / 4 + i as i64, n: 0, t: m.at, kind: "world", icon: "🌍", importance: 3, headline: m.title.to_string(), body: m.text.to_string(), people: vec![], businesses: vec![] });
        }
    }
    // The exchange: a month with a big move of the index is news.
    let mut level = 1000.0f64;
    for i in 1..quotes.len() {
        let Some(ch) = crate::exchange::index_change(quotes, i) else { continue };
        level *= 1.0 + ch;
        if ch.abs() >= 0.04 {
            items.push(Item { seq: i64::MAX / 2 + i as i64, n: 0, t: quotes[i].0, kind: "market", icon: if ch > 0.0 { "📈" } else { "📉" }, importance: if ch.abs() >= 0.1 { 3 } else { 2 }, headline: format!("Индекс AIW {} на {:.1}%", if ch > 0.0 { "вырос" } else { "упал" }, ch.abs() * 100.0), body: format!("Уровень индекса {level:.0}, компаний на бирже: {}", quotes[i].1.len()), people: vec![], businesses: vec![] });
        }
    }
    items.sort_by(|a, b| b.t.cmp(&a.t).then(b.seq.cmp(&a.seq)).then(b.n.cmp(&a.n)));
    items.truncate(limit);
    items
        .into_iter()
        .map(|i| json!({"id": format!("{}-{}", i.seq, i.n), "date": i.t.date_string(), "kind": i.kind, "icon": i.icon, "importance": i.importance, "headline": i.headline, "body": i.body, "people": i.people, "businesses": i.businesses}))
        .collect()
}
