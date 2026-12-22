//! Directed controls, never a claim that an unaided population establishes a trade.
use aiworld_core::{
    events::Event,
    innovation::{self, Mode, Receipt},
    life::{self, Change, Choice, Entry},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, ResolvedAction},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::{fs, path::Path};
// Direct SQLite public feed, not a claim about the HTTP server or desktop UI.
// The server module takes only this display formatter from its adapter.
mod adapter {
    pub fn format_time(t: i64) -> String {
        aiworld_core::time::SimTime(t).to_string()
    }
}
#[path = "../../server/src/events_db.rs"]
mod public_feed;

fn pack() -> Pack {
    let mut p =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    p.start_cities.clear();
    p
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn emit(s: &mut Sim, t: SimTime, e: Event) {
    s.store.append(t, &e).unwrap();
    s.world.apply(t, &e);
    s.store.meta_set("now", &t.0.to_string()).unwrap();
}
fn sample(s: &mut Sim, id: u32, t: SimTime, k: &str, change: f32) {
    let entry = Entry {
        at: t,
        activity: k.into(),
        subject: "sales".into(),
        note: "контрольная история".into(),
        change,
        minutes: 45,
    };
    emit(
        s,
        t,
        Event::Effects {
            id,
            cause: "направленный контроль: не естественный спрос".into(),
            effects: vec![(
                id,
                life::delta(Change::Session {
                    entry,
                    skill: None,
                    strain: 0.,
                    social: 0.,
                }),
            )],
        },
    );
}
fn select(s: &Sim, id: u32, t: SimTime, k: &str, mode: Mode) -> Option<ResolvedAction> {
    let c = Choice {
        activity: k.into(),
        subject: if k == "games" {
            "".into()
        } else {
            "sales".into()
        },
        ..Default::default()
    };
    let mut a = ResolvedAction::new(c.primitive());
    let r = &s.world.residents[&id];
    life::resolve(&s.world, r, t, r.cash_minor, &c, &mut a);
    innovation::choose(&s.world, r, t, t.plus_days(1), &a, mode)
}
fn apply(s: &mut Sim, id: u32, t: SimTime, a: ResolvedAction) {
    innovation::check(&s.world, id, t, std::slice::from_ref(&a)).unwrap();
    emit(
        s,
        t,
        Event::ActionResolved {
            id,
            intent: "направленный контроль".into(),
            actions: vec![a],
        },
    );
}

#[test]
fn demand_is_a_measured_effect_not_a_name_demo_relative_or_click() {
    let db = std::env::temp_dir().join(format!("aiw-n174-directed-{}.sqlite", std::process::id()));
    let mut s = Sim::create(&db, pack(), 17442, 24, brain()).unwrap();
    let born = s.world.now;
    let ids = s
        .world
        .residents
        .values()
        .filter(|r| r.age(born) >= 18 && !r.real && r.partner.is_none() && r.employer.is_none())
        .map(|r| r.id)
        .take(4)
        .collect::<Vec<_>>();
    let [author, b, c, d]: [u32; 4] = ids.try_into().unwrap();
    let t = |days| born.plus_days(days);
    sample(&mut s, author, t(1), "video", 0.);
    assert!(
        select(&s, author, t(2), "games", Mode::Tool).is_none(),
        "one disappointment is not a problem series"
    );
    for day in [2, 4] {
        sample(&mut s, author, t(day), "video", 0.);
    }
    sample(&mut s, author, t(5), "practice", 0.8);
    assert!(select(&s, author, t(7), "games", Mode::Off).is_none());
    let build = select(&s, author, t(7), "games", Mode::Tool).unwrap();
    let mut wrong = build.clone();
    wrong.minutes -= 1;
    assert!(innovation::check(&s.world, author, t(7), &[wrong]).is_err());
    apply(&mut s, author, t(7), build.clone());
    assert!(
        innovation::check(&s.world, author, t(8), &[build]).is_err(),
        "repeat build"
    );
    assert!(
        select(&s, b, t(8), "video", Mode::Tool).is_none(),
        "public recipe alone does not create demand"
    );
    for who in [author, b, c, d] {
        sample(&mut s, who, t(9), "video", 0.);
    }
    sample(&mut s, d, t(10), "video", 0.);
    sample(&mut s, d, t(11), "practice", 0.8);
    assert!(
        select(&s, d, t(13), "games", Mode::Tool).is_none(),
        "same function by another author is not new"
    );
    let no_app = select(&s, b, t(13), "video", Mode::SelfHelp).unwrap();
    assert!(no_app.ok && no_app.innovation.is_none());
    let a = select(&s, b, t(13), "video", Mode::Tool).unwrap();
    let mut bad = a.clone();
    bad.effects.push((b, Delta::Cash { amount: 1 }));
    assert!(innovation::check(&s.world, b, t(13), &[bad]).is_err());
    let old = s
        .world
        .residents
        .get_mut(&b)
        .unwrap()
        .partner
        .replace(author);
    assert!(
        select(&s, b, t(13), "video", Mode::Tool).is_none(),
        "related users cannot supply independent proof"
    );
    s.world.residents.get_mut(&b).unwrap().partner = old;
    // Repeat uses from a single source cannot establish a profession. All
    // candidates, including zero gains, are retained; the lesson actually runs.
    for day in [14, 18, 22, 26, 30] {
        let a = select(&s, b, t(day), "video", Mode::Tool).unwrap();
        apply(&mut s, b, t(day), a.clone());
        assert!(innovation::check(&s.world, b, t(day), &[a]).is_err());
    }
    assert!(!s.world.innovation.tools[&author].sustained(t(30)));
    assert!(!s.world.innovation.tools[&author].sideline(t(30)));
    for day in [32, 36, 40, 44, 48, 52] {
        let a = select(&s, c, t(day), "video", Mode::Tool).unwrap();
        apply(&mut s, c, t(day), a);
    }
    let info = &s.world.innovation.tools[&author];
    assert_eq!(info.uses, 11);
    assert_eq!(info.use_minutes, 990);
    assert!(
        info.sustained(t(53)),
        "{:?}",
        s.world.innovation.summaries(t(53))
    );
    let work = select(&s, author, t(54), "games", Mode::Tool).unwrap();
    assert_eq!(work.innovation, Some(Receipt::Steward));
    apply(&mut s, author, t(54), work);
    assert_eq!(s.world.innovation.tools[&author].author_minutes, 45);
    assert!(s.world.innovation.tools[&author].sideline(t(54)));
    assert!(
        !s.world.innovation.tools[&author].sideline(t(200)),
        "stale occupation"
    );
    assert!(
        select(&s, author, t(55), "games", Mode::Tool).is_none(),
        "maintenance rate limit"
    );
    let proof = s.world.innovation.summaries(t(54));
    drop(s);
    let loaded = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(loaded.world.innovation.summaries(t(54)), proof);
    println!("DIRECTED {:?}; actors={:?}", proof, [author, b, c]);
    drop(loaded);
    let (page, last) = public_feed::events_after(&db, 0, 1024).unwrap();
    assert_eq!(last, public_feed::last_seq(&db).unwrap());
    assert!(
        page.iter()
            .filter_map(|row| row["payload"]["actions"].as_array())
            .flatten()
            .all(|a| a.get("innovation").is_none())
    );
    assert!(
        !serde_json::to_string(&page)
            .unwrap()
            .contains("Местная методика №")
    );
    {
        let c = rusqlite::Connection::open(&db).unwrap();
        let changed=c.execute("UPDATE events SET payload=json_set(payload,'$.actions[0].minutes',1) WHERE json_extract(payload,'$.actions[0].innovation.op')='build'",[]).unwrap();
        assert_eq!(changed, 1);
    }
    assert!(
        Sim::open_saved(&db, pack(), brain()).is_err(),
        "strict corrupt proof"
    );
    assert!(
        Sim::open(&db, pack(), brain()).is_err(),
        "CLI corrupt proof"
    );
    fs::remove_file(db).unwrap();
}
