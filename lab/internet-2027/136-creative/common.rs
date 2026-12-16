use aiworld_core::{
    creative::{Access, Action, Layout, Reason, Request, Role, Source},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use serde_json::Value;
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};

const SCOPE: &str = "world-136";
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
impl Temp {
    fn db(&self) -> PathBuf {
        self.0.join("world.db")
    }
}
static NEXT: AtomicUsize = AtomicUsize::new(0);
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn setup(seed: u64) -> (Temp, Sim, [u32; 4]) {
    let t = Temp(std::env::temp_dir().join(format!(
        "creative-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    )));
    std::fs::create_dir(&t.0).unwrap();
    let sim = Sim::create(&t.db(), pack(), seed, 16, brain()).unwrap();
    let people = [0, 1, 2, 3].map(|i| observer(&sim)["people"][i]["id"].as_u64().unwrap() as u32);
    (t, sim, people)
}
fn open(t: &Temp) -> Sim {
    Sim::open_saved(&t.db(), pack(), brain()).unwrap()
}
fn god(actor: u32) -> Access<'static> {
    Access::God {
        world_id: SCOPE,
        actor,
    }
}
fn observer(s: &Sim) -> Value {
    s.creative_view(Access::Observer(SCOPE), false).unwrap()
}
fn view(s: &Sim, a: u32) -> Value {
    s.creative_view(god(a), false).unwrap()
}
fn request(s: &Sim, actor: u32, action: Action) -> Request {
    let rev = s.world.journal_revision;
    Request {
        world_id: SCOPE.into(),
        actor,
        action,
        request_id: format!("q-{rev}"),
        expected_revision: rev,
        expected_minute: s.world.now.0,
    }
}
fn write(s: &mut Sim, a: u32, action: Action) -> i64 {
    let q = request(s, a, action);
    let r = s.creative_command(god(a), q.clone()).unwrap();
    assert_eq!(r.reason, Reason::Applied, "{q:?}");
    assert_eq!((r.cost_minutes, r.amount_minor), (0, 0));
    assert_eq!(r.event_refs, [q.expected_revision + 1]);
    let again = s.creative_command(god(a), q).unwrap();
    assert_eq!(again.reason, Reason::Replayed);
    assert_eq!(again.event_refs, r.event_refs);
    r.revision
}
fn reject(s: &mut Sim, a: u32, action: Action, reason: Reason) {
    let rev = s.world.journal_revision;
    let q = request(s, a, action);
    let r = s.creative_command(god(a), q).unwrap();
    assert!(!r.accepted);
    assert_eq!(r.reason, reason);
    assert_eq!(r.revision, rev);
    assert_eq!(s.world.journal_revision, rev);
}
fn drawing(i: usize) -> Action {
    let mut img = vec![b'0'; 36];
    img[i] = b'3';
    Action::Draw {
        title: format!("Tile {i}"),
        pixels: String::from_utf8(img).unwrap(),
    }
}
fn draw(s: &mut Sim, actor: u32, i: usize) -> Source {
    Source::Tile {
        id: write(s, actor, drawing(i)),
    }
}
fn make(src: Source, p: Option<u32>) -> Action {
    Action::Make {
        title: "Signal".into(),
        role: Role::Illustrator,
        contact: true,
        layout: Layout::Lead,
        source: src,
        partner: p,
    }
}
fn join(board: i64, src: Source) -> Action {
    Action::Join {
        board,
        role: Role::Layout,
        source: src,
        contact: false,
    }
}
fn joint(s: &mut Sim, a: u32, b: u32) -> i64 {
    let x = draw(s, a, 1);
    let y = draw(s, b, 2);
    let board = write(s, a, make(x, Some(b)));
    write(s, b, join(board, y));
    write(s, a, Action::Publish { board });
    write(
        s,
        b,
        Action::Shot {
            board,
            source: Some(y),
        },
    );
    board
}
