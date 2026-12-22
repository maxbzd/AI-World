use super::*;
use crate::{
    casting::CastBrief,
    events::Event,
    initiatives::{Action as Idea, Stage, Track},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, GodOp, Primitive, Sex},
    pack::Pack,
    sim::{PersonSpec, Sim},
};
use std::path::{Path, PathBuf};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn judged(s: &mut Sim, who: u32, p: Primitive) {
    let a = s
        .act_now(who, "Офлайн-сценарий", vec![p], s.world.now)
        .unwrap();
    assert!(a[0].ok, "{:?}", a[0]);
}

/// A controlled history before branching. Only the calendar is advanced manually:
/// no ambient choices during preparation. The actual author, money, publication
/// and competing products go through the real judge and can be replayed.
fn prepared(seed: u64) -> Sim {
    let mut s = Sim::create(Path::new(":memory:"), pack(), seed, 0, brain()).unwrap();
    for (i, name) in ["Марта", "Іван", "Ганна", "Орест", "Леся", "Марко", "Олена"]
        .iter()
        .enumerate()
    {
        s.add_person(PersonSpec {
            name: name.to_string(),
            age: 30,
            sex: if i % 2 == 0 { Sex::Female } else { Sex::Male },
            district: Some("podilskyi".into()),
            profession: None,
            cash_uah: Some(if i < 2 { 90000.0 } else { 1500.0 }),
            traits: None,
            about: String::new(),
            real: false,
            brief: CastBrief::Realistic,
        })
        .unwrap();
    }
    s.god(
        vec![1],
        vec![
            GodOp::SetStat {
                stat: "energy".into(),
                value: 100.,
            },
            GodOp::SetStat {
                stat: "skill".into(),
                value: 90.,
            },
        ],
        "Стартовый уровень автора",
    )
    .unwrap();
    for (id, name) in [(1, "Мастерская Подола"), (2, "Час знаний")] {
        judged(
            &mut s,
            id,
            Primitive::StartBusiness {
                name: name.into(),
                archetype: "education".into(),
                pitch: "Практические занятия для жителей района".into(),
                capital_uah: 50_000.,
            },
        );
    }
    for price_uah in [320., 355.17] {
        judged(
            &mut s,
            2,
            Primitive::AddProduct {
                business: 2,
                name: "Урок".into(),
                category: "tutor_hour_university".into(),
                price_uah,
                quality: 0.5,
            },
        );
    }
    let next = |s: &mut Sim| {
        s.world.now = s.world.now.plus_days(1);
        s.store.meta_set("now", &s.world.now.0.to_string()).unwrap();
    };
    let initiative = |s: &mut Sim, action| judged(s, 1, Primitive::Initiative { action });
    initiative(
        &mut s,
        Idea::Propose {
            title: "Смета небольшого двора".into(),
            need: "Соседям трудно сверять общие расходы".into(),
            method: "Проверка сметы по парам чеков и общей ведомости".into(),
            field: "accounting".into(),
            track: Track::Venture,
            parent: None,
            invite: None,
        },
    );
    for attempt in 1..=9 {
        next(&mut s);
        initiative(
            &mut s,
            Idea::Work {
                id: 1,
                note: format!("Проверка на смете двора №{attempt}"),
            },
        );
        match s.world.initiatives.items[&1].card.stage {
            Stage::Ready => {
                next(&mut s);
                initiative(&mut s, Idea::Publish { id: 1, fee_uah: 0 });
                break;
            }
            Stage::Stopped => break,
            _ => {}
        }
    }
    s.rebuild_queue();
    s
}

