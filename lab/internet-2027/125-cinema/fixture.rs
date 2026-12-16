// Fast, synthetic edge fixtures only. The independent owner run uses eight
// real months and the judge instead of a shortened production calendar.
use aiworld_core::{
    cinema::{Access, Action, Chapter, Link, Request, Service, Session, Window},
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use rusqlite::Connection;
use std::path::{Path, PathBuf};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn mind() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Copy(PathBuf);
impl Drop for Copy {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}
impl Copy {
    fn path(seed: u64) -> Self {
        Self(std::env::temp_dir().join(format!("cinema125-{}-{seed}.db", std::process::id())))
    }
    fn open(&self, actor: u32) -> Session {
        Session::open(&self.0, pack(), Access::God(actor)).unwrap()
    }
    fn sim(&self) -> Sim {
        Sim::open_saved(&self.0, pack(), mind()).unwrap()
    }
    fn sql(&self) -> Connection {
        Connection::open(&self.0).unwrap()
    }
    fn tick(&self, n: i64) {
        let mut s = self.sim();
        s.run_until(s.world.now.plus_minutes(n)).unwrap();
    }
}
fn fixture(seed: u64) -> (Copy, u32, u32, u32) {
    let path = Copy::path(seed);
    let mut s = Sim::create(&path.0, pack(), seed, 16, mind()).unwrap();
    let now = s.world.now;
    let mut adults = s
        .world
        .residents
        .values()
        .filter(|r| r.age(now) >= 18 && r.cash_minor >= 200 && !r.real)
        .map(|r| r.id);
    let (a, b, v) = (
        adults.next().unwrap(),
        adults.next().unwrap(),
        adults.next().unwrap(),
    );
    for id in [a, b, a] {
        let actions = s
            .act_now(
                id,
                "фильм",
                vec![Primitive::CreateWork {
                    work: "film".into(),
                    title: "Тихий берег".into(),
                }],
                now,
            )
            .unwrap();
        assert!(actions[0].ok);
        let work = s.world.residents[&id].works.last().unwrap().id;
        for i in 1..=8 {
            let event = Event::WorkMonthly {
                id,
                work,
                income_minor: 0,
                finished_quality: (i == 8).then_some(55.),
            };
            s.store.append(now, &event).unwrap();
            s.world.apply(now, &event);
        }
    }
    drop(s);
    (path, a, b, v)
}
fn req(s: &Session, id: u32, action: Action) -> Request {
    Request {
        actor: id,
        request_id: format!("actor-{id}-rev-{}", s.revision()),
        world_id: s.id().into(),
        expected_revision: s.revision(),
        expected_minute: s.now(),
        action,
    }
}
fn send(s: &mut Session, id: u32, a: Action) -> aiworld_core::cinema::Receipt {
    let q = req(s, id, a);
    s.submit(q).unwrap().receipt
}
fn deny(s: &mut Session, id: u32, a: Action) {
    let n = s.revision();
    let q = req(s, id, a);
    assert!(s.submit(q).is_err());
    assert_eq!(n, s.revision());
}
fn window(s: &Session) -> Window {
    Window {
        premiere: s.now(),
        until: s.now().plus_days(21),
        price_minor: 123,
    }
}
fn publish(s: &mut Session, who: u32, work_id: u32) -> Link {
    let window = window(s);
    send(
        s,
        who,
        Action::Release {
            work_id,
            minutes: 30,
            chapter: None,
            service: Service::Youtube,
            window,
        },
    )
    .link
}
fn start(link: Link, minutes: i64) -> Action {
    Action::Start {
        link,
        minutes,
        quoted_minor: 123,
    }
}
