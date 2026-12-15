//! JSON-lines transport for an in-memory, four-person test world, not a game API.
//! No command replaces a receipt or writes a production save.
use aiworld_core::{
    events::Event,
    mind::{
        Brain, BusinessRequest, CacheMode, DecomposeRequest, ImproviseRequest,
        Improvisation, Mind, ReflectRequest, ReflectResponse, SocialRequest,
    },
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use serde_json::{Value, from_value, json};
use std::{
    io::{self, BufRead},
    path::Path,
    sync::atomic::{AtomicUsize, Ordering},
};

// One world per process at any instant. MockMind bypasses the model cache;
// counting rows in llm_calls would miss decompose and improvise.
static CALLS: AtomicUsize = AtomicUsize::new(0);
struct MeteredMock;

impl Mind for MeteredMock {
    fn name(&self) -> &str { MockMind.name() }
    fn cacheable(&self) -> bool { MockMind.cacheable() }

    fn reflect(&self, req: &ReflectRequest) -> anyhow::Result<ReflectResponse> {
        CALLS.fetch_add(1, Ordering::Relaxed);
        MockMind.reflect(req)
    }
    fn decompose(&self, req: &DecomposeRequest) -> anyhow::Result<Vec<Primitive>> {
        CALLS.fetch_add(1, Ordering::Relaxed);
        MockMind.decompose(req)
    }
    fn social(&self, req: &SocialRequest) -> anyhow::Result<f64> {
        CALLS.fetch_add(1, Ordering::Relaxed);
        MockMind.social(req)
    }
    fn assess_business(&self, req: &BusinessRequest) -> anyhow::Result<f64> {
        CALLS.fetch_add(1, Ordering::Relaxed);
        MockMind.assess_business(req)
    }
    fn improvise(&self, req: &ImproviseRequest) -> anyhow::Result<Improvisation> {
        CALLS.fetch_add(1, Ordering::Relaxed);
        MockMind.improvise(req)
    }
}

fn start(pack: Pack, request: &Value) -> Sim {
    let seed = request["seed"].as_u64().unwrap();
    let cash = request["cash"].as_i64().unwrap();
    assert!(cash >= 0);
    CALLS.store(0, Ordering::Relaxed);
    let brain = Brain::new(Box::new(MeteredMock), CacheMode::Record);
    let mut s = Sim::create(Path::new(":memory:"), pack, seed, 4, brain).unwrap();
    // Explicit fixture overlay, inspired by core/tests/intent_planner.rs::start.
    // Recreate this overlay on restart, never apply it to a user world.
    for r in s.world.residents.values_mut() {
        r.born = SimTime::from_ymd(1990, 1, 1);
        r.body.energy = 90.0;
        r.cash_minor = if r.id == 1 { cash } else { 0 };
    }
    let owner = s.world.residents.get_mut(&1).unwrap();
    owner.relations.extend([(2, 0.8), (3, 0.7), (4, 0.6)]);
    s
}

fn snapshot(s: &Sim) -> Value {
    let w = &s.world;
    let cash: Vec<_> = (1..=4).map(|id| w.residents[&id].cash_minor).collect();
    let available: Vec<_> = (1..=4).filter(|id| {
        let r = &w.residents[id];
        r.alive && !r.deployed && r.jail_until.is_none()
    }).collect();
    let projects: Vec<_> = w.projects.for_member(1).collect();
    let inbox = w.residents[&4].threads.get(&1).and_then(|t| t.last());
    let owner_inbox = [2, 3]
        .into_iter()
        .filter_map(|peer| {
            w.residents[&1].threads.get(&peer).and_then(|t| t.last()).map(|m| (peer, m))
        })
        .collect::<std::collections::BTreeMap<_, _>>();
    json!({
        "cash": cash,
        "owner_inbox": owner_inbox,
        "available": available,
        "known": w.residents[&1].relations.keys().copied().collect::<Vec<_>>(),
        "energy": w.residents[&1].body.energy,
        "projects": projects,
        "inbox": inbox,
        "post": w.posts.last()
    })
}

fn act(s: &mut Sim, req: &Value) -> Value {
    let who = u32::try_from(req["actor"].as_u64().unwrap()).unwrap();
    assert!((1..=4).contains(&who));
    let intent = req["intent"].as_str().unwrap();
    let steps: Vec<Primitive> = from_value(req["steps"].clone()).unwrap();
    // This allowlist is also enforced on the lab side of the process boundary.
    for op in &steps {
        assert!(matches!(
            op,
            Primitive::Collaborate { .. }
                | Primitive::ProjectReply { .. }
                | Primitive::Contribute { .. }
                | Primitive::StopProject { .. }
                | Primitive::SpendTime { .. }
                | Primitive::Message { .. }
                | Primitive::Transfer { .. }
                | Primitive::Post { .. }
        ));
    }
    let t = s.world.start.plus_minutes(req["minute"].as_i64().unwrap());
    let result = s.act_now(who, intent, steps, t).unwrap();
    // Require the actual persisted event, not just a successful function return.
    let log = s.store.load_events().unwrap();
    let (stamp, event) = log.last().unwrap();
    assert_eq!(*stamp, t);
    assert_eq!(*event, Event::ActionResolved {
        id: who, intent: intent.to_owned(), actions: result,
    });
    json!({
        "seq": log.len(), // 1-based, append-only in this isolated database
        "minute": t.0 - s.world.start.0,
        "event": event,
        "state": snapshot(s),
        "calls": CALLS.load(Ordering::Relaxed)
    })
}

fn main() {
    let mut sim: Option<Sim> = None;
    for line in io::stdin().lock().lines() {
        let req: Value = serde_json::from_str(&line.unwrap()).unwrap();
        let response = if req["cmd"] == "start" {
            let pack = match sim.take() {
                Some(previous) => previous.pack,
                None => Pack::load(Path::new("data/world/kyiv-2019")).unwrap(),
            };
            let s = start(pack, &req);
            let value = json!({
                "seq": s.store.load_events().unwrap().len(),
                "state": snapshot(&s),
                "calls": CALLS.load(Ordering::Relaxed),
                "digest": s.world.digest()
            });
            sim = Some(s);
            value
        } else {
            assert_eq!(req["cmd"], "act");
            act(sim.as_mut().unwrap(), &req)
        };
        println!("{response}");
    }
}
