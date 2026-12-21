//! Controlled, synthetic staffing fixture, not a way for a letter to hire anyone.
//! Uses the same native FoundBusiness/Employ/Quit events interpreted by R6.
use aiworld_core::{
    events::Event,
    model::{Delta, Primitive, ResolvedAction},
    store::Store,
    time::SimTime,
};
use anyhow::{Context, Result, ensure};
use std::path::Path;
fn main() -> Result<()> {
    let a: Vec<_> = std::env::args().collect();
    ensure!(
        a.len() == 3,
        "usage: mail116_staff_fixture WORLD.db setup|leave|rehire"
    );
    let store = Store::open(Path::new(&a[1]))?;
    let t = SimTime(store.meta_get("now")?.context("no time")?.parse()?);
    let mut w = aiworld_core::world::World::default();
    for (at, e) in store.load_events()? {
        w.apply(at, &e)
    }
    ensure!(
        (1..=5).all(|id| w.residents.get(&id).is_some_and(|r| r.alive)),
        "five living residents required"
    );
    let effects = match a[2].as_str() {
        "setup" => {
            ensure!(!w.businesses.contains_key(&116), "office already exists");
            vec![
                (
                    1,
                    Delta::FoundBusiness {
                        id: 116,
                        name: "Синтетическая редакция".into(),
                        archetype: "service".into(),
                        pitch: "Контроль почты".into(),
                        fit: 0.5,
                        capital_minor: 0,
                        city: w.residents[&1].city.clone(),
                        district: w.residents[&1].district.clone(),
                        target_staff: 4,
                        wage_minor: 0,
                    },
                ),
                (
                    2,
                    Delta::Employ {
                        business: 116,
                        wage_minor: 0,
                    },
                ),
                (
                    3,
                    Delta::Employ {
                        business: 116,
                        wage_minor: 0,
                    },
                ),
            ]
        }
        "leave" => vec![(2, Delta::Quit)],
        "rehire" => vec![(
            2,
            Delta::Employ {
                business: 116,
                wage_minor: 0,
            },
        )],
        _ => anyhow::bail!("unknown fixture"),
    };
    let event = if a[2] == "leave" {
        let mut action = ResolvedAction::new(Primitive::Quit);
        action.ok = true;
        action.note = "Контроль увольнения".into();
        action.effects = effects;
        Event::ActionResolved {
            id: 2,
            intent: "Уйти из фирмы".into(),
            actions: vec![action],
        }
    } else {
        Event::Effects {
            id: 1,
            cause: "Синтетический контроль отдела №116".into(),
            effects,
        }
    };
    store.begin()?;
    let seq = store.append(t, &event)?;
    store.commit()?;
    println!("{seq}");
    Ok(())
}
