use super::*;
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Tier,
    pack::Pack,
    sim::Sim,
};
use ideas::{Action as Idea, Record, Stage, Track};

fn world() -> World {
    let pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    let mut w = Sim::create(
        Path::new(":memory:"),
        pack,
        46001,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap()
    .world;
    w.now = SimTime::from_ymd(2019, 2, 1);
    w
}

fn step(who: u32, primitive: Primitive, effects: Vec<Delta>) -> Event {
    let mut a = ResolvedAction::new(primitive);
    a.note = "PRIVATE".into();
    a.ok = true;
    a.effects = effects.into_iter().map(|d| (who, d)).collect();
    Event::ActionResolved {
        id: who,
        intent: "PRIVATE".into(),
        actions: vec![a],
    }
}

fn idea(w: &mut World, id: u32, stage: Stage, at: SimTime) -> Event {
    let card = ideas::Card {
        id,
        stage,
        title: "Смета двора".into(),
        owner: 1,
        partner: Some(2),
        invite: None,
        need: "PRIVATE".into(),
        method: "PRIVATE".into(),
        field: "math".into(),
        track: Track::Research,
        parent: None,
        created: at.plus_days(-1),
        updated: at,
        attempts: 4,
        fee_uah: 0,
        users: 0,
        owner_work: true,
        partner_work: true,
    };
    let record = Record::Save { card, step: None };
    w.initiatives.apply(1, at, &record);
    step(
        1,
        Primitive::Initiative {
            action: Idea::Publish { id, fee_uah: 0 },
        },
        vec![Delta::Initiative {
            record: Box::new(record),
        }],
    )
}

fn adoption(who: u32, id: u32) -> Event {
    step(
        who,
        Primitive::Initiative {
            action: Idea::Adopt { id },
        },
        vec![Delta::Initiative {
            record: Box::new(Record::Use { id }),
        }],
    )
}

fn stamp(at: SimTime, seq: i64) -> Stamp {
    Stamp { at, seq }
}

#[test]
fn a_hundred_ordinary_events_and_one_adoption() {
    let mut w = world();
    let at = w.now;
    idea(&mut w, 10, Stage::Published, at.plus_days(-10));
    w.initiatives.apply(3, at, &Record::Use { id: 10 });
    let mut d = Digest::new(&w, 7);
    for i in 1..=100 {
        d.observe(
            stamp(at, i),
            step(
                1,
                Primitive::Post {
                    text: "Уже применили".into(),
                    topic: "PRIVATE".into(),
                },
                vec![Delta::Post {
                    id: i as u32,
                    text: "PRIVATE".into(),
                    topic: "PRIVATE".into(),
                    likes: 1000000,
                    comments: 100,
                    new_followers: 99,
                }],
            ),
        );
    }
    assert!(d.cards().is_empty());
    d.observe(stamp(at, 101), adoption(3, 10));
    d.observe(stamp(at, 102), adoption(3, 10));
    let cards = d.cards();
    assert_eq!(cards.len(), 1);
    assert_eq!(cards[0]["adopters"], 1);
    assert_eq!(cards[0]["sources"].as_array().unwrap().len(), 1);
    assert_eq!(cards[0]["sources"][0]["seq"], "101");
    assert!(!cards[0].to_string().contains("PRIVATE"));
}

#[test]
fn failed_mismatched_draft_future_and_wrong_actor_never_count() {
    let mut w = world();
    let at = w.now;
    idea(&mut w, 1, Stage::Published, at);
    let draft = idea(&mut w, 2, Stage::Draft, at);
    for id in [1, 2] {
        w.initiatives.apply(3, at, &Record::Use { id });
    }
    let mut d = Digest::new(&w, 7);
    let mut bad = adoption(3, 1);
    if let Event::ActionResolved { actions, .. } = &mut bad {
        actions[0].ok = false;
    }
    d.observe(stamp(at, 1), bad);
    d.observe(stamp(at, 2), draft);
    d.observe(stamp(at, 3), adoption(3, 2));
    d.observe(stamp(at, 4), adoption(8, 1));
    d.observe(stamp(at.plus_days(1), 5), adoption(3, 1));
    d.observe(stamp(at.plus_days(-1), 6), adoption(3, 1));
    d.observe(
        stamp(at, 7),
        step(
            3,
            Primitive::Initiative {
                action: Idea::Adopt { id: 2 },
            },
            vec![Delta::Initiative {
                record: Box::new(Record::Use { id: 1 }),
            }],
        ),
    );
    assert!(d.cards().is_empty());
}

#[test]
fn same_titles_compete_by_public_fact_and_reach_not_post_frequency() {
    let mut w = world();
    let at = w.now;
    let events: Vec<_> = (1..=8)
        .map(|id| idea(&mut w, id, Stage::Published, at))
        .collect();
    for who in 3..=12 {
        w.initiatives.apply(who, at, &Record::Use { id: 1 });
    }
    w.initiatives.apply(3, at, &Record::Use { id: 2 });
    let mut d = Digest::new(&w, 7);
    for ev in events {
        d.observe(stamp(at, 10), ev);
    }
    for who in 3..=12 {
        d.observe(stamp(at, 10 + i64::from(who)), adoption(who, 1));
    }
    d.observe(stamp(at, 23), adoption(3, 2));
    let cards = d.cards();
    assert_eq!(cards, d.cards());
    assert_eq!(
        cards
            .iter()
            .map(|c| c["id"].as_u64().unwrap())
            .collect::<Vec<_>>(),
        vec![1, 2, 3, 4, 5]
    );
    assert_eq!(cards[0]["adopters"], 10);
    assert_eq!(cards[2]["adopters"], 0);
}

#[test]
fn calendar_bounds_sql_repeat_and_corrupt_rows() {
    let mut w = world();
    let at = w.now;
    let jan26 = SimTime::from_ymd(2019, 1, 26);
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("journal.db");
    let store = aiworld_core::store::Store::create(&path).unwrap();
    for (i, t) in [SimTime(jan26.0 - 1), jan26, SimTime(at.0 + 1), at]
        .into_iter()
        .enumerate()
    {
        store
            .append(t, &idea(&mut w, i as u32 + 1, Stage::Published, t))
            .unwrap();
    }
    let a = read(&w, &path, 7, None).unwrap();
    assert_eq!(a["start"], "2019-01-26 00:00");
    assert_eq!(a["cards"].as_array().unwrap().len(), 2);
    assert_eq!(a["cards"][0]["id"], 4);
    assert_eq!(
        read(&w, &path, 30, None).unwrap()["cards"]
            .as_array()
            .unwrap()
            .len(),
        3
    );
    assert_eq!(read(&w, &path, 7, None).unwrap(), a);
    assert_eq!(store.load_events().unwrap().len(), 4);
    let c = rusqlite::Connection::open(&path).unwrap();
    c.execute("UPDATE events SET kind='effects' WHERE seq=2", [])
        .unwrap();
    assert!(read(&w, &path, 7, None).is_err());
    c.execute("UPDATE events SET payload='broken' WHERE seq=2", [])
        .unwrap();
    assert!(read(&w, &path, 7, None).is_err());
}

#[test]
fn review_is_not_adoption_and_either_author_can_withdraw() {
    let mut w = world();
    let at = w.now;
    let publish = idea(&mut w, 1, Stage::Published, at.plus_days(-3));
    let mut events = vec![(stamp(at.plus_days(-3), 1), publish)];
    let research = [
        (
            1,
            discovery::Action::Register {
                id: 1,
                domain: discovery::Domain::Education,
                sources: vec![],
                opposes: None,
            },
            json!({"registered":{"paper":{"id":1,"published":at.plus_days(-3),"owner":1,"partner":2,"domain":"education",
            "sources":[],"opposes":null,"origin":null},"sound":true}}),
        ),
        (
            3,
            discovery::Action::Review {
                id: 1,
                method: discovery::Method::Critique,
            },
            json!({"reviewed":{"id":1,"method":"critique","result":"contradicts"}}),
        ),
        (
            2,
            discovery::Action::Withdraw { id: 1 },
            json!({"withdrawn":{"id":1}}),
        ),
    ];
    for (i, (who, action, change)) in research.into_iter().enumerate() {
        let t = at.plus_days(i as i64 - 2);
        let e: discovery::Event =
            serde_json::from_value(json!({"at":t,"who":who,"change":change})).unwrap();
        w.discovery.record(e.clone()).unwrap();
        events.push((
            stamp(t, 2 + i as i64),
            step(
                who,
                Primitive::Discovery { action },
                vec![Delta::Discovery { event: Box::new(e) }],
            ),
        ));
    }
    let mut d = Digest::new(&w, 7);
    for (stamp, ev) in events {
        d.observe(stamp, ev);
    }
    let c = &d.cards()[0];
    assert_eq!(c["adopters"], 0);
    assert_eq!(c["sources"][2]["fact"], "reviewed");
    assert_eq!(c["sources"][3]["fact"], "withdrawn");
    for forbidden in [
        "contradicts",
        "sound",
        "PRIVATE",
        "who",
        "owner",
        "my_review",
    ] {
        assert!(!c.to_string().contains(forbidden));
    }
}

fn firm(w: &mut World, at: SimTime) {
    w.apply(
        at,
        &step(
            1,
            Primitive::StartBusiness {
                name: "Клуб".into(),
                archetype: "education".into(),
                pitch: "PRIVATE".into(),
                capital_uah: 100.,
            },
            vec![
                Delta::FoundBusiness {
                    id: 1,
                    name: "Клуб".into(),
                    archetype: "education".into(),
                    pitch: "PRIVATE".into(),
                    fit: 0.5,
                    capital_minor: 10000,
                    city: "kyiv".into(),
                    district: "podilskyi".into(),
                    target_staff: 2,
                    wage_minor: 1000,
                },
                Delta::AddProduct {
                    business: 1,
                    id: 9,
                    name: "Урок".into(),
                    category: "lesson".into(),
                    price_minor: 100,
                    quality: 0.5,
                },
            ],
        ),
    );
}

#[test]
fn changes_of_price_and_actual_purchases_are_distinct() {
    let mut w = world();
    let at = w.now;
    firm(&mut w, at.plus_days(-20));
    w.now = at;
    let mut d = Digest::new(&w, 7);
    let price = step(
        1,
        Primitive::SetPrice {
            business: 1,
            product: "9".into(),
            price_uah: 3.,
        },
        vec![Delta::SetPrice {
            business: 1,
            product: 9,
            price_minor: 300,
        }],
    );
    let buy = Primitive::Buy {
        category: "lesson".into(),
        tier: Tier::Standard,
        seller: Some(1),
    };
    let sale = Delta::Sale {
        business: 1,
        amount_minor: 300,
    };
    d.observe(stamp(at, 1), step(2, buy.clone(), vec![sale.clone()]));
    assert!(d.cards().is_empty());
    d.observe(stamp(at, 2), price);
    assert_eq!(d.cards()[0]["buyers"], 0);
    d.observe(
        stamp(at, 3),
        step(2, buy, vec![sale, Delta::Cash { amount: -300 }]),
    );
    let c = &d.cards()[0];
    assert_eq!(c["buyers"], 1);
    assert_eq!(c["sources"][0]["product"], 9);
    assert_eq!(c["sources"][1]["fact"], "purchase");
    assert_eq!(c["sources"][1]["product"], Value::Null);
}

#[test]
fn only_measured_profit_reversal_uses_old_statement_as_context() {
    let mut w = world();
    let at = w.now;
    firm(&mut w, at.plus_days(-60));
    w.now = at;
    let report = |profit_minor| Event::BusinessMonthly {
        id: 1,
        revenue_minor: 800,
        costs_minor: 800 - profit_minor,
        profit_minor,
        wages: vec![(3, 10), (3, 10), (4, 0)],
        dividends: vec![],
        reputation_d: 0.,
    };
    for (before, after, result) in [(-100, 100, "profit"), (100, -100, "loss")] {
        let mut d = Digest::new(&w, 7);
        d.observe(stamp(at.plus_days(-31), 1), report(before));
        assert!(d.cards().is_empty());
        d.observe(stamp(at, 2), report(after));
        let c = &d.cards()[0];
        assert_eq!(c["paid"], 1);
        assert_eq!(c["sources"][1]["fact"], result);
    }
}

#[test]
fn pilot_sale_and_stop_do_not_imply_adoption_or_count_refusal() {
    let mut w = world();
    let at = w.now;
    firm(&mut w, at.plus_days(-15));
    idea(&mut w, 7, Stage::Published, at.plus_days(-10));
    let terms = pilot::Terms {
        idea: 7,
        owner: 1,
        price_minor: 300,
        setup_minor: 120,
        commission_minor: 10,
        tax_minor: 15,
        seats: 3,
    };
    let mut events = vec![];
    for (i, (id, rec)) in [
        (1, pilot::Record::Launch { terms }),
        (2, pilot::Record::Refuse),
        (
            3,
            pilot::Record::Sale {
                price_minor: 300,
                commission_minor: 10,
                tax_minor: 15,
            },
        ),
        (1, pilot::Record::Stop),
    ]
    .into_iter()
    .enumerate()
    {
        let t = at.plus_days(i as i64 - 3);
        let ev = Event::Effects {
            id,
            cause: "PRIVATE".into(),
            effects: vec![(
                id,
                Delta::Pilot {
                    business: 1,
                    record: Box::new(rec),
                },
            )],
        };
        w.apply(t, &ev);
        events.push((stamp(t, i as i64 + 1), ev));
    }
    w.now = at;
    let mut d = Digest::new(&w, 7);
    for (stamp, ev) in events {
        d.observe(stamp, ev);
    }
    let c = &d.cards()[0];
    assert_eq!(c["id"], 7);
    assert_eq!(c["attendees"], 1);
    assert_eq!(c["adopters"], 0);
    assert_eq!(c["sources"][2]["fact"], "stopped");
}

#[test]
fn skills_require_matching_sessions_and_a_group() {
    use aiworld_core::life::{Change, Entry, Skill};
    let mut w = world();
    let at = w.now;
    idea(&mut w, 1, Stage::Published, at);
    for who in 1..8 {
        w.initiatives.apply(who, at, &Record::Use { id: 1 });
    }
    let mut d = Digest::new(&w, 7);
    for (who, key, change) in [
        (1, "math", 1.),
        (2, "math", 1.),
        (3, "math", 0.3),
        (4, "math", -1.),
        (5, "art", 1.),
        (6, "math", 0.),
    ] {
        let mut ev = adoption(who, 1);
        if let Event::ActionResolved { actions, .. } = &mut ev {
            actions[0].effects.push((
                who,
                Delta::Life {
                    record: Box::new(Change::Session {
                        entry: Entry {
                            at,
                            activity: "experience".into(),
                            subject: key.into(),
                            note: "PRIVATE".into(),
                            change,
                            minutes: 60,
                        },
                        skill: Some(Skill::default()),
                        strain: 0.,
                        social: 0.,
                    }),
                },
            ));
        }
        d.observe(stamp(at, i64::from(who)), ev);
        if who < 3 {
            assert!(d.cards().is_empty());
        }
        if (3..6).contains(&who) {
            assert!(d.cards()[0]["skill"].is_null());
        }
    }
    let c = &d.cards()[0];
    assert_eq!(c["adopters"], 4);
    assert_eq!(c["skill"], json!({"measured":3,"up":1,"down":1}));
    assert!(!c.to_string().contains("PRIVATE"));
}

#[test]
fn public_offer_and_sale_without_expansion_do_not_fabricate_a_product() {
    let mut w = world();
    let at = w.now;
    firm(&mut w, at.plus_days(-7));
    w.now = at;
    let mut d = Digest::new(&w, 7);
    let ask = Delta::FundingAsk {
        id: 1,
        amount_minor: 10000,
        equity_pct: 0.1,
    };
    d.observe(
        stamp(at, 1),
        step(
            2,
            Primitive::Invest {
                business: 1,
                amount_uah: 100.,
            },
            vec![ask.clone()],
        ),
    );
    assert!(d.cards().is_empty());
    d.observe(
        stamp(at, 2),
        step(
            1,
            Primitive::SeekFunding {
                business: 1,
                amount_uah: 100.,
                equity_pct: 10.,
            },
            vec![ask],
        ),
    );
    let c = &d.cards()[0];
    assert_eq!(c["sources"][0]["fact"], "offer");
    assert_eq!(c["buyers"], 0);
    assert_eq!(c["sources"].as_array().unwrap().len(), 1);
}

#[test]
fn five_popular_uses_cannot_hide_every_reversal() {
    let mut w = world();
    let at = w.now;
    for id in 1..=7 {
        idea(&mut w, id, Stage::Published, at);
    }
    let mut d = Digest::new(&w, 7);
    for id in 1..=5 {
        let s = d.stories.entry(Key::Idea(id)).or_default();
        s.adopters.extend(3..=12);
        s.add(stamp(at, i64::from(id)), Adopted);
        s.add(stamp(at, 1), Published);
    }
    assert_eq!(d.cards().len(), 5);
    for id in [6, 7] {
        d.stories
            .entry(Key::Idea(id))
            .or_default()
            .add(stamp(at, i64::from(id)), Withdrawn);
    }
    let cards = d.cards();
    assert_eq!(cards.len(), 5);
    assert_eq!(cards[4]["id"], 7);
    assert_eq!(cards[4]["sources"][0]["fact"], "withdrawn");
    assert!(cards[..4].iter().all(|c| c["adopters"] == 10));
}
