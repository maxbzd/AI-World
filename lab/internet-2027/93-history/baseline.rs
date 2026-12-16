//! Compile against the unmodified R6 core. Only simulated residents, never a player save.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use std::path::Path;

fn main() {
    let args = std::env::args().collect::<Vec<_>>();
    let path = Path::new(&args[1]);
    let seed = args[2].parse().unwrap();
    let pack = || Pack::load(Path::new("data/world/kyiv-2019")).unwrap();
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(path, pack(), seed, 12, brain()).unwrap();
    let start = s.world.now;
    if args[3] == "fresh" {
        return;
    }
    if args[3] == "fresh_off" {
        drop(s);
        let mut s = Sim::open_saved(path, pack(), brain()).unwrap();
        s.run_until(start.plus_days(30)).unwrap();
        return;
    }
    s.run_until(start.plus_days(7)).unwrap();
    if args[3] == "old" {
        return;
    }
    if args[3] == "negative" {
        let before = s.world.residents[&1].cash_minor;
        let count = s.store.load_events().unwrap().len();
        for _ in 0..2 {
            drop(s);
            s = Sim::open_saved(path, pack(), brain()).unwrap();
            let op = Primitive::Transfer {
                to: 2,
                amount_minor: 12345,
            };
            let r = s.act_now(1, "repeat:93", vec![op], s.world.now).unwrap();
            assert!(r[0].ok);
        }
        let debit = before - s.world.residents[&1].cash_minor;
        println!(
            "seed={seed} events_before={count} events_added={} debited_minor={debit}",
            s.store.load_events().unwrap().len() - count
        );
        assert_eq!(debit, 24690);
        return;
    }
    assert_eq!(args[3], "off");
    drop(s);
    s = Sim::open_saved(path, pack(), brain()).unwrap();
    s.run_until(start.plus_days(37)).unwrap();
    println!(
        "seed={seed} events={} digest={:016x}",
        s.store.load_events().unwrap().len(),
        s.world.digest()
    );
}
