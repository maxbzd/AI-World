//! Copy to core/examples for a base-only readout; no sponsorship code required.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use serde_json::json;
use std::{path::Path, time::Instant};
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let path = Path::new(&args[1]);
    let seed = args[2].parse().unwrap();
    let p = || {
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
    };
    let b = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(path, p(), seed, 60, b()).unwrap();
    s.run_until(s.world.start.plus_days(7)).unwrap();
    let seventh = format!("{:016x}", s.world.digest());
    let posts = s.world.posts.len();
    let peak = s
        .world
        .residents
        .values()
        .map(|r| r.followers)
        .max()
        .unwrap();
    if let Some(old) = args.get(3) {
        s.fork(Path::new(old), None).unwrap();
    }
    drop(s);
    let mut t = Sim::open_saved(path, p(), b()).unwrap();
    let now = Instant::now();
    t.run_until(t.world.start.plus_days(37)).unwrap();
    let micros = now.elapsed().as_micros();
    let history = t.store.load_events().unwrap();
    let payments: Vec<_> = history
        .iter()
        .filter_map(|(_, e)| match e {
            Event::CreatorIncome {
                id, amount_minor, ..
            } => Some((*id, *amount_minor)),
            _ => None,
        })
        .collect();
    println!(
        "{}",
        json!({"seed":seed,"digest7":seventh,"posts7":posts,"peak7":peak,
        "events":history.len(),"digest37":format!("{:016x}",t.world.digest()),
        "legacy":payments,"us30":micros})
    );
}