fn proposal(s: &Sim) -> Terms {
    proposals(s, &s.world.businesses[&1])
        .next()
        .expect("published and accessible")
}
fn launch(s: &mut Sim) -> Terms {
    let t = proposal(s);
    s.city_pilot(
        1,
        Action::Launch {
            owner: t.owner,
            idea: t.idea,
            setup_minor: t.setup_minor,
            price_minor: t.price_minor,
        },
    )
    .unwrap();
    t
}
fn response(who: u32, bid: Bid) -> Action {
    Action::Respond {
        buyer: who,
        idea: 1,
        bid,
    }
}
fn buy(t: &Terms, who: u32) -> Action {
    response(
        who,
        Bid::Workshop {
            subject: "accounting".into(),
            price_minor: t.price_minor,
        },
    )
}
fn blocked(s: &mut Sim, a: Action) {
    let before = s.world.digest();
    let count = s.store.event_counts().unwrap();
    assert!(s.city_pilot(1, a).is_err());
    assert_eq!(before, s.world.digest());
    assert_eq!(count, s.store.event_counts().unwrap());
}

#[test]
fn explicit_checkout_and_last_seat() {
    let mut s = prepared(19001);
    assert!(s.world.pilots.is_empty());
    let before = s.world.businesses[&1].cash_minor;
    let t = launch(&mut s);
    assert_eq!(s.world.businesses[&1].cash_minor, before - t.setup_minor);
    for id in [3, 4, 5] {
        let cash = s.world.residents[&id].cash_minor;
        s.city_pilot(1, buy(&t, id)).unwrap();
        assert_eq!(s.world.residents[&id].cash_minor, cash - t.price_minor);
        assert_eq!(s.world.paths[&id].skills["accounting"].minutes, 60);
        blocked(&mut s, buy(&t, id));
    }
    blocked(&mut s, buy(&t, 6));
    let x = s.world.pilots.get(1).unwrap();
    assert_eq!(x.sold, 3);
    assert_eq!(x.net_minor(), s.world.businesses[&1].cash_minor - before);
    assert_eq!(s.world.businesses[&1].sales_month, 0);
    assert_eq!(x.first, Some((s.world.now, t.price_minor)));
}

#[test]
fn refusal_does_not_pay_or_reserve_and_is_final() {
    let mut s = prepared(19001);
    let t = launch(&mut s);
    let cash = balances(&s);
    s.city_pilot(1, response(3, Bid::Refuse {})).unwrap();
    blocked(&mut s, buy(&t, 3));
    let x = s.world.pilots.get(1).unwrap();
    assert_eq!(
        (x.refused, x.sold, x.first, x.net_minor()),
        (1, 0, None, -t.setup_minor)
    );
    assert_eq!(balances(&s), cash);
}

#[test]
fn rights_supply_and_budget_are_rechecked_not_trusted() {
    let mut s = prepared(19001);
    let t = proposal(&s);
    let launch = |owner, setup_minor| Action::Launch {
        owner,
        idea: 1,
        setup_minor,
        price_minor: t.price_minor,
    };
    blocked(&mut s, launch(2, t.setup_minor));
    blocked(&mut s, launch(1, 0));
    let card = s.world.initiatives.items[&1].card.clone();
    for idx in 0..6 {
        let c = &mut s.world.initiatives.items.get_mut(&1).unwrap().card;
        *c = card.clone();
        match idx {
            0 => c.partner = Some(3),
            1 => c.parent = Some(4),
            2 => c.fee_uah = 1,
            3 => c.stage = Stage::Ready,
            4 => c.owner = 2,
            _ => c.updated = c.updated.plus_days(1),
        }
        blocked(&mut s, launch(1, t.setup_minor));
    }
    s.world.initiatives.items.get_mut(&1).unwrap().card = card;
    let firm = |s: &mut Sim, cash| s.world.businesses.get_mut(&1).unwrap().cash_minor = cash;
    firm(&mut s, t.setup_minor - 1);
    blocked(&mut s, launch(1, t.setup_minor));
    firm(&mut s, t.setup_minor);
    s.city_pilot(1, launch(1, t.setup_minor)).unwrap();
    assert_eq!(s.world.businesses[&1].cash_minor, 0);
    blocked(&mut s, launch(1, t.setup_minor));
    blocked(&mut s, buy(&t, 1));
    blocked(&mut s, buy(&t, 999));
    for (subject, price_minor) in [
        ("music", t.price_minor),
        ("accounting", 0),
        ("accounting", i64::MAX),
    ] {
        blocked(
            &mut s,
            response(
                3,
                Bid::Workshop {
                    subject: subject.into(),
                    price_minor,
                },
            ),
        );
    }
    firm(&mut s, i64::MAX);
    blocked(&mut s, buy(&t, 3));
    firm(&mut s, 0);
    s.world.residents.get_mut(&3).unwrap().cash_minor = t.price_minor - 1;
    blocked(&mut s, buy(&t, 3));
    s.world.residents.get_mut(&3).unwrap().cash_minor = t.price_minor;
    s.city_pilot(1, buy(&t, 3)).unwrap();
    assert_eq!(s.world.residents[&3].cash_minor, 0);
    assert!(
        serde_json::from_str::<Action>(
            r#"{"op":"respond","idea":1,"buyer":4,"bid":{"kind":"refuse","sale":true}}"#
        )
        .is_err()
    );
}

