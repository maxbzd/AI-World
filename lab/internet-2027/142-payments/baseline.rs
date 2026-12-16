//! Negative control: two gifts with the same text are not one order.
//! Build this executable on the pinned, unmodified base.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use std::path::Path;

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let path = Path::new(&args[1]);
    let seed = args[2].parse().unwrap();
    let pack = || Pack::load(Path::new("data/world/kyiv-2019")).unwrap();
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(path, pack(), seed, 24, brain()).unwrap();
    let start = s.world.now;
    s.run_until(start.plus_days(7)).unwrap();
    match args[3].as_str() {
        "old" => return,
        "off" => {
            drop(s);
            s = Sim::open_saved(path, pack(), brain()).unwrap();
            s.run_until(start.plus_days(37)).unwrap();
        }
        "negative" => {
            let payer = s
                .world
                .residents
                .values()
                .filter(|r| r.alive && r.id != 2)
                .max_by_key(|r| r.cash_minor)
                .unwrap()
                .id;
            let before = s.world.residents[&payer].cash_minor;
            let count = s.store.load_events().unwrap().len();
            let mut minutes = 0;
            for _ in 0..=10 {
                drop(s);
                s = Sim::open_saved(path, pack(), brain()).unwrap();
                let gift = Primitive::Transfer {
                    to: 2,
                    amount_minor: 12345,
                };
                let actions = s
                    .act_now(payer, "order:142", vec![gift], s.world.now)
                    .unwrap();
                assert!(actions[0].ok);
                minutes += actions[0].minutes;
            }
            let debit = before - s.world.residents[&payer].cash_minor;
            println!(
                "payer={payer} delta_seq={} debit={debit} minutes={minutes}",
                s.store.load_events().unwrap().len() - count
            );
            assert_eq!(debit, 11 * 12345);
        }
        _ => panic!("expected old, off or negative"),
    }
    println!(
        "seed={seed} events={} digest={:016x}",
        s.store.load_events().unwrap().len(),
        s.world.digest()
    );
}
