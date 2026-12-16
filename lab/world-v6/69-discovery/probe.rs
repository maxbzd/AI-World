//! Disposable R6 worlds. The selector gets public availability, NOT the latent verdict.
//! Controlled calendar (as in business/pilot/tests.rs), no simulated sales or injected events.
use aiworld_core::{
    business::pilot::{self, Action as Sale, Bid},
    casting::CastBrief,
    discovery::{Action as Science, Domain, Method, Status},
    initiatives::{self, Action as Idea, Stage, Track},
    life::{self, Choice},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, ResolvedAction, Sex},
    pack::Pack,
    rng::Rng,
    sim::{PersonSpec, Sim},
};
use serde_json::{Value, json};
use std::{
    env,
    io::{self, Write},
    path::Path,
};

#[cfg(digest46)]
include!(env!("MODULES46"));

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn digest(s: &Sim) -> String {
    format!("{:016x}", s.world.digest())
}

fn reopen(db: &Path, s: Sim) -> Sim {
    let (before, at) = (s.world.digest(), s.world.now);
    drop(s.store);
    let copy = Sim::open_saved(db, s.pack, brain()).unwrap();
    assert_eq!((before, at), (copy.world.digest(), copy.world.now));
    copy
}

fn tick(s: &mut Sim) {
    s.world.now = s.world.now.plus_days(1);
    s.store.meta_set("now", &s.world.now.0.to_string()).unwrap();
}

fn act(s: &mut Sim, who: u32, action: Primitive) -> ResolvedAction {
    let mut a = s
        .act_now(who, "Районная мастерская", vec![action], s.world.now)
        .unwrap();
    assert_eq!(a.len(), 1);
    assert!(a[0].ok, "{} {}: {:?}", s.world.seed, who, a);
    a.pop().unwrap()
}

fn idea(s: &mut Sim, who: u32, action: Idea) {
    act(s, who, Primitive::Initiative { action });
}

fn review(id: u32) -> Science {
    Science::Review {
        id,
        method: Method::Replicate,
    }
}