#[test]
fn ownership_travel_closure_and_cancellation() {
    let mut s = prepared(19001);
    let t = launch(&mut s);
    for id in [1, 3] {
        s.god(
            vec![id],
            vec![GodOp::MoveCity {
                city: "lviv".into(),
                district: "lviv".into(),
            }],
            "Другая локация",
        )
        .unwrap();
        blocked(&mut s, buy(&t, 3));
        let city = s.world.businesses[&1].city.clone();
        assert_eq!(city, "kyiv");
        s.god(
            vec![id],
            vec![GodOp::MoveCity {
                city,
                district: "podilskyi".into(),
            }],
            "Возвращение",
        )
        .unwrap();
    }
    s.world.businesses.get_mut(&1).unwrap().owner = 2;
    blocked(&mut s, buy(&t, 3));
    s.world.businesses.get_mut(&1).unwrap().owner = 1;
    blocked(&mut s, Action::Stop { owner: 2, idea: 1 });
    let cash = balances(&s);
    s.city_pilot(1, Action::Stop { owner: 1, idea: 1 }).unwrap();
    blocked(&mut s, Action::Stop { owner: 1, idea: 1 });
    blocked(&mut s, buy(&t, 3));
    assert_eq!(cash, balances(&s));
    let mut s = prepared(19001);
    let t = launch(&mut s);
    judged(&mut s, 1, Primitive::CloseBusiness { business: 1 });
    blocked(&mut s, buy(&t, 3));
    assert_eq!(s.world.businesses[&1].cash_minor, 0);
    assert_eq!(s.world.pilots.get(1).unwrap().sold, 0);
}

fn tutors(s: &Sim) -> Vec<Quote> {
    alternatives(s, &s.world.businesses[&1])
        .0
        .into_iter()
        .filter(|q| q.name.contains("Урок №"))
        .collect()
}
#[test]
fn two_similar_products_and_outside_do_not_also_sell_the_pilot() {
    let mut s = prepared(19001);
    let t = launch(&mut s);
    let options = tutors(&s);
    assert_eq!(options.len(), 2);
    let q = &options[1];
    let other = |buyer, price_minor| {
        response(
            buyer,
            Bid::Tutor {
                seller: q.seller,
                price_minor,
            },
        )
    };
    let before = balances(&s);
    blocked(&mut s, other(2, q.price_minor));
    blocked(&mut s, other(3, options[0].price_minor));
    blocked(
        &mut s,
        response(
            3,
            Bid::Tutor {
                seller: Alternative::Product {
                    business: 2,
                    product: 9999,
                },
                price_minor: q.price_minor,
            },
        ),
    );
    s.city_pilot(1, other(3, q.price_minor)).unwrap();
    blocked(&mut s, buy(&t, 3));
    assert_eq!(
        s.world.businesses[&2].cash_minor,
        before.firms[&2] + q.price_minor
    );
    assert_eq!(s.world.businesses[&2].sales_month, q.price_minor);
    assert_eq!(
        s.world.residents[&3].cash_minor,
        before.people[&3] - q.price_minor
    );
    let ext = alternatives(&s, &s.world.businesses[&1])
        .0
        .into_iter()
        .find(|q| q.seller == Alternative::Outside {})
        .unwrap();
    s.city_pilot(
        1,
        response(
            4,
            Bid::Tutor {
                seller: ext.seller,
                price_minor: ext.price_minor,
            },
        ),
    )
    .unwrap();
    assert_eq!(
        s.world.residents[&4].cash_minor,
        before.people[&4] - ext.price_minor
    );
    assert_eq!(s.world.businesses[&1].cash_minor, before.firms[&1]);
    let x = s.world.pilots.get(1).unwrap();
    assert_eq!((x.sold, x.alternatives, x.first), (0, 2, None));
    judged(&mut s, 2, Primitive::CloseBusiness { business: 2 });
    blocked(&mut s, other(5, q.price_minor));
}

