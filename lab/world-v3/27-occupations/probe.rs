//! Optional ground truth for the importer. No private saves, model calls or shared manifest.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Occupation, Primitive, WorkSchedule},
    pack::Pack,
    sim::Sim,
    society::Action::{self, *},
    time::SimTime,
};
use serde_json::json;
use std::path::Path;

fn act(sim: &mut Sim, at: SimTime, id: u32, action: Action, ok: bool) {
    let p = Primitive::Society { action };
    let resolved = sim.act_now(id, "lab27", vec![p], at).unwrap();
    assert_eq!(resolved[0].ok, ok, "{resolved:?}");
}

fn main() {
    let mut pack = Pack::load(Path::new("data/world/kyiv-2019")).unwrap();
    pack.start_cities.clear();
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut sim = Sim::create(":memory:".as_ref(), pack, 27001, 5, brain).unwrap();
    let mut founder = sim.studio_random_founder(88);
    founder.id = 6;
    founder.age = 35;
    founder.profession = Some("Реставратор звука".into());
    founder.occupation = Some(Occupation {
        field: "music".into(),
        schedule: WorkSchedule::Freelance,
    });
    founder.wage = 0.;
    let rev = format!("{:016x}", sim.world.digest());
    sim.admit_founders(vec![founder], &rev).unwrap();
    sim.god(
        vec![1, 2, 3, 4, 6],
        vec![
            GodOp::SetAge { years: 35 },
            GodOp::SetCash { uah: 1000. },
            GodOp::SetStat {
                stat: "energy".into(),
                value: 95.,
            },
        ],
        "lab27",
    )
    .unwrap();
    sim.god(
        vec![1, 2, 3, 4],
        vec![GodOp::SetRelation {
            with: 6,
            value: 0.5,
        }],
        "lab27",
    )
    .unwrap();

    let start = sim.world.now;
    for deal in 1..=4 {
        let t = start.plus_days(i64::from(deal - 1));
        act(
            &mut sim,
            t,
            deal,
            Offer {
                to: 6,
                brief: format!("Очистить запись {deal}"),
                fee: 150,
                days: 2,
            },
            true,
        );
        if deal == 1 {
            act(
                &mut sim,
                t,
                6,
                Counter {
                    deal,
                    fee: 250,
                    days: 3,
                },
                true,
            );
            act(&mut sim, t, deal, Accept { deal }, true);
            act(&mut sim, t, deal, Pay { deal }, false);
            act(
                &mut sim,
                t,
                6,
                Deliver {
                    deal,
                    text: "Голос отделён.".into(),
                },
                true,
            );
            act(
                &mut sim,
                t,
                deal,
                Revise {
                    deal,
                    feedback: "Убрать гул.".into(),
                },
                true,
            );
        } else {
            act(&mut sim, t, 6, Accept { deal }, true);
        }
        if deal == 4 {
            act(&mut sim, t, 6, Cancel { deal }, true);
            continue;
        }
        act(
            &mut sim,
            t,
            6,
            Deliver {
                deal,
                text: format!("Фрагмент {deal} без фона."),
            },
            true,
        );
        act(&mut sim, t, deal, Pay { deal }, true);
        act(&mut sim, t, deal, Pay { deal }, false);
    }
    let events: Vec<_> = sim
        .store
        .load_events()
        .unwrap()
        .into_iter()
        .enumerate()
        .filter(|(_, (_, event))| matches!(event, Event::ActionResolved { .. }))
        .map(|(i, (t, event))| json!({"seq": i + 1, "at": t, "event": event}))
        .collect();
    let worker = &sim.world.residents[&6];
    assert_eq!(worker.wage_minor, 0);
    assert_eq!(worker.cash_minor, 155000);
    println!(
        "{}",
        json!({
            "occupation": worker.occupation, "wage_minor": worker.wage_minor,
            "ending": ([1,2,3,4,6].map(|id| sim.world.residents[&id].cash_minor)),
            "journal": events
        })
    );
}
