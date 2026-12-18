//! Exercise real R6 with local deterministic minds only; no network clients.
use aiworld_core::mind::*;
use aiworld_core::{mock::MockMind, model::Primitive, pack::Pack, sim::Sim};
use anyhow::Result;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

static SEQ: AtomicU64 = AtomicU64::new(0);
struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Self {
        loop {
            let p = std::env::temp_dir().join(format!(
                "net180-test-{}-{}",
                std::process::id(),
                SEQ.fetch_add(1, Ordering::Relaxed)
            ));
            match std::fs::create_dir(&p) {
                Ok(()) => return Self(p),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(e) => panic!("{e}"),
            }
        }
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn mock() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Cacheable;
impl Mind for Cacheable {
    fn name(&self) -> &str {
        "net180-standin"
    }
    fn reflect(&self, r: &ReflectRequest) -> Result<ReflectResponse> {
        MockMind.reflect(r)
    }
    fn decompose(&self, r: &DecomposeRequest) -> Result<Vec<Primitive>> {
        MockMind.decompose(r)
    }
    fn social(&self, r: &SocialRequest) -> Result<f64> {
        MockMind.social(r)
    }
}
fn create(dir: &Scratch, brain: Brain, fast: bool) -> Sim {
    let mut s = Sim::create(&dir.0.join("world.db"), pack(), 180008, 28, brain).unwrap();
    s.prefetch = 5;
    s.skip_empty_prefetch = fast;
    s.profiling180 = Some(Box::default());
    s
}
fn count(sim: &Sim, name: &str) -> u64 {
    sim.profiling180.as_ref().unwrap().report()[name]["calls"]
        .as_u64()
        .unwrap()
}
#[test]
fn empty_lookahead_is_not_an_empty_world() {
    let (a, b) = (Scratch::new(), Scratch::new());
    let mut off = create(&a, mock(), false);
    let mut on = create(&b, mock(), true);
    let target = off.world.now.plus_days(8);
    off.run_until(target).unwrap();
    on.run_until(target).unwrap();
    assert!(count(&off, "prefetch") > 0);
    assert_eq!(count(&on, "prefetch"), 0);
    for tag in [
        "feed",
        "inbox",
        "threads",
        "judge",
        "payday",
        "decision",
        "journal_append",
    ] {
        assert!(count(&on, tag) > 0, "{tag}");
    }
    assert_eq!(off.world.digest(), on.world.digest());
    assert_eq!(
        serde_json::to_string(&off.store.load_events().unwrap()).unwrap(),
        serde_json::to_string(&on.store.load_events().unwrap()).unwrap()
    );
    assert_eq!(off.store.llm_call_count().unwrap(), 0);
    assert_eq!(on.prefetch_stats(), (0, 0));
}
#[test]
fn mixed_provider_and_replaced_brain_keep_their_window() {
    let a = Scratch::new();
    let mut s = create(&a, mock(), true);
    s.run_until(s.world.now.plus_days(3)).unwrap();
    assert_eq!(count(&s, "prefetch"), 0);
    s.replace_brain(Brain::mixed(
        vec![Box::new(MockMind), Box::new(Cacheable)],
        CacheMode::Record,
    ));
    s.run_until(s.world.now.plus_days(9)).unwrap();
    assert!(count(&s, "prefetch") > 0);
    assert!(s.prefetch_stats().0 > 0);
    assert!(s.store.llm_call_count().unwrap() > 0);
}
#[test]
fn replay_cache_miss_stays_a_hard_error_and_rolls_back() {
    let a = Scratch::new();
    let mut s = create(&a, Brain::new(Box::new(Cacheable), CacheMode::Replay), true);
    let initial = s.world.now;
    assert!(s.run_until(initial.plus_days(8)).is_err());
    assert_eq!(count(&s, "prefetch"), 0);
    drop(s);
    let restored = Sim::open_saved(&a.0.join("world.db"), pack(), mock()).unwrap();
    assert_eq!(restored.world.now, initial);
    assert_eq!(restored.store.llm_call_count().unwrap(), 0);
}
#[test]
fn corrupt_old_save_rejected_do_not_treat_as_an_empty_replay() {
    let a = Scratch::new();
    let mut s = create(&a, mock(), true);
    s.run_until(s.world.now.plus_days(7)).unwrap();
    drop(s);
    let db = a.0.join("world.db");
    let con = rusqlite::Connection::open(&db).unwrap();
    assert_eq!(
        con.execute("delete from events where seq=7", []).unwrap(),
        1
    );
    drop(con);
    assert!(Sim::open_saved(&db, pack(), mock()).is_err());
}

#[test]
fn deferred_judge_keeps_real_events_and_every_cacheable_request() {
    // Nonnetwork stand-in writes actual model-call request and response JSON to
    // SQLite. No ahead-of-turn ambiguity: normal Desktop's mock window is zero.
    let (a, b) = (Scratch::new(), Scratch::new());
    let mut outputs = Vec::new();
    for (dir, lazy) in [(&a, false), (&b, true)] {
        let mut s = create(dir, Brain::new(Box::new(Cacheable), CacheMode::Record), false);
        s.prefetch=0; s.lazy_judge_view=lazy;
        s.run_until(s.world.now.plus_days(15)).unwrap();
        let trace=serde_json::to_string(&s.store.load_events().unwrap()).unwrap();
        let (total,views)=(count(&s,"judge"),count(&s,"judge_view"));
        drop(s);
        let conn=rusqlite::Connection::open(dir.0.join("world.db")).unwrap();
        let mut q=conn.prepare("select key,kind,model,request,response from llm_calls order by key").unwrap();
        let calls=q.query_map([],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,String>(3)?,r.get::<_,String>(4)?))).unwrap().collect::<rusqlite::Result<Vec<_>>>().unwrap();
        assert!(!calls.is_empty());
        outputs.push((trace,calls,total,views));
    }
    assert_eq!(outputs[0].0,outputs[1].0);
    assert!(outputs[0].1==outputs[1].1,"provider request/response mismatch");
    assert_eq!(outputs[0].2,outputs[1].2);
    assert!(outputs[0].3>outputs[1].3 && outputs[1].3>0);
}