#[test]
fn no_firms_no_category_no_automatic_customers() {
    let mut s = Sim::create(Path::new(":memory:"), pack(), 19001, 0, brain()).unwrap();
    blocked(&mut s, response(1, Bid::Refuse {}));
    let mut s = prepared(19001);
    s.pack.taxonomy.retain(|c| c.id != "tutor_hour_university");
    assert!(proposals(&s, &s.world.businesses[&1]).next().is_none());
    let mut s = prepared(19001);
    launch(&mut s);
    s.run_until(s.world.now.plus_days(33)).unwrap();
    assert_eq!(s.world.pilots.get(1).unwrap().sold, 0);
}

#[derive(Clone, Debug, PartialEq)]
struct Balances {
    people: BTreeMap<u32, i64>,
    firms: BTreeMap<u32, i64>,
    ordinary: BTreeMap<u32, i64>,
}
fn balances(s: &Sim) -> Balances {
    Balances {
        people: s
            .world
            .residents
            .iter()
            .map(|(&id, r)| (id, r.cash_minor))
            .collect(),
        firms: s
            .world
            .businesses
            .iter()
            .map(|(&id, b)| (id, b.cash_minor))
            .collect(),
        ordinary: s
            .world
            .businesses
            .iter()
            .map(|(&id, b)| (id, b.sales_month))
            .collect(),
    }
}

/// Reconstruct every account from the receipts alone, not the money deltas or projection.
/// Cross-check those deltas independently; a second charge is never permissible.
fn reconcile(mut before: Balances, log: &[(SimTime, Event)]) -> Balances {
    let mut sinks = 0;
    let total = |v: &Balances| v.people.values().chain(v.firms.values()).sum::<i64>();
    let initial = total(&before);
    for (_, ev) in log {
        let Event::Effects { id, effects, .. } = ev else {
            panic!("unexpected event")
        };
        let mut transfers = vec![];
        let mut receipts = 0;
        for (who, d) in effects {
            if let Delta::Pilot { business, record } = d {
                assert_eq!(id, who);
                receipts += 1;
                let mut debit = 0;
                let mut credit = 0;
                match record.as_ref() {
                    Record::Launch { terms } => {
                        sinks += terms.setup_minor;
                        credit -= terms.setup_minor;
                    }
                    Record::Sale {
                        price_minor,
                        commission_minor,
                        tax_minor,
                    } => {
                        assert_eq!(*commission_minor, (*price_minor * 2 + 50) / 100);
                        assert_eq!(*tax_minor, (*price_minor * 5 + 50) / 100);
                        debit = *price_minor;
                        credit = debit - commission_minor - tax_minor;
                        sinks += commission_minor + tax_minor;
                    }
                    Record::Other {
                        seller,
                        price_minor,
                    } => {
                        debit = *price_minor;
                        match seller {
                            Alternative::Product { business, .. } => {
                                *before.firms.get_mut(business).unwrap() += debit;
                                *before.ordinary.get_mut(business).unwrap() += debit;
                                transfers.push((
                                    *who,
                                    Delta::Sale {
                                        business: *business,
                                        amount_minor: debit,
                                    },
                                ));
                            }
                            Alternative::Outside {} => sinks += debit,
                        }
                    }
                    Record::Stop | Record::Refuse => {}
                }
                if credit != 0 {
                    *before.firms.get_mut(business).unwrap() += credit;
                    transfers.push((
                        *who,
                        Delta::BusinessCash {
                            id: *business,
                            amount: credit,
                        },
                    ));
                }
                if debit != 0 {
                    *before.people.get_mut(who).unwrap() -= debit;
                    transfers.push((*who, Delta::Cash { amount: -debit }));
                }
            }
        }
        assert_eq!(receipts, 1);
        let actual: Vec<_> = effects
            .iter()
            .filter(|(_, d)| {
                matches!(
                    d,
                    Delta::Cash { .. } | Delta::BusinessCash { .. } | Delta::Sale { .. }
                )
            })
            .cloned()
            .collect();
        assert_eq!(actual, transfers);
        assert_eq!(total(&before) + sinks, initial);
    }
    before
}

