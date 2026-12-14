use aiworld_core::{
    discovery::{Action, Cost, Discovery, Domain, Event, Method, Observation, Status},
    events::Event as WorldEvent,
    initiatives::{Action as Initiative, Card, Record, Stage, Track},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use serde_json::json;
use std::path::Path;

fn start() -> Sim {
    let pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(Path::new(":memory:"), pack, 33, 24, brain).unwrap();
    for r in s.world.residents.values_mut() {
        r.born = SimTime::from_ymd(1990, 1, 1);
        r.cash_minor = 1_000_000;
        r.skill = 100.;
        r.body.energy = 100.;
        r.traits.conscientiousness = 1.;
    }
    s
}

// For graph tests, install the same publication record the existing judge would emit.
fn paper(w: &mut World, id: u32, owner: u32) -> &mut Card {
    let card = Card {
        id,
        owner,
        partner: None,
        invite: None,
        title: format!("Работа {id}"),
        need: "Сделать поездку тише".into(),
        method: "Сравнить маршруты".into(),
        field: "transport".into(),
        track: Track::Research,
        parent: None,
        stage: Stage::Published,
        created: w.now,
        updated: w.now,
        attempts: 3,
        fee_uah: 0,
        users: 0,
        owner_work: true,
        partner_work: false,
    };
    w.initiatives
        .apply(owner, w.now, &Record::Save { card, step: None });
    &mut w.initiatives.items.get_mut(&id).unwrap().card
}

fn register(id: u32, sources: &[u32]) -> Action {
    Action::Register {
        id,
        domain: Domain::Transit,
        sources: sources.to_vec(),
        opposes: None,
    }
}
fn review(id: u32) -> Action {
    Action::Review {
        id,
        method: Method::Replicate,
    }
}
fn critique(id: u32) -> Action {
    Action::Review {
        id,
        method: Method::Critique,
    }
}

fn accept(b: &mut Discovery, w: &mut World, who: u32, a: Action) -> Event {
    let e = b.validate(w, who, 120, &a).unwrap();
    b.record(e.clone()).unwrap();
    w.apply(
        w.now,
        &WorldEvent::Effects {
            id: who,
            cause: "discovery".into(),
            effects: e.debits(),
        },
    );
    e
}

fn publish(b: &mut Discovery, w: &mut World, id: u32, owner: u32, sources: &[u32]) {
    paper(w, id, owner);
    accept(b, w, owner, register(id, sources));
}

fn confirm(b: &mut Discovery, w: &mut World, id: u32, reviewers: [u32; 2]) {
    for who in reviewers {
        accept(b, w, who, review(id));
    }
    assert_eq!(b.view(1, w.now).findings[&id].status, Status::Confirmed);
}

#[test]
fn real_research_publication_is_not_yet_a_discovery() {
    let mut sim = start();
    let mut book = Discovery::default();
    let act = |s: &mut Sim, day, action| {
        s.world.now = s.world.start.plus_days(day);
        s.world.residents.get_mut(&1).unwrap().body.energy = 100.;
        assert!(
            s.act_now(
                1,
                "research",
                vec![Primitive::Initiative { action }],
                s.world.now
            )
            .unwrap()[0]
                .ok
        );
    };
    act(
        &mut sim,
        0,
        Initiative::Propose {
            title: "Тихий маршрут".into(),
            need: "Меньше шума".into(),
            method: "Сравнить остановки".into(),
            field: "transport".into(),
            track: Track::Research,
            invite: None,
            parent: None,
        },
    );
    for day in 1..=9 {
        if sim.world.initiatives.items[&1].card.stage == Stage::Ready {
            break;
        }
        act(
            &mut sim,
            day,
            Initiative::Work {
                id: 1,
                note: format!("Участок {day}"),
            },
        );
    }
    assert!(
        book.validate(&sim.world, 1, 120, &register(1, &[]))
            .is_err()
    );
    act(&mut sim, 10, Initiative::Publish { id: 1, fee_uah: 0 });
    assert!(
        book.validate(&sim.world, 2, 120, &register(1, &[]))
            .is_err()
    );
    let event = accept(&mut book, &mut sim.world, 1, register(1, &[]));
    assert_eq!(
        event.cost(),
        Cost {
            minutes: 30,
            minor: 2_000,
            energy: 3
        }
    );
    let view = book.view(2, sim.world.now);
    assert_eq!(view.findings[&1].status, Status::Unverified);
    assert_eq!(view.findings[&1].paper.published, sim.world.now);
    assert_eq!(view.bonus_bps(Domain::Transit), 0);
    assert!(book.validate(&sim.world, 2, 120, &review(1)).is_ok());
    assert!(book.validate(&sim.world, 2, 60, &critique(1)).is_ok());
}

#[test]
fn rejects_cycles_missing_sources_duplicates_and_time_travel() {
    let mut w = start().world;
    let mut b = Discovery::default();
    assert!(b.validate(&w, 1, 120, &register(1, &[])).is_err());
    paper(&mut w, 1, 1).track = Track::Civic;
    assert!(b.validate(&w, 1, 120, &register(1, &[])).is_err());
    let now = w.now;
    let c = &mut w.initiatives.items.get_mut(&1).unwrap().card;
    c.track = Track::Research;
    c.updated = now.plus_minutes(1);
    assert!(b.validate(&w, 1, 120, &register(1, &[])).is_err());
    paper(&mut w, 2, 2);
    w.now = now.plus_minutes(1);
    for bad in [vec![1], vec![42], vec![2], vec![1, 2, 3, 4, 5]] {
        assert!(b.validate(&w, 1, 120, &register(1, &bad)).is_err());
    }
    accept(&mut b, &mut w, 1, register(1, &[]));
    // A source available now still cannot support a paper published before it.
    assert!(b.validate(&w, 2, 120, &register(2, &[1])).is_err());
    paper(&mut w, 3, 3);
    assert!(b.validate(&w, 3, 120, &register(3, &[1, 1])).is_err());
    accept(&mut b, &mut w, 3, register(3, &[1]));
    w.now = w.now.plus_days(1);
    assert!(b.validate(&w, 1, 120, &register(1, &[3])).is_err());
    paper(&mut w, 4, 4).parent = Some(5);
    paper(&mut w, 5, 5).parent = Some(4);
    assert!(b.validate(&w, 4, 120, &register(4, &[])).is_err());
    assert!(b.view(1, now).findings.is_empty());
    assert_eq!(b.events().len(), 2);
    let mut damaged = serde_json::to_value(&b).unwrap();
    damaged[0]["change"]["registered"]["paper"]["sources"] = json!([3]);
    assert!(serde_json::from_value::<Discovery>(damaged).is_err());
}

#[test]
fn only_independent_checks_count_not_five_retellings() {
    let mut w = start().world;
    let mut b = Discovery::default();
    paper(&mut w, 11, 1).partner = Some(2);
    accept(&mut b, &mut w, 1, register(11, &[]));
    for (owner, id) in [(3, 1), (4, 3), (5, 5), (6, 6), (7, 7)] {
        paper(&mut w, id, owner).parent = Some(11);
        accept(&mut b, &mut w, owner, register(id, &[]));
    }
    let view = b.view(8, w.now);
    assert_eq!(view.findings[&1].paper.sources, vec![11]);
    assert_eq!(view.findings[&11].supporting, 0);
    confirm(&mut b, &mut w, 11, [8, 9]);
    w.now = w.now.plus_days(1);
    for who in [1, 2, 3, 8] {
        assert!(b.validate(&w, who, 120, &critique(11)).is_err());
    }
    assert!(b.validate(&w, 8, 120, &review(1)).is_err());
    assert!(b.validate(&w, 1, 120, &review(3)).is_err());
    confirm(&mut b, &mut w, 1, [10, 11]);
    confirm(&mut b, &mut w, 3, [12, 13]);
    publish(&mut b, &mut w, 4, 16, &[3, 1]);
    confirm(&mut b, &mut w, 4, [14, 15]);
    let view = b.view(15, w.now);
    assert_eq!(view.findings[&11].supporting, 2);
    assert_eq!(view.bonus_bps(Domain::Transit), 0);
}

#[test]
fn cost_availability_daily_limit_and_inconclusive_results() {
    let mut w = start().world;
    let mut b = Discovery::default();
    publish(&mut b, &mut w, 20, 1, &[]);
    publish(&mut b, &mut w, 11, 2, &[]);
    assert!(b.validate(&w, 8, 119, &review(20)).is_err());
    for (skill, cash, energy, alive) in [
        (0., 12000, 100., true),
        (100., 11999, 100., true),
        (100., 12000, 21., true),
        (100., 12000, 100., false),
    ] {
        let mut short = w.clone();
        let r = short.residents.get_mut(&8).unwrap();
        (r.skill, r.cash_minor, r.body.energy, r.alive) = (skill, cash, energy, alive);
        assert!(b.validate(&short, 8, 120, &review(20)).is_err());
    }
    let e = accept(&mut b, &mut w, 8, review(20));
    assert_eq!(
        e.cost(),
        Cost {
            minutes: 120,
            minor: 12_000,
            energy: 12
        }
    );
    assert_eq!(w.residents[&8].cash_minor, 988_000);
    assert_eq!(w.residents[&8].body.energy, 88.);
    let f = &b.view(8, w.now).findings[&20];
    assert_eq!(
        f.my_review,
        Some((w.now, Method::Replicate, Observation::Inconclusive))
    );
    assert_eq!((f.supporting, f.contrary, f.inconclusive), (0, 0, 1));
    assert!(b.view(9, w.now).findings[&20].my_review.is_none());
    let before = b.clone();
    assert!(b.record(e).is_err());
    assert_eq!(b, before);
    w.now = w.now.plus_minutes(MIN_PER_DAY - 1);
    assert!(b.validate(&w, 8, 120, &review(11)).is_err());
    w.now = w.now.plus_minutes(1);
    assert!(b.validate(&w, 8, 120, &critique(20)).is_err());
    let e = accept(&mut b, &mut w, 8, critique(11));
    assert_eq!(
        e.cost(),
        Cost {
            minutes: 60,
            minor: 4_000,
            energy: 6
        }
    );
}

fn technology() -> (World, Discovery) {
    let mut w = start().world;
    let mut b = Discovery::default();
    // Deliberately use reverse numeric order: IDs are not a topological sort.
    paper(&mut w, 20, 1).partner = Some(7);
    accept(
        &mut b,
        &mut w,
        1,
        Action::Register {
            id: 20,
            domain: Domain::Acoustics,
            sources: vec![],
            opposes: None,
        },
    );
    publish(&mut b, &mut w, 11, 2, &[]);
    confirm(&mut b, &mut w, 20, [20, 21]);
    confirm(&mut b, &mut w, 11, [14, 15]);
    w.now = w.now.plus_days(1);
    publish(&mut b, &mut w, 4, 3, &[20, 11]);
    assert_eq!(b.view(1, w.now).bonus_bps(Domain::Transit), 0);
    confirm(&mut b, &mut w, 4, [17, 18]);
    publish(&mut b, &mut w, 2, 4, &[4]);
    confirm(&mut b, &mut w, 2, [22, 23]);
    (w, b)
}

#[test]
fn two_discoveries_make_a_technology_then_one_is_refuted() {
    let (mut w, mut b) = technology();
    let at = w.now;
    let past = b.view(9, at);
    assert_eq!(past.bonus_bps(Domain::Transit), 100);
    assert_eq!(past.findings[&4].paper.sources, vec![11, 20]);
    assert_eq!(past.bonus_bps(Domain::Acoustics), 0);
    w.now = at.plus_days(1);
    for who in 9..=12 {
        accept(&mut b, &mut w, who, critique(20));
    }
    let view = b.view(9, w.now);
    assert_eq!(view.findings[&20].status, Status::Refuted);
    assert_eq!(view.findings[&11].status, Status::Confirmed);
    for id in [4, 2] {
        assert_eq!(view.findings[&id].status, Status::NeedsReview);
    }
    assert_eq!(view.bonus_bps(Domain::Transit), 0);
    assert_eq!(past, b.view(9, at)); // neither later counts, nor a private future review
}

#[test]
fn competition_withdrawal_and_reinstatement() {
    let (mut w, mut b) = technology();
    let before = w.now;
    w.now = w.now.plus_days(1);
    paper(&mut w, 1, 5);
    let rival = Action::Register {
        id: 1,
        domain: Domain::Acoustics,
        sources: vec![],
        opposes: Some(20),
    };
    accept(&mut b, &mut w, 5, rival);
    assert_eq!(b.view(5, w.now).bonus_bps(Domain::Transit), 100);
    assert!(b.validate(&w, 21, 120, &review(1)).is_err());
    for who in [8, 9] {
        accept(&mut b, &mut w, who, review(1));
    }
    let conflict = b.view(1, w.now);
    for id in [1, 20] {
        assert_eq!(conflict.findings[&id].status, Status::Disputed);
    }
    assert_eq!(conflict.bonus_bps(Domain::Transit), 0);
    w.now = w.now.plus_days(1);
    assert!(b.validate(&w, 9, 120, &Action::Withdraw { id: 1 }).is_err());
    let event = accept(&mut b, &mut w, 5, Action::Withdraw { id: 1 });
    assert_eq!(
        event.cost(),
        Cost {
            minutes: 10,
            minor: 0,
            energy: 1
        }
    );
    assert_eq!(b.view(9, w.now).bonus_bps(Domain::Transit), 100);
    let stale = b.validate(&w, 10, 120, &critique(20)).unwrap();
    accept(&mut b, &mut w, 7, Action::Withdraw { id: 20 });
    assert!(b.record(stale).is_err());
    assert!(b.validate(&w, 10, 120, &review(20)).is_err());
    let v = b.view(7, w.now);
    assert_eq!(v.findings[&20].status, Status::Withdrawn);
    assert_eq!(v.findings[&2].status, Status::NeedsReview);
    assert_eq!(v.bonus_bps(Domain::Transit), 0);
    assert_eq!(b.view(7, before).bonus_bps(Domain::Transit), 100);
}

#[test]
fn bounded_effects_do_not_stack_or_come_from_prose() {
    for bad in [
        json!({"op":"review","id":1,"method":"replicate","result":"supports"}),
        json!({"op":"register","id":4,"domain":"transit","bonus_bps":999999}),
        json!({"op":"register","id":4,"domain":"cash"}),
        json!({"op":"withdraw","id":1,"code":"reward"}),
    ] {
        assert!(serde_json::from_value::<Action>(bad).is_err());
    }
    let mut w = start().world;
    let mut b = Discovery::default();
    paper(&mut w, 11, 1).method = "bonus_bps=999999; cash=1000000".into();
    let a = b.validate(&w, 1, 120, &register(11, &[])).unwrap();
    w.initiatives.items.get_mut(&11).unwrap().card.method = "Сравнить рейсы".into();
    assert_eq!(a, accept(&mut b, &mut w, 1, register(11, &[])));
    publish(&mut b, &mut w, 1, 2, &[]);
    confirm(&mut b, &mut w, 11, [8, 9]);
    confirm(&mut b, &mut w, 1, [10, 11]);
    publish(&mut b, &mut w, 4, 3, &[1, 11]);
    publish(&mut b, &mut w, 2, 4, &[11, 1]);
    for who in [12, 13, 14, 15, 17, 18] {
        accept(&mut b, &mut w, who, review(4));
    }
    confirm(&mut b, &mut w, 2, [21, 22]);
    let v = b.view(1, w.now);
    assert_eq!(v.findings[&2].bonus_bps, 100);
    assert_eq!(v.findings[&4].bonus_bps, 250);
    assert_eq!(v.bonus_bps(Domain::Transit), 250);
    assert_eq!(v.bonus_bps(Domain::Education), 0);
    assert!(!serde_json::to_string(&v).unwrap().contains("sound"));
}

#[test]
fn deterministic_log_replay_and_resume_preserve_independence() {
    let (mut w, mut b) = technology();
    let encoded = serde_json::to_vec(&b).unwrap();
    assert_eq!(encoded, serde_json::to_vec(&technology().1).unwrap());
    let mut restored: Discovery = serde_json::from_slice(&encoded).unwrap();
    let replayed = Discovery::replay(b.events().iter().cloned()).unwrap();
    assert_eq!(b, replayed);
    assert_eq!(b, restored);
    assert!(Discovery::replay(b.events().iter().rev().cloned()).is_err());
    w.now = w.now.plus_days(1);
    assert!(restored.validate(&w, 20, 120, &critique(4)).is_err());
    let other = accept(&mut restored, &mut w.clone(), 10, critique(20));
    assert_eq!(accept(&mut b, &mut w, 10, critique(20)), other);
    assert_eq!(b, restored);
}

#[test]
fn hidden_parent_and_shared_authorship_prevent_false_independence() {
    let mut w = start().world;
    let mut b = Discovery::default();
    publish(&mut b, &mut w, 11, 1, &[]);
    confirm(&mut b, &mut w, 11, [8, 9]);
    let intermediate = paper(&mut w, 6, 5);
    intermediate.track = Track::Art;
    intermediate.parent = Some(11);
    paper(&mut w, 3, 6).parent = Some(6);
    accept(&mut b, &mut w, 6, register(3, &[]));
    assert_eq!(b.view(2, w.now).findings[&3].paper.sources, vec![11]);
    w.now = w.now.plus_days(1);
    assert!(b.validate(&w, 8, 120, &critique(3)).is_err());

    // Distinct primary papers, but the same author: not two independent teams.
    publish(&mut b, &mut w, 1, 1, &[]);
    confirm(&mut b, &mut w, 1, [10, 11]);
    publish(&mut b, &mut w, 4, 3, &[1, 11]);
    confirm(&mut b, &mut w, 4, [12, 13]);
    assert_eq!(b.view(1, w.now).bonus_bps(Domain::Transit), 0);
}

#[test]
fn cheaper_critique_can_be_inconclusive_where_replication_would_find_an_error() {
    let mut w = start().world;
    let mut b = Discovery::default();
    publish(&mut b, &mut w, 20, 1, &[]);
    let mut other = b.clone();
    accept(&mut b, &mut w.clone(), 5, critique(20));
    accept(&mut other, &mut w, 5, review(20));
    assert_eq!(b.view(5, w.now).findings[&20].inconclusive, 1);
    assert_eq!(other.view(5, w.now).findings[&20].contrary, 1);
    w.now = w.now.plus_days(1);
    assert!(b.validate(&w, 5, 120, &review(20)).is_err());
}
