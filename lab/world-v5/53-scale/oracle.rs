//! Independent full-sort reference on real R6 objects, run in a private copy.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::Result;
use std::path::Path;

fn main() -> Result<()> {
    let mut sim = Sim::create(
        Path::new(":memory:"),
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        535355,
        126,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let w = &mut sim.world;
    // Keep gaps; include missing peers and self-references, too.
    w.residents.retain(|id, _| id % 7 != 0);
    let ids: Vec<_> = w.residents.keys().copied().collect();
    let mut samples = 0;
    let mut lengths = [false; 9];
    for round in 0_u32..32 {
        for (&id, r) in &mut w.residents {
            r.city = (id % if round >= 24 { 2 } else { 1 }).to_string();
            r.district = if round == 0 {
                "0".to_owned()
            } else {
                (id % round).to_string()
            };
            r.deployed = id % 19 == 0;
            r.alive = id % 13 != 0;
            r.away = (id % 11 == 0).then_some(("out".into(), w.now.plus_days(1)));
            r.jail_until = (id % 5 == 0).then_some(w.now.plus_days(2));
            r.relations.clear();
            for other in 1..=130 {
                let key = id * 607 + other * 97 + id * other + round;
                let score = match round % 4 {
                    0 => continue,
                    1 => -((key % 5) as f32) / 4.0,
                    2 => (key % 6) as f32 / 5.0,
                    _ => match key % 9 {
                        0 => -0.0,
                        1 => -0.5,
                        2 | 3 => 0.3,
                        4 => 0.8,
                        _ => continue,
                    },
                };
                r.relations.insert(other, score);
            }
        }
        for t in [w.now, w.now.plus_days(1), w.now.plus_days(2)] {
            for &id in &ids {
                let r = &w.residents[&id];
                let mut expected: Vec<_> = w.residents.values()
                    .filter(|o| r.can_talk_here(o, t))
                    .map(|o| (o.id, &o.name, r.relations.get(&o.id).copied().unwrap_or(0.0)))
                    .collect();
                expected.sort_by(|a, b| b.2.partial_cmp(&a.2).unwrap().then(a.0.cmp(&b.0)));
                expected.truncate(8);
                let actual = w.view(id, t).nearby;
                lengths[expected.len()] = true;
                assert_eq!(actual.len(), expected.len(), "round {round} id {id}");
                for (got, (other, name, score)) in actual.iter().zip(expected) {
                    assert_eq!((got.id, &got.name, got.closeness.to_bits()),
                        (other, name, score.to_bits()), "round {round} id {id}");
                }
                samples += 1;
            }
        }
    }
    assert_eq!(lengths, [true; 9]);
    println!("{samples} exact nearby checks");
    Ok(())
}
