use aiworld_core::{
    initiatives::{Action, Stage, Track},
    llm::parse_action,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::path::Path;

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn start() -> Sim {
    let mut s = Sim::create(Path::new(":memory:"), pack(), 701, 6, brain()).unwrap();
    for r in s.world.residents.values_mut() {
        r.born = SimTime::from_ymd(1990, 1, 1);
        r.cash_minor = 1_000_000;
        r.skill = 100.;
        r.body.energy = 100.;
        r.traits.conscientiousness = 1.;
    }
    s.world
        .residents
        .get_mut(&1)
        .unwrap()
        .relations
        .insert(2, 0.8);
    s
}
fn propose(invite: Option<u32>) -> Action {
    Action::Propose {
        title: "Улица из звуков".into(),
        need: "Сохранить память о районе".into(),
        method: "Аудиокарта из воспоминаний соседей".into(),
        field: "music".into(),
        track: Track::Venture,
        invite,
        parent: None,
    }
}
fn act(s: &mut Sim, who: u32, day: i64, action: Action) -> bool {
    let t = s.world.start.plus_days(day);
    s.act_now(who, "idea", vec![Primitive::Initiative { action }], t)
        .unwrap()[0]
        .ok
}
fn work(n: i64) -> Action {
    Action::Work {
        id: 1,
        note: format!("Фрагмент {n}"),
    }
}

#[test]
fn input_is_not_an_outcome() {
    let p = Primitive::Initiative {
        action: propose(None),
    };
    let mut v = serde_json::to_value(&p).unwrap();
    assert_eq!(parse_action(&v), p);
    v["action"]["stage"] = "published".into();
    assert_eq!(parse_action(&v), Primitive::Noop);
    let mut s = start();
    assert!(act(&mut s, 1, 0, propose(None)));
    assert!(s.world.initiatives.view(3, s.world.start).is_empty());
    assert!(!act(&mut s, 1, 0, work(0)));
    assert!(!act(&mut s, 1, 1, Action::Publish { id: 1, fee_uah: 1 }));
    assert!(!act(&mut s, 3, 2, Action::Adopt { id: 1 }));
    assert!(!act(&mut s, 1, 3, propose(None)));
    s.world.residents.get_mut(&1).unwrap().cash_minor = 0;
    let before = s.world.residents[&1].body.energy;
    assert!(!act(&mut s, 1, 4, work(4)));
    assert_eq!(s.world.residents[&1].body.energy, before);
    assert_eq!(s.world.initiatives.items[&1].steps.len(), 0);
}

#[test]
fn collaboration_costs_consent_transfer_and_lineage() {
    let mut s = start();
    assert!(act(&mut s, 1, 0, propose(Some(2))));
    assert!(!act(&mut s, 1, 1, work(1)));
    assert!(!act(
        &mut s,
        3,
        1,
        Action::Reply {
            id: 1,
            accept: true
        }
    ));
    assert!(act(
        &mut s,
        2,
        1,
        Action::Reply {
            id: 1,
            accept: true
        }
    ));
    assert!(!act(
        &mut s,
        2,
        2,
        Action::Reply {
            id: 1,
            accept: true
        }
    ));
    assert!(act(&mut s, 1, 2, work(2)));
    assert!(!act(&mut s, 1, 3, work(3)));
    assert!(!act(&mut s, 2, 3, work(2)));
    for n in 3..=10 {
        if s.world.initiatives.items[&1].card.stage == Stage::Ready {
            break;
        }
        assert!(act(&mut s, if n % 2 == 1 { 2 } else { 1 }, n, work(n)));
    }
    assert!(!act(&mut s, 2, 11, Action::Publish { id: 1, fee_uah: 31 }));
    assert!(act(&mut s, 1, 11, Action::Publish { id: 1, fee_uah: 31 }));
    assert!(!act(&mut s, 1, 12, Action::Adopt { id: 1 }));
    let snapshot = |s: &Sim| [1, 2, 3].map(|i| s.world.residents[&i].cash_minor);
    let [a, b, c] = snapshot(&s);
    assert!(act(&mut s, 3, 12, Action::Adopt { id: 1 }));
    assert_eq!(snapshot(&s), [a + 1550, b + 1550, c - 3100]);
    assert!(!act(&mut s, 3, 13, Action::Adopt { id: 1 }));
    let mut next = propose(None);
    if let Action::Propose {
        parent,
        method,
        title,
        ..
    } = &mut next
    {
        *parent = Some(1);
        *method = "Собрать интерактивную партитуру".into();
        *title = "Музыка квартала".into();
    }
    assert!(!act(&mut s, 4, 14, next.clone()));
    assert!(act(&mut s, 3, 14, next));
    assert_eq!(s.world.initiatives.items[&2].card.parent, Some(1));
}

#[test]
fn original_events_survive_reopening() {
    let path = std::env::temp_dir().join(format!("ideas-{}.sqlite", std::process::id()));
    let mut s = Sim::create(&path, pack(), 4409, 12, brain()).unwrap();
    let t = s.world.start;
    let id = s
        .world
        .residents
        .values()
        .find(|r| r.age(t) >= 18 && r.body.energy >= 20.)
        .unwrap()
        .id;
    assert!(act(&mut s, id, 0, propose(None)));
    s.run_until(t.plus_days(84)).unwrap();
    let before = s.world.digest();
    drop(s);
    let reopened = Sim::open(&path, pack(), brain()).unwrap();
    assert_eq!(reopened.world.digest(), before);
    assert!(!reopened.world.initiatives.items.is_empty());
    drop(reopened);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn refusal_withdrawal_and_death_close_only_the_right_slots() {
    let mut s = start();
    assert!(act(&mut s, 1, 0, propose(Some(2))));
    assert!(act(
        &mut s,
        2,
        1,
        Action::Reply {
            id: 1,
            accept: false
        }
    ));
    assert_eq!(s.world.initiatives.personal(2).count(), 0);
    assert!(!act(&mut s, 2, 2, work(1)));
    assert!(act(&mut s, 1, 2, work(1)));
    s.world.initiatives.close_for(1, s.world.start.plus_days(3));
    assert_eq!(s.world.initiatives.items[&1].card.stage, Stage::Stopped);
    assert!(!act(&mut s, 1, 4, work(2)));
}

#[test]
fn offline_ideas_are_reproducible_and_not_a_single_script() {
    use aiworld_core::{initiatives::concept, mind::sample_view, rng::Rng};
    use std::collections::BTreeSet;
    let v = sample_view();
    let mut pairs = BTreeSet::new();
    for seed in 0..100 {
        let f = || concept(&v, &mut Rng::keyed(seed, &[1]));
        assert_eq!(f(), f());
        match f() {
            Action::Propose {
                title,
                need,
                method,
                ..
            } => {
                assert!(title.chars().count() <= 64 && method.chars().count() <= 240);
                pairs.insert((need, method));
            }
            _ => panic!("expected proposal"),
        }
    }
    assert!(pairs.len() > 35);
}

#[test]
fn only_recent_contacts_or_friends_receive_an_offline_invitation() {
    use aiworld_core::{initiatives::concept, mind::{sample_view, PersonView, ThreadView}, rng::Rng};
    let mut v = sample_view();
    v.people = vec![PersonView {
        id: 7, name: "Нина".into(), age: 26, job: None, district: String::new(),
        closeness: 0., note: String::new(),
    }];
    let count = |view: &aiworld_core::mind::ResidentView| {
        (0..100).filter(|&s| matches!(
            concept(view, &mut Rng::keyed(s,&[3])),
            Action::Propose { invite: Some(7), .. }
        )).count()
    };
    v.threads.clear();
    assert_eq!(count(&v), 0);
    v.threads.push(ThreadView {
        with_id: 7, with: "Нина".into(), lines: vec!["Привет".into()],
    });
    assert!(count(&v)>0);
    v.people[0].age=16;
    assert_eq!(count(&v),0);
}