#[derive(Clone, Copy)]
struct Topic {
    need: &'static str,
    skills: [&'static str; 2],
    proposals: [&'static str; 2],
    domain: Domain,
}
use Domain::*;
const TOPICS: [Topic; 5] = [
    Topic {
        need: "В мастерской скапливаются сломанные велосипеды",
        skills: ["repair", "mechanics"],
        proposals: ["Карта повторных обращений", "Очередь проверки деталей"],
        domain: Energy,
    },
    Topic {
        need: "В общем зале репетиции мешают соседям",
        skills: ["music", "engineering"],
        proposals: [
            "Тихие партии в вечерние часы",
            "Карта слышимости в подъезде",
        ],
        domain: Acoustics,
    },
    Topic {
        need: "После смены жители не успевают на пересадку",
        skills: ["transport", "logistics"],
        proposals: ["Согласованные пересадки", "Общая очередь на обратный рейс"],
        domain: Transit,
    },
    Topic {
        need: "В хоре новички пропускают вступления",
        skills: ["singing", "music"],
        proposals: ["Вокальная разминка по парам", "Подсказки по ритму"],
        domain: Acoustics,
    },
    Topic {
        need: "Не видно маршрута без ступеней до остановки",
        skills: ["navigation", "architecture"],
        proposals: ["Прогулка с картой обходов", "Схема входов без ступеней"],
        domain: Transit,
    },
];
const BUYERS: std::ops::RangeInclusive<u32> = 7..=12;
const FIRMS: std::ops::RangeInclusive<u32> = 1..=2;

fn origin(db: &Path, seed: u64, topic: Topic, pack: Pack) -> Sim {
    let mut s = Sim::create(db, pack, seed, 0, brain()).unwrap();
    for id in 1..=13 {
        let cash = if id < 7 || id == 13 {
            90000.
        } else {
            let mut r = Rng::keyed(seed, &[69, id.into()]);
            [350., 550., 680., 800., 800., 900.][r.range(0, 6) as usize]
        };
        let got = s
            .add_person(PersonSpec {
                name: format!("Участник {id}"),
                age: 30,
                sex: if id % 2 == 0 { Sex::Female } else { Sex::Male },
                district: Some("podilskyi".into()),
                profession: None,
                cash_uah: Some(cash),
                traits: None,
                about: String::new(),
                real: false,
                brief: CastBrief::Realistic,
            })
            .unwrap();
        assert_eq!(id, got);
    }
    // Initial conditions only. No energy/cash top-ups after preparation begins.
    let set = |stat: &str, value| GodOp::SetStat {
        stat: stat.into(),
        value,
    };
    s.god(
        (1..=13).collect(),
        vec![set("energy", 100.)],
        "Свободны к началу опыта",
    )
    .unwrap();
    for (group, skill) in [(vec![1], 88.), (vec![2], 67.), (vec![3, 4, 5, 6], 68.)] {
        s.god(group, vec![set("skill", skill)], "Стартовая квалификация")
            .unwrap();
    }
    // Filed tasks precede both papers; an author's outcome cannot change the target.
    for who in BUYERS {
        let i = Rng::keyed(seed, &[690, who.into()]).range(0, 2) as usize;
        idea(
            &mut s,
            who,
            Idea::Propose {
                title: format!("Помощь соседям · {who}"),
                need: topic.need.into(),
                field: topic.skills[i].into(),
                track: Track::Civic,
                invite: None,
                parent: None,
                method: "Проверить собственный вариант в своём дворе".into(),
            },
        );
    }
    // Topics and possible responses are authored; only already filed requests
    // trigger the proposal. Keep the solution out of the initial request.
    let need = s
        .world
        .initiatives
        .items
        .values()
        .find(|x| x.card.track == Track::Civic && x.card.stage == Stage::Draft)
        .unwrap()
        .card
        .need
        .clone();
    let topic = *TOPICS.iter().find(|x| x.need == need).unwrap();
    for owner in FIRMS {
        let i = owner as usize - 1;
        act(
            &mut s,
            owner,
            Primitive::StartBusiness {
                name: format!("Мастерская {owner}"),
                archetype: "education".into(),
                pitch: "Практические занятия для жителей района".into(),
                capital_uah: 50000.,
            },
        );
        // Ensure an actual local generic alternative in addition to the outside tutor.
        act(
            &mut s,
            owner,
            Primitive::AddProduct {
                business: owner,
                name: "Разбор задачи".into(),
                category: "tutor_hour_university".into(),
                price_uah: 300. + 20. * f64::from(owner),
                quality: 0.5,
            },
        );
        idea(
            &mut s,
            owner,
            Idea::Propose {
                title: topic.proposals[i].into(),
                need: topic.need.into(),
                field: topic.skills[i].into(),
                track: Track::Research,
                invite: None,
                parent: None,
                method: format!(
                    "Проверить подход «{}» и сравнить с самостоятельной попыткой",
                    topic.proposals[i]
                ),
            },
        );
    }
    for owner in FIRMS {
        let id = owner + 6;
        assert!(
            pilot::proposals(&s, &s.world.businesses[&owner])
                .next()
                .is_none()
        );
        assert!(
            s.world
                .discovery
                .validate(
                    &s.world,
                    owner,
                    1440,
                    &Science::Register {
                        id,
                        domain: topic.domain,
                        sources: vec![],
                        opposes: None
                    }
                )
                .is_err()
        );
        assert!(
            initiatives::resolve(
                &s.world,
                13,
                s.world.now,
                s.world.residents[&13].cash_minor,
                &Idea::Adopt { id }
            )
            .is_err()
        );
    }
    for day in 1..=9 {
        tick(&mut s);
        for owner in FIRMS {
            let id = owner + 6;
            if matches!(
                s.world.initiatives.items[&id].card.stage,
                Stage::Ready | Stage::Stopped
            ) {
                continue;
            }
            if s.world.residents[&owner].body.energy < 55. {
                act(
                    &mut s,
                    owner,
                    Choice {
                        activity: "sleep".into(),
                        ..Default::default()
                    }
                    .primitive(),
                );
            }
            idea(
                &mut s,
                owner,
                Idea::Work {
                    id,
                    note: format!("Проба {day} · {}", topic.proposals[owner as usize - 1]),
                },
            );
        }
    }
    tick(&mut s);
    for owner in FIRMS {
        let id = owner + 6;
        if s.world.initiatives.items[&id].card.stage == Stage::Ready {
            idea(&mut s, owner, Idea::Publish { id, fee_uah: 0 });
        }
    }
    tick(&mut s);
    for owner in FIRMS {
        let id = owner + 6;
        if s.world.initiatives.items[&id].card.stage != Stage::Published {
            continue;
        }
        act(
            &mut s,
            owner,
            Primitive::Discovery {
                action: Science::Register {
                    id,
                    domain: topic.domain,
                    sources: vec![],
                    opposes: None,
                },
            },
        );
    }
    tick(&mut s);
    for owner in FIRMS {
        let id = owner + 6;
        if s.world.initiatives.items[&id].card.stage != Stage::Published {
            continue;
        }
        assert!(
            s.world
                .discovery
                .validate(&s.world, owner, 1440, &review(id))
                .is_err()
        );
        for who in [owner * 2 + 1, owner * 2 + 2] {
            act(&mut s, who, Primitive::Discovery { action: review(id) });
        }
    }
    tick(&mut s);
    for owner in FIRMS {
        let id = owner + 6;
        if s.world.initiatives.items[&id].card.stage != Stage::Published {
            continue;
        }
        for who in [owner * 2 + 1, owner * 2 + 2] {
            assert!(
                s.world
                    .discovery
                    .validate(&s.world, who, 1440, &review(id))
                    .is_err()
            );
        }
        let t = pilot::proposals(&s, &s.world.businesses[&owner])
            .find(|x| x.idea == id)
            .unwrap();
        s.city_pilot(
            owner,
            Sale::Launch {
                owner,
                idea: id,
                setup_minor: t.setup_minor,
                price_minor: t.price_minor,
            },
        )
        .unwrap();
    }
    tick(&mut s);
    reopen(db, s)
}

fn public(s: &Sim, topic: Topic) -> Value {
    let w = &s.world;
    let view = w.discovery.view(7, w.now);
    let mut offers = vec![];
    for firm in FIRMS {
        let Some(trial) = w.pilots.get(firm) else {
            offers.push(Value::Null);
            continue;
        };
        let b = &w.businesses[&firm];
        let id = firm + 6;
        pilot::status(w, b, trial).unwrap();
        let f = &view.findings[&id];
        assert_eq!(f.supporting + f.contrary + f.inconclusive, 2);
        assert_eq!(trial.terms.seats, 3);
        let (quotes, total) = pilot::alternatives(s, b);
        assert_eq!(quotes.len(), total);
        offers.push(json!({"terms":trial.terms,"status":f.status,
            "skill":w.initiatives.items[&id].card.field,"quotes":quotes}));
    }
    let mut people = vec![];
    for who in BUYERS {
        let r = &w.residents[&who];
        let primary = &w.initiatives.items[&(who - 6)].card.field;
        let flexible = Rng::keyed(w.seed, &[691, who.into()]).chance(0.7);
        let mut eligible = vec![];
        for firm in FIRMS {
            let b = &w.businesses[&firm];
            let Some(t) = w.pilots.get(firm) else {
                continue;
            };
            let field = &w.initiatives.items[&t.terms.idea].card.field;
            let can_adopt = initiatives::resolve(
                w,
                who,
                w.now,
                r.cash_minor,
                &Idea::Adopt { id: t.terms.idea },
            )
            .is_ok();
            if can_adopt
                && (flexible || primary == field)
                && r.city == b.city
                && r.away_now(w.now).is_none()
                && life::available(r, w.now)
                && r.age(w.now) >= 18
                && r.body.energy >= 28.
                && r.cash_minor >= t.terms.price_minor
            {
                eligible.push(firm);
            }
        }
        people.push(json!({"who":who,"goal":primary,"flex":flexible,"budget":r.cash_minor,"eligible":eligible}));
    }
    json!({"seed":w.seed,"root":digest(s),"at":w.now.0,"need":topic.need,
        "skills":topic.skills,"offers":offers,"people":people})
}

// An invalid attempt must leave even the journal watermark unchanged.
fn blocked(s: &mut Sim, firm: u32, command: Sale) {
    let before = (s.world.digest(), s.store.event_counts().unwrap());
    assert!(s.city_pilot(firm, command).is_err());
    assert_eq!(before, (s.world.digest(), s.store.event_counts().unwrap()));
}

fn order(s: &Sim, who: u32, firm: u32) -> Sale {
    let t = &s.world.pilots.get(firm).unwrap().terms;
    Sale::Respond {
        buyer: who,
        idea: t.idea,
        bid: Bid::Workshop {
            price_minor: t.price_minor,
            subject: s.world.initiatives.items[&t.idea].card.field.clone(),
        },
    }
}

fn checkout(s: &mut Sim, who: u32, firm: u32, arm: char) {
    let mut sale = order(s, who, firm);
    if matches!(arm, 'F' | 'P') {
        sale = Sale::Respond {
            buyer: who,
            idea: firm + 6,
            bid: Bid::Refuse {},
        };
    } else if arm == 'T' {
        let (q, _) = pilot::alternatives(s, &s.world.businesses[&firm]);
        let bid = match q
            .first()
            .filter(|q| q.price_minor <= s.world.residents[&who].cash_minor)
        {
            Some(q) => Bid::Tutor {
                seller: q.seller,
                price_minor: q.price_minor,
            },
            None => Bid::Refuse {},
        };
        sale = Sale::Respond {
            buyer: who,
            idea: firm + 6,
            bid,
        };
    }
    // A stale price, wrong subject or repeat is not a real sale.
    if let Sale::Respond {
        bid: Bid::Workshop {
            price_minor,
            subject,
        },
        ..
    } = sale.clone()
    {
        for (price, skill) in [
            (price_minor + 1, subject),
            (price_minor, "missing".to_owned()),
        ] {
            blocked(
                s,
                firm,
                Sale::Respond {
                    buyer: who,
                    idea: firm + 6,
                    bid: Bid::Workshop {
                        subject: skill,
                        price_minor: price,
                    },
                },
            );
        }
    }
    s.city_pilot(firm, sale.clone()).unwrap();
    blocked(s, firm, sale);
}

fn level(s: &Sim, who: u32) -> f32 {
    let w = &s.world;
    let key = &w.initiatives.items[&(who - 6)].card.field;
    life::effective(w, &w.residents[&who], key, w.now)
}
fn levels(s: &Sim) -> Vec<f32> {
    BUYERS.map(|who| level(s, who)).collect()
}

fn run(db: &Path, pack: Pack, menu: &Value, arm: char, seats: [i8; 6]) -> (Value, Pack) {
    let mut s = Sim::open_saved(db, pack, brain()).unwrap();
    assert_eq!(digest(&s), menu["root"].as_str().unwrap());
    let mut planned = std::collections::BTreeMap::new();
    let mut taken = std::collections::BTreeSet::new();
    let before = levels(&s);
    for (i, who) in BUYERS.enumerate() {
        let j = seats[i];
        if j == -1 {
            continue;
        }
        assert!((0..6).contains(&j) && taken.insert(j));
        let firm = (j / 3 + 1) as u32;
        assert!(
            menu["people"][i]["eligible"]
                .as_array()
                .unwrap()
                .contains(&json!(firm))
        );
        planned.insert(who, firm);
    }
    let buyers: Vec<_> = BUYERS.filter(|id| !planned.contains_key(id)).collect();
    if !matches!(arm, 'N' | 'U') {
        // A scripted refusal must not consume a seat. Don't mislabel a capacity
        // miss as a voluntary refusal; no bid if the resident has a valid request.
        for who in buyers {
            let row = &menu["people"][(who - 7) as usize];
            let options = row["eligible"].as_array().unwrap();
            let refused = FIRMS.clone().find(|&firm| {
                s.world.pilots.get(firm).is_some()
                    && (options.is_empty()
                        || arm == 'R'
                            && options.contains(&json!(firm))
                            && matches!(
                                menu["offers"][(firm - 1) as usize]["status"].as_str(),
                                Some("refuted" | "disputed")
                            ))
            });
            if let Some(firm) = refused {
                let t = s.world.pilots.get(firm).unwrap();
                if s.world.residents[&who].cash_minor < t.terms.price_minor {
                    let invalid = order(&s, who, firm);
                    blocked(&mut s, firm, invalid);
                }
                s.city_pilot(
                    firm,
                    Sale::Respond {
                        buyer: who,
                        idea: firm + 6,
                        bid: Bid::Refuse {},
                    },
                )
                .unwrap();
            }
        }
    }
    for (&who, &firm) in &planned {
        checkout(&mut s, who, firm, arm);
    }
    let paid = levels(&s);
    s = reopen(db, s);
    for (&who, &firm) in &planned {
        let again = order(&s, who, firm);
        blocked(&mut s, firm, again);
        assert!(!s.world.initiatives.used(who, firm + 6));
    }
    if arm == 'U' {
        // Public works don't require a workshop ticket, money or a vacant seat.
        assert!(planned.is_empty());
        for who in BUYERS {
            let goal = &s.world.initiatives.items[&(who - 6)].card.field;
            if let Some(firm) = FIRMS.clone().find(|firm| {
                let c = &s.world.initiatives.items[&(firm + 6)].card;
                c.stage == Stage::Published && &c.field == goal
            }) {
                planned.insert(who, firm);
            }
        }
    }
    tick(&mut s);
    for (&who, &firm) in &planned {
        idea(&mut s, who, Idea::Adopt { id: firm + 6 });
        assert!(s.world.initiatives.used(who, firm + 6));
    }
    let adopted = levels(&s);
    tick(&mut s);
    for who in BUYERS {
        if let Some(firm) = planned.get(&who) {
            let w = &s.world;
            assert!(
                initiatives::resolve(
                    w,
                    who,
                    w.now,
                    w.residents[&who].cash_minor,
                    &Idea::Adopt { id: firm + 6 }
                )
                .is_err()
            );
        }
        idea(
            &mut s,
            who,
            Idea::Work {
                id: who - 6,
                note: "Проверка на своей исходной задаче".into(),
            },
        );
    }
    let end = levels(&s);
    let mut stopped = vec![];
    for firm in FIRMS {
        let Some(t) = s.world.pilots.get(firm) else {
            continue;
        };
        let id = firm + 6;
        let adverse = matches!(
            s.world.discovery.view(7, s.world.now).findings[&id].status,
            Status::Disputed | Status::Refuted
        );
        let useful = planned.iter().any(|(&who, &which)| {
            let i = (who - 7) as usize;
            which == firm
                && adopted[i] > paid[i]
                && s.world.initiatives.items[&(who - 6)].steps[0].passed
        });
        if t.sold < t.terms.seats && ((t.sold == 0 && adverse) || (t.sold > 0 && !useful)) {
            s.city_pilot(
                firm,
                Sale::Stop {
                    owner: firm,
                    idea: id,
                },
            )
            .unwrap();
            stopped.push(firm);
        }
    }
    s = reopen(db, s);
    for &firm in &stopped {
        let another = order(&s, 13, firm);
        blocked(&mut s, firm, another);
        blocked(
            &mut s,
            firm,
            Sale::Stop {
                owner: firm,
                idea: firm + 6,
            },
        );
    }
    // Digest is the original off-branch #46 reader, not a generated substitute.
    #[cfg(digest46)]
    let cards = digest46::read(&s.world, db, 30, None).unwrap()["cards"].take();
    #[cfg(not(digest46))]
    let cards = Value::Null;
    let summary = json!({"arm":arm,"before":before,"paid":paid,"adopted":adopted,
        "end":end,"stopped":stopped,"digest":digest(&s),"cards":cards});
    if arm == 'D' && (69301..=69304).contains(&s.world.seed) {
        let after = db.with_file_name("continuation.db");
        s.fork(&after, None).unwrap();
        let (extra, pack) = followup(&after, s.pack, &summary);
        let mut extended = summary;
        extended["followup"] = extra;
        return (extended, pack);
    }
    (summary, s.pack)
}
// Diagnostic only, never changes the scored database or adds a second attempt.
// A follow-up may explicitly cite the paper (parent) or abandon that method.
// The rule is scripted; it is not a rating by a player or an autonomous decision.
fn followup(db: &Path, pack: Pack, summary: &Value) -> (Value, Pack) {
    let mut s = Sim::open_saved(db, pack, brain()).unwrap();
    tick(&mut s);
    let mut choices = vec![];
    for (i, who) in BUYERS.enumerate() {
        let Some(parent) = (7..=8).find(|id| s.world.initiatives.used(who, *id)) else {
            continue;
        };
        let project = &s.world.initiatives.items[&(who - 6)];
        let kept = summary["adopted"][i].as_f64().unwrap() > summary["paid"][i].as_f64().unwrap()
            && project.steps[0].passed;
        let proposal = Idea::Propose {
            title: format!("Новая проба · {who}"),
            need: project.card.need.clone(),
            field: project.card.field.clone(),
            track: Track::Civic,
            parent: kept.then_some(parent),
            invite: None,
            method: if kept {
                "Адаптировать метод к другому двору"
            } else {
                "Вернуться к индивидуальному разбору"
            }
            .into(),
        };
        idea(&mut s, who, proposal);
        let (new_id, p) = s.world.initiatives.items.last_key_value().unwrap();
        assert_eq!((p.card.owner, p.card.parent), (who, kept.then_some(parent)));
        choices.push(json!({"who":who, "from":parent,"new":new_id,"linked":kept}));
    }
    s = reopen(db, s);
    for x in &choices {
        let who = x["who"].as_u64().unwrap() as u32;
        let from = x["from"].as_u64().unwrap() as u32;
        assert!(s.world.initiatives.used(who, from));
    }
    // Stop injecting choices and let the stock scheduler advance the same world.
    let before = s.store.load_events().unwrap();
    s.run_until(s.world.now.plus_days(7)).unwrap();
    s = reopen(db, s);
    let after = s.store.load_events().unwrap();
    assert!(after.len() > before.len() && after.starts_with(&before));
    let result = json!({"choices":choices,"new_events":after.len()-before.len(),"end":digest(&s)});
    (result, s.pack)
}

fn main() {
    // Accept only an empty, disposable directory created by the Python wrapper.
    let args: Vec<_> = env::args().collect();
    let root = Path::new(&args[1]).canonicalize().unwrap();
    assert!(root.starts_with(env::temp_dir().canonicalize().unwrap()));
    assert!(
        root.file_name()
            .unwrap()
            .to_str()
            .unwrap()
            .starts_with("discovery69-")
    );
    assert!(root.read_dir().unwrap().next().is_none());
    let seed = args[2].parse().unwrap();
    let topic = TOPICS[args[3].parse::<usize>().unwrap()];
    let pack = Pack::load(Path::new("data/world/kyiv-2019")).unwrap();
    let s = origin(&root.join("root.db"), seed, topic, pack);
    let menu = public(&s, topic);
    println!("{menu}");
    io::stdout().flush().unwrap();
    let mut input = String::new();
    io::stdin().read_line(&mut input).unwrap();
    let plans: std::collections::BTreeMap<char, [i8; 6]> = serde_json::from_str(&input).unwrap();
    assert_eq!(plans.keys().collect::<String>(), "ADFMNPRTU");
    for arm in plans.keys() {
        s.fork(&root.join(format!("{arm}.db")), None).unwrap();
    }
    drop(s.store);
    let mut pack = s.pack;
    for (arm, seats) in plans {
        let (summary, next) = run(&root.join(format!("{arm}.db")), pack, &menu, arm, seats);
        println!("{summary}");
        pack = next;
    }
}