#[test]
#[should_panic(expected = "assertion `left == right` failed")]
fn negative_control_one_extra_kopiyka_fails_reconciliation() {
    let mut s = prepared(19001);
    let t = launch(&mut s);
    let before = balances(&s);
    s.city_pilot(1, buy(&t, 3)).unwrap();
    let mut ev = s.store.load_events().unwrap().pop().unwrap();
    if let Event::Effects { effects, .. } = &mut ev.1 {
        effects.push((3, Delta::Cash { amount: -1 }));
    }
    reconcile(before, &[ev]);
}

struct Folder(PathBuf);
impl Folder {
    fn new(name: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("trial19-{}-{name}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        Self(dir)
    }
}
impl Drop for Folder {
    fn drop(&mut self) {
        std::fs::remove_dir_all(&self.0).unwrap();
    }
}

#[test]
fn saved_replay_rejects_a_second_receipt_and_a_one_cent_change() {
    let dir = Folder::new("tampered-sale");
    let mut s = prepared(19001);
    let terms = launch(&mut s);
    s.city_pilot(1, buy(&terms, 3)).unwrap();
    for (case, sql) in [
        ("duplicate", "INSERT INTO events(t,kind,subject,payload)
            SELECT t,kind,subject,payload FROM events ORDER BY seq DESC LIMIT 1"),
        ("cent", "UPDATE events SET payload=json_set(payload,'$.effects[1][1].amount',
            json_extract(payload,'$.effects[1][1].amount')-1)
            WHERE seq=(SELECT max(seq) FROM events)"),
    ] {
        let copy = dir.0.join(format!("{case}.db"));
        s.fork(&copy, None).unwrap();
        let clean = Sim::open_saved(&copy, pack(), brain()).unwrap();
        assert_eq!(clean.world.digest(), s.world.digest());
        drop(clean);
        let db = rusqlite::Connection::open(&copy).unwrap();
        assert_eq!(db.execute(sql, []).unwrap(), 1);
        drop(db);
        let err = Sim::open_saved(&copy, pack(), brain())
            .err()
            .expect("corrupt receipt accepted");
        assert!(err.to_string().contains("квитанции"), "{case}: {err:#}");
    }
}

#[test]
fn old_and_new_log_replay_and_export_for_browser() {
    let dir = Folder::new("roundtrip");
    let mut s = prepared(19001);
    let output = std::env::var_os("AIWORLD_19_EXPORT").map(PathBuf::from);
    let path = output.as_deref().unwrap_or(&dir.0);
    if output.is_some() {
        std::fs::create_dir(path).unwrap();
    }
    let ready = dir.0.join("old.db");
    s.fork(&path.join("start.db"), None).unwrap();
    s.fork(&ready, None).unwrap();
    let mut no = Sim::open(&ready, pack(), brain()).unwrap();
    assert_eq!(s.world.digest(), no.world.digest());
    let t = launch(&mut s);
    launch(&mut no);
    no.city_pilot(1, response(3, Bid::Refuse {})).unwrap();
    assert_eq!(no.world.pilots.get(1).unwrap().first, None);
    no.fork(&path.join("refusal.db"), None).unwrap();
    s.fork(&path.join("launched.db"), None).unwrap();
    s.city_pilot(1, buy(&t, 3)).unwrap();
    s.fork(&path.join("sale.db"), None).unwrap();
    let sale = dir.0.join("resume.db");
    s.fork(&sale, None).unwrap();
    let mut reopened = Sim::open(&sale, pack(), brain()).unwrap();
    assert_eq!(s.world.digest(), reopened.world.digest());
    blocked(&mut reopened, buy(&t, 3));
    let until = s.world.now.plus_days(33);
    drop(reopened);
    let mut replay = Sim::open(&sale, pack(), brain()).unwrap();
    s.run_until(until).unwrap();
    replay.run_until(until).unwrap();
    assert_eq!(s.world.digest(), replay.world.digest());
    assert_eq!(s.world.pilots.get(1).unwrap().sold, 1);
}

fn pairs(seeds: std::ops::RangeInclusive<u64>) {
    let mut served = 0;
    let mut no_sales = 0;
    let mut losses = 0;
    let mut no_launch = 0;
    let mut answers = 0;
    let mut changes = vec![];
    let mut after_month = vec![];
    for seed in seeds {
        let folder = Folder::new(&seed.to_string());
        let mut off = prepared(seed);
        let db = folder.0.join("on.db");
        off.fork(&db, None).unwrap();
        let mut on = Sim::open(&db, pack(), brain()).unwrap();
        assert_eq!(off.world.digest(), on.world.digest());
        let before = balances(&off);
        let n = off.store.load_events().unwrap().len();
        let published = off.world.initiatives.items[&1].card.stage == Stage::Published;
        let can_launch = proposals(&on, &on.world.businesses[&1]).next().is_some();
        if can_launch {
            let t = launch(&mut on);
            // Equal blocks: one refusal, one alternative and 0..3 explicit orders.
            // These are authored choices, not autonomous customer traffic.
            blocked(&mut off, response(3, Bid::Refuse {}));
            on.city_pilot(1, response(3, Bid::Refuse {})).unwrap();
            let q = tutors(&on).remove(0);
            blocked(
                &mut off,
                response(
                    4,
                    Bid::Tutor {
                        seller: q.seller,
                        price_minor: q.price_minor,
                    },
                ),
            );
            on.city_pilot(
                1,
                response(
                    4,
                    Bid::Tutor {
                        seller: q.seller,
                        price_minor: q.price_minor,
                    },
                ),
            )
            .unwrap();
            let count = (seed - 1) as u32 % 4;
            for who in 5..5 + count {
                blocked(&mut off, buy(&t, who));
                on.city_pilot(1, buy(&t, who)).unwrap();
            }
            let x = on.world.pilots.get(1).unwrap();
            assert_eq!(u32::from(x.sold), count);
            assert_eq!(x.first.is_some(), count > 0);
            assert_eq!(
                x.net_minor(),
                on.world.businesses[&1].cash_minor - before.firms[&1]
            );
            assert_eq!(on.world.businesses[&1].sales_month, 0);
            answers += count + 2;
            served += count;
            no_sales += u32::from(count == 0);
        } else {
            no_launch += 1;
        }
        let log = on.store.load_events().unwrap();
        assert_eq!(reconcile(before, &log[n..]), balances(&on));
        let replay = Sim::open(&db, pack(), brain()).unwrap();
        assert_eq!(on.world.digest(), replay.world.digest());
        let delta = on.world.businesses[&1].cash_minor - off.world.businesses[&1].cash_minor;
        losses += u32::from(delta < 0);
        changes.push(delta);
        drop(replay);
        let until = off.world.now.plus_days(33);
        let count = on.world.pilots.get(1).map(|x| x.sold);
        off.run_until(until).unwrap();
        on.run_until(until).unwrap();
        assert!(off.world.pilots.is_empty());
        assert_eq!(on.world.pilots.get(1).map(|x| x.sold), count);
        after_month.push(on.world.businesses[&1].cash_minor - off.world.businesses[&1].cash_minor);
        println!(
            "19-pair seed={seed} published={published} launch={can_launch} delta={delta} rows={}",
            log.len() - n
        );
    }
    changes.sort_unstable();
    after_month.sort_unstable();
    println!("19-month {after_month:?}");
    println!(
        "19-summary n={} no_launch={no_launch} answers={answers} sold={served} no_sales={no_sales} losses={losses} changes={changes:?}",
        changes.len()
    );
    assert!(served > 0 && no_sales > 0);
}

#[test]
fn development_pairs() {
    pairs(19001..=19008);
}

#[test]
fn ordinary_checkout_at_the_host_is_not_a_second_checkout() {
    let mut s = prepared(19001);
    let t = launch(&mut s);
    judged(
        &mut s,
        1,
        Primitive::AddProduct {
            business: 1,
            name: "Соседнее занятие".into(),
            category: "tutor_hour_university".into(),
            price_uah: 399.99,
            quality: 0.5,
        },
    );
    let q = alternatives(&s, &s.world.businesses[&1])
        .0
        .into_iter()
        .find(|q| q.name.contains("Соседнее"))
        .unwrap();
    let before = balances(&s);
    s.city_pilot(
        1,
        response(
            3,
            Bid::Tutor {
                seller: q.seller,
                price_minor: q.price_minor,
            },
        ),
    )
    .unwrap();
    blocked(&mut s, buy(&t, 3));
    assert_eq!(
        s.world.businesses[&1].cash_minor,
        before.firms[&1] + q.price_minor
    );
    assert_eq!(s.world.businesses[&1].sales_month, q.price_minor);
    assert_eq!(
        s.world.residents[&3].cash_minor,
        before.people[&3] - q.price_minor
    );
    assert_eq!(s.world.pilots.get(1).unwrap().sold, 0);
}

#[test]
fn write_failure_cannot_spend_or_reserve() {
    let folder = Folder::new("write-error");
    let db = folder.0.join("db");
    prepared(19001).fork(&db, None).unwrap();
    let mut s = Sim::open(&db, pack(), brain()).unwrap();
    let t = launch(&mut s);
    let external = rusqlite::Connection::open(&db).unwrap();
    external
        .execute_batch(
            "CREATE TRIGGER simulated_disk_error BEFORE INSERT ON events
       BEGIN SELECT RAISE(ABORT, 'simulated insert failure'); END;",
        )
        .unwrap();
    blocked(&mut s, buy(&t, 3));
    external
        .execute_batch("DROP TRIGGER simulated_disk_error;")
        .unwrap();
    s.city_pilot(1, buy(&t, 3)).unwrap();
    assert_eq!(s.world.pilots.get(1).unwrap().sold, 1);
}

#[test]
fn high_tax_cannot_turn_a_receipt_into_an_extra_charge() {
    let mut s = prepared(19001);
    s.pack.social.business_tax_rate = 0.98;
    let infl = s.pack.inflation_at(s.world.now);
    let c = s
        .pack
        .taxonomy
        .iter_mut()
        .find(|c| c.id == "tutor_hour_university")
        .unwrap();
    c.median_uah = 1.25 / infl;
    c.tradable = 1.;
    c.quality_elasticity = 0.;
    // 125 × 2% and 125 × 98% both round up: 3 + 123 = 126.
    let q = proposals(&s, &s.world.businesses[&1]).next();
    assert!(q.is_none(), "{q:?}");
}

#[test]
fn large_market_keeps_only_the_cheapest_twenty_four() {
    let mut s = prepared(19001);
    let standard = s.world.businesses[&2].clone();
    let mut lesson = standard.products.last().unwrap().clone();
    lesson.price_minor = 10_000;
    for id in 3..=5002 {
        let mut firm = standard.clone();
        firm.id = id;
        firm.products = vec![lesson.clone()];
        s.world.businesses.insert(id, firm);
    }
    let (choices, count) = alternatives(&s, &s.world.businesses[&1]);
    assert!(count >= 5003);
    assert_eq!(choices.len(), 24);
    for (i, q) in choices.iter().enumerate() {
        assert_eq!(
            q.seller,
            Alternative::Product {
                business: i as u32 + 3,
                product: lesson.id
            }
        );
    }
}

#[test]
fn held_out_pairs() {
    pairs(19101..=19124);
}
