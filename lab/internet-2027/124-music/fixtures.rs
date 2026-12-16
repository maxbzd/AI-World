//! Synthetic residents, assigned (not inferred or autonomous) interventions.
//! Common test data for the module and the separate #105 overlay.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    music::{Access, Action, Effect, End, Outcome, Reason, Request, Service},
    pack::Pack,
    sim::Sim,
};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};

pub const WORLD: &str = "music-test";
pub fn player(actor: u32) -> Access<'static> {
    Access::Player {
        world_id: WORLD,
        actor,
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
pub fn open(db: &Path) -> Sim {
    Sim::open_saved(db, pack(), brain()).unwrap()
}

pub struct Temp(pub PathBuf);
impl Temp {
    pub fn new() -> Self {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let p = std::env::temp_dir().join(format!(
            "music124-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

pub fn make(db: &Path, seed: u64) -> Sim {
    let mut sim = Sim::create(db, pack(), seed, 16, brain()).unwrap();
    sim.god(
        (1..=8).collect(),
        vec![
            GodOp::SetAge { years: 28 },
            GodOp::SetCash { uah: 150000.0 },
        ],
        "Контрольная группа №124",
    )
    .unwrap();
    for id in [1, 8] {
        let actions = sim
            .act_now(
                id,
                "написать песню",
                vec![Primitive::CreateWork {
                    work: "song".into(),
                    title: "Подводные окна".into(),
                }],
                sim.world.now,
            )
            .unwrap();
        assert!(actions.iter().any(|a| a.ok));
    }
    assert_eq!(
        command(&mut sim, 1, publish(Service::Spotify, None)).reason,
        Reason::Unavailable
    );
    sim.run_until(sim.world.now.next_monthly(1, 0)).unwrap();
    let a = sim
        .act_now(
            1,
            "подготовить альбом",
            vec![Primitive::CreateWork {
                work: "album".into(),
                title: "Линия воды".into(),
            }],
            sim.world.now,
        )
        .unwrap();
    assert!(a.iter().any(|a| a.ok));
    assert_eq!(
        command(&mut sim, 1, publish(Service::AppleMusic, Some(2))).reason,
        Reason::Unavailable
    );
    for _ in 0..4 {
        sim.run_until(sim.world.now.next_monthly(1, 0)).unwrap();
    }
    sim.run_until(sim.world.now.plus_minutes(420)).unwrap();
    assert_eq!(sim.world.residents[&1].works[1].kind, "album");
    assert!(sim.world.residents[&1].works[1].published.is_some());
    sim
}
pub fn advance(s: &mut Sim, minutes: i64) {
    s.run_until(s.world.now.plus_minutes(minutes)).unwrap();
}
pub fn request(s: &Sim, actor: u32, action: Action) -> Request {
    Request {
        world_id: WORLD.into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        request_id: format!("{}-{}-{}", actor, s.world.journal_revision, s.world.now.0),
        actor,
        action,
    }
}
pub fn command(s: &mut Sim, actor: u32, a: Action) -> Outcome {
    s.music_command(player(actor), request(s, actor, a))
        .unwrap()
}
pub fn accept(s: &mut Sim, actor: u32, a: Action) -> i64 {
    let got = command(s, actor, a);
    assert_eq!(got.reason, Reason::Applied, "{got:?}");
    got.event_refs[0]
}
pub fn publish(service: Service, album: Option<u32>) -> Action {
    Action::Release {
        service,
        song: 1,
        album,
        document: None,
    }
}
pub fn begin(release: i64, playlist: Option<i64>, limit_minutes: i64) -> Action {
    Action::Start {
        release,
        playlist,
        limit_minutes,
    }
}
pub fn close(start: i64) -> Action {
    Action::Close {
        start,
        cancel: false,
    }
}
pub fn end(o: &Outcome) -> End {
    let Some(Effect::Closed { result }) = &o.result else {
        panic!("not closed: {o:?}")
    };
    result.end
}
pub fn list(id: i64, public: bool) -> Action {
    Action::Playlist {
        title: "К вечеру".into(),
        public,
        releases: vec![id],
    }
}
pub fn view(s: &Sim, service: Service) -> Value {
    s.music_catalog(Access::Observer(WORLD), service, None, 0)
        .unwrap()
}
