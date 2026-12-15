//! Scripted receipt check on stock core, not a spontaneous player trajectory.
//! Ticks are fixed as in the engine's contract tests. No claims about elapsed time.
use aiworld_core::mind::{Brain, CacheMode};
use aiworld_core::mock::MockMind;
use aiworld_core::model::{GodOp, Primitive};
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use aiworld_core::society::Action::{self, *};
use std::path::Path;

fn pack() -> Pack {
    let mut p = Pack::load(Path::new("data/world/kyiv-2019")).unwrap();
    p.start_cities.clear();
    p
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn cash(sim: &Sim) -> [i64; 3] {
    [1, 2, 3].map(|i| sim.world.residents[&i].cash_minor)
}

fn step(s: &mut Sim, who: u32, action: Action, ok: bool) {
    let before = cash(s);
    let actions = s
        .act_now(who, "Стенд №56", vec![Primitive::Society { action }], s.world.now)
        .unwrap();
    assert_eq!(actions.len(), 1);
    assert_eq!(actions[0].ok, ok, "{}", actions[0].note);
    let changes = [1, 2, 3].map(|i| actions[0].cash_delta_for(i));
    assert_eq!(changes.iter().sum::<i64>(), 0);
    if !ok {
        assert_eq!(changes, [0; 3]);
    }
    for i in 0..3 {
        assert_eq!(cash(s)[i], before[i] + changes[i]);
    }
}

fn reopen(sim: Sim, path: &Path) -> Sim {
    let digest = sim.world.digest();
    let before = cash(&sim);
    drop(sim);
    let next = Sim::open(path, pack(), brain()).unwrap();
    assert_eq!(next.world.digest(), digest);
    assert_eq!(cash(&next), before);
    next
}

fn run(path: &Path, source: &str, plan: &str, approved: bool) {
    assert!(!path.exists());
    let mut s = Sim::create(path, pack(), 560555, 3, brain()).unwrap();
    s.god(
        vec![1, 2, 3],
        vec![
            GodOp::SetAge { years: 30 },
            GodOp::SetCash { uah: 1000.0 },
            GodOp::SetStat { stat: "energy".into(), value: 90.0 },
        ],
        "Искусственная проверка",
    )
    .unwrap();
    for (maker, peer) in [(3, 2), (2, 1)] {
        s.god(
            vec![maker],
            vec![GodOp::SetRelation { with: peer, value: 0.5 }],
            "",
        )
        .unwrap();
    }
    assert_eq!(cash(&s), [100000; 3]);
    // Both contracts are signed before A sends anything.
    for (id, buyer, worker, fee, brief) in [
        (1, 3, 2, 200, "Распределить четыре доставки по окнам."),
        (2, 2, 1, 120, "Подобрать четыре совместимые детали."),
    ] {
        step(
            &mut s,
            buyer,
            Offer { to: worker, brief: brief.into(), fee, days: 1 },
            true,
        );
        step(&mut s, worker, Accept { deal: id }, true);
    }
    step(&mut s, 3, Pay { deal: 1 }, false);
    step(
        &mut s,
        1,
        Deliver { deal: 2, text: format!("Подбор {source}. Для занятой позиции переназначить деталь.") },
        true,
    );
    step(&mut s, 2, Pay { deal: 2 }, true);
    let mut s = reopen(s, path);
    step(&mut s, 2, Pay { deal: 2 }, false);
    assert_eq!(cash(&s), [112000, 88000, 100000]);
    // Core accepts a message even for an incomplete plan. Python checks the
    // actual conditions and supplies the client's decision separately.
    step(
        &mut s,
        2,
        Deliver { deal: 1, text: format!("Рейсы по адресам: {plan}") },
        true,
    );
    step(&mut s, 1, Pay { deal: 1 }, false);
    if approved {
        step(&mut s, 3, Pay { deal: 1 }, true);
    } else {
        step(
            &mut s,
            3,
            Revise { deal: 1, feedback: "Есть адрес без рейса.".into() },
            true,
        );
        step(&mut s, 2, Cancel { deal: 1 }, true);
    }
    let mut s = reopen(s, path);
    step(&mut s, 3, Pay { deal: 1 }, false);
    let final_sim = reopen(s, path);
    let balances = cash(&final_sim);
    assert_eq!(balances, if approved { [112000, 108000, 80000] } else { [112000, 88000, 100000] });
    println!("ARTIFICIAL approved={approved} balances_minor={balances:?} reopens=3");
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    assert_eq!(args.len(), 5);
    let root = Path::new(&args[1]);
    run(&root.join("wrong.db"), &args[2], &args[3], false);
    run(&root.join("right.db"), &args[2], &args[4], true);
}
