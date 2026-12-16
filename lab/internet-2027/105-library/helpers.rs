use aiworld_core::{
    library::{self as lib, Access, Action, Item, Permit, Reason, Request, Target},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use std::path::{Path, PathBuf};
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Tmp(PathBuf);
impl Drop for Tmp {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
        if let Some(parent) = self.0.parent() {
            let _ = std::fs::remove_dir(parent);
        }
    }
}
fn create(seed: u64) -> (Tmp, Sim, u32, u32) {
    let parent = std::env::temp_dir().join(format!("library-{}-{seed}", std::process::id()));
    std::fs::create_dir(&parent).unwrap();
    let path = Tmp(parent.join("world.db"));
    let sim = Sim::create(&path.0, pack(), seed, 16, brain()).unwrap();
    let mut adults = sim
        .world
        .residents
        .values()
        .filter(|r| r.age(sim.world.now) >= 18 && !r.real);
    let a = adults.next().unwrap().id;
    let b = adults.next().unwrap().id;
    (path, sim, a, b)
}
fn re(path: &Tmp) -> Sim {
    Sim::open_saved(&path.0, pack(), brain()).unwrap()
}
const WORLD: &str = "test-library";
fn access(id: u32) -> Access<'static> {
    Access::Player {
        world_id: WORLD,
        actor: id,
    }
}
fn input(s: &Sim, actor: u32, action: Action) -> Request {
    let expected_revision = s.world.journal_revision;
    Request {
        world_id: WORLD.into(),
        request_id: format!("req-{expected_revision}"),
        actor,
        expected_revision,
        expected_minute: s.world.now.0,
        action,
    }
}
fn call(s: &mut Sim, actor: u32, action: Action, reason: Reason) -> lib::Outcome {
    let rq = input(s, actor, action);
    let rev = s.world.journal_revision;
    let result = s.library_command(access(actor), rq).unwrap();
    assert_eq!(result.reason, reason);
    assert_eq!((result.amount_minor, result.cost_minutes), (0, 0));
    assert_eq!(
        s.world.journal_revision,
        rev + i64::from(reason == Reason::Applied)
    );
    result
}
fn save(title: &str, permit: Permit, previous: Option<Target>) -> Action {
    Action::Save {
        previous,
        title: title.into(),
        note: "Draft".into(),
        permit,
        item: Item::Drawing {
            pixels: "12300400".repeat(12),
        },
    }
}
fn get(s: &Sim, reader: u32, t: &Target) -> Option<String> {
    s.read_library(access(reader), |v| v.open(t).map(|c| c.title))
        .unwrap()
}
