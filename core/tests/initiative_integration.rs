use aiworld_core::{
    discovery::{Action as Science, Domain, Method},
    dossier::dossier,
    initiatives::{Action, Stage, Track},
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
fn start() -> Sim {
    Sim::create(
        Path::new(":memory:"),
        pack(),
        7703,
        16,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap()
}

#[test]
fn confirmed_steps_and_science_share_the_journal() {
    let mut sim = start();
    let t = sim.world.start;
    for r in sim.world.residents.values_mut() {
        r.born = SimTime::from_ymd(1988, 1, 1);
        r.skill = 100.;
        r.cash_minor = 2_000_000;
        r.body.energy = 100.;
        r.traits.conscientiousness = 1.;
    }
    let mut replay = sim.world.clone();
    let before = sim.store.load_events().unwrap().len();
    let act = |s: &mut Sim, who, day, primitive| {
        let at = t.plus_days(day);
        s.world.now = at;
        s.act_now(who, "test", vec![primitive], at)
            .unwrap()
            .remove(0)
    };
    let idea = |action| Primitive::Initiative { action };
    let science = |action| Primitive::Discovery { action };
    let register = || {
        science(Science::Register {
            id: 1,
            domain: Domain::Transit,
            sources: vec![],
            opposes: None,
        })
    };
    assert!(
        act(
            &mut sim,
            1,
            0,
            idea(Action::Propose {
                title: "Синхронные пересадки".into(),
                need: "Долго ждать автобус".into(),
                method: "Сравнить два расписания".into(),
                track: Track::Research,
                field: "transport".into(),
                parent: None,
                invite: None
            })
        )
        .ok
    );
    assert!(!act(&mut sim, 1, 0, register()).ok);
    assert!(sim.world.initiative_plans[&1].completed(1));
    for day in 1..=9 {
        if sim.world.initiatives.items[&1].card.stage == Stage::Ready {
            break;
        }
        sim.world.residents.get_mut(&1).unwrap().body.energy = 100.;
        let step = act(
            &mut sim,
            1,
            day,
            idea(Action::Work {
                id: 1,
                note: format!("Проба {day}"),
            }),
        );
        assert!(step.ok);
        let count = sim.world.initiatives.items[&1]
            .steps
            .iter()
            .filter(|s| s.passed)
            .count();
        assert_eq!(
            (2..=4)
                .filter(|n| sim.world.initiative_plans[&1].completed(*n))
                .count(),
            count
        );
    }
    assert!(act(&mut sim, 1, 10, idea(Action::Publish { id: 1, fee_uah: 0 })).ok);
    assert!(sim.world.initiative_plans[&1].completed(5));
    let old = sim.world.residents[&1].cash_minor;
    let reg = act(&mut sim, 1, 11, register());
    assert!(reg.ok);
    assert_eq!(reg.minutes, 30);
    assert_eq!(old - sim.world.residents[&1].cash_minor, 2000);
    let review = || {
        science(Science::Review {
            id: 1,
            method: Method::Critique,
        })
    };
    assert!(!act(&mut sim, 1, 12, review()).ok);
    assert!(act(&mut sim, 2, 12, review()).ok);
    assert!(!act(&mut sim, 2, 14, review()).ok);
    assert_eq!(sim.world.discovery.events().len(), 2);
    let events = sim.store.load_events().unwrap();
    for (at, event) in &events[before..] {
        replay.apply(*at, event)
    }
    assert_eq!(replay.initiative_plans, sim.world.initiative_plans);
    assert_eq!(replay.discovery, sim.world.discovery);
    assert_eq!(
        replay.residents[&2].cash_minor,
        sim.world.residents[&2].cash_minor
    );
    let d = dossier(&sim.world, &sim.pack, 1, &events).unwrap();
    let extra = &d["initiative_details"]["1"];
    assert_eq!(extra["progress"]["done"], 5);
    assert!(extra["finding"]["status"].is_string());
    assert!(extra["finding"]["my_review"].is_null());
    assert!(!extra.to_string().contains("sound"));
}

#[test]
fn offline_plans_survive_save_and_resume() {
    let path =
        std::env::temp_dir().join(format!("initiative-runtime-{}.sqlite", std::process::id()));
    let _ = std::fs::remove_file(&path);
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(&path, pack(), 7101, 16, brain()).unwrap();
    let t = s.world.start;
    s.run_until(t.plus_days(196)).unwrap();
    assert!(!s.world.initiative_plans.is_empty());
    assert!(
        s.world
            .initiatives
            .items
            .values()
            .flat_map(|i| &i.steps)
            .any(|s| s.note.contains("· проба"))
    );
    let digest = s.world.digest();
    let plans = s.world.initiative_plans.clone();
    drop(s);
    let reopened = Sim::open(&path, pack(), brain()).unwrap();
    assert_eq!(reopened.world.initiative_plans, plans);
    assert_eq!(reopened.world.digest(), digest);
    drop(reopened);
    std::fs::remove_file(path).unwrap();
}
