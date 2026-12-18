//! Synthetic owner interventions, not an estimate of unscripted new customs.
//! Usage: culture_trace NEW_DB SEED. Never edits an existing world.
use aiworld_core::{
    culture::Receipt,
    events::Event,
    life::Choice,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{collections::BTreeMap, env, path::Path};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn act(s: &mut Sim, id: u32, prim: Primitive, label: &str) -> Result<bool> {
    let t = s.world.now;
    Ok(s.act_now(id, label, vec![prim], t)?.iter().all(|a| a.ok))
}
fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    ensure!(args.len() == 3, "usage: culture_trace NEW_DB SEED");
    let db = Path::new(&args[1]);
    let seed = args[2].parse::<u64>()?;
    let mut s = Sim::create(db, pack()?, seed, 10, brain())?;
    s.culture_enabled = true;
    let start = s.world.now;
    s.god(
        (1..=10).collect(),
        vec![
            GodOp::MoveCity {
                city: "kyiv".into(),
                district: "podilskyi".into(),
            },
            GodOp::SetTrait {
                name: "openness".into(),
                value: 0.9,
            },
            GodOp::SetTrait {
                name: "agreeableness".into(),
                value: 0.45,
            },
            GodOp::SetStat {
                stat: "energy".into(),
                value: 88.,
            },
        ],
        "№175: управляемый контроль",
    )?;
    s.god(
        vec![1, 4],
        vec![GodOp::SetAge { years: 61 }],
        "Старшая когорта",
    )?;
    s.god(
        vec![2, 5],
        vec![GodOp::SetAge { years: 21 }],
        "Младшая когорта",
    )?;
    let mut groups = vec![];
    for (i, j) in [(1, 2), (4, 5)] {
        ensure!(act(
            &mut s,
            i,
            Primitive::CreateGroup {
                name: format!("Кружок {i}"),
                topic: "вымышленная практика".into()
            },
            "создать группу"
        )?);
        let g = s.world.last_group;
        groups.push(g);
        ensure!(act(
            &mut s,
            j,
            Primitive::JoinGroup { group: g },
            "вступить в кружок"
        )?);
        let p = Choice {
            activity: "practice".into(),
            subject: "craft".into(),
            ..Default::default()
        };
        ensure!(act(&mut s, i, p.primitive(), "практика, не публикация")?);
        ensure!(s.world.culture.carriers.contains_key(&i));
        s.god(
            vec![i],
            vec![GodOp::SetRelation {
                with: j,
                value: 0.9,
            }],
            "Знакомые",
        )?;
        s.god(
            vec![j],
            vec![GodOp::SetRelation {
                with: i,
                value: 0.9,
            }],
            "Знакомые",
        )?;
    }
    let x = s.world.culture.carriers[&1].2.clone();
    let y = s.world.culture.carriers[&4].2.clone();
    ensure!(x.root != y.root && x.register == y.register);
    let p = Primitive::Post {
        text: x.register.phrase().into(),
        topic: x.subject.clone(),
    };
    ensure!(act(&mut s, 7, p, "повтор фразы посторонним")?);
    // Give the founders time to finish the practice. A contact during it is not a source.
    s.run_until(start.plus_minutes(121))?;
    for tries in 0..10 {
        for (from, to) in [(1, 2), (4, 5)] {
            if s.world
                .culture
                .offers
                .get(&to)
                .is_some_and(|v| v.iter().any(|(_, _, p)| p.from == from))
            {
                continue;
            }
            act(
                &mut s,
                from,
                Primitive::Meet {
                    who: to,
                    place: "мастерская".into(),
                },
                &format!("разговор {tries}"),
            )?;
        }
        if [2, 5]
            .iter()
            .all(|id| s.world.culture.offers.contains_key(id))
        {
            break;
        }
        s.run_until(s.world.now.plus_minutes(195))?;
    }
    ensure!(
        [2, 5]
            .iter()
            .all(|id| s.world.culture.offers.contains_key(id)),
        "actual meeting did not take place"
    );
    ensure!(!s.world.culture.carriers.contains_key(&7) && !s.world.culture.offers.contains_key(&7));
    let contacts = [2, 5].map(|id| s.world.culture.offers[&id].clone());
    // Wait for conversation to finish before the founders leave the world.
    s.run_until(s.world.now.plus_minutes(195))?;
    s.god(
        vec![1, 4],
        vec![GodOp::Kill],
        "Контроль ухода двух основателей",
    )?;
    drop(s);
    let mut s = Sim::open_saved(db, pack()?, brain())?;
    s.culture_enabled = true;
    ensure!(!s.world.residents[&1].alive && !s.world.residents[&4].alive);
    ensure!([2, 5].map(|id| s.world.culture.offers[&id].clone()) == contacts);
    s.run_until(start.plus_days(84))?;
    drop(s);
    let s = Sim::open_saved(db, pack()?, brain())?;
    let mut adoptions = vec![];
    let mut marks = BTreeMap::new();
    for (n, (t, e)) in s.store.load_events()?.iter().enumerate() {
        if let Event::ActionResolved { id, actions, .. } = e {
            for a in actions {
                match &a.culture {
                    Some(Receipt::Adopt {
                        heard,
                        old,
                        new,
                        instead,
                    }) => {
                        *marks.entry("adopt").or_insert(0) += 1;
                        adoptions.push(json!({"seq":n+1,"at":t.0,"actor":id,"founder":new.founder,"contact_seq":heard,"carrier_seq":old.carrier,"root":new.root,"old_meaning":old.form.register,"new_meaning":new.register,"instead":instead,"subject":new.subject,"minutes":a.minutes,"cash_delta":a.cash_delta_for(*id)}))
                    }
                    Some(Receipt::Heard { .. }) => *marks.entry("heard").or_insert(0) += 1,
                    Some(Receipt::Origin { .. }) => *marks.entry("origin").or_insert(0) += 1,
                    None => {}
                }
            }
        }
    }
    println!(
        "{}",
        json!({"seed":seed,"groups":groups,"origins":[x,y],"contacts":contacts,"outside_repeated_words_without_practice":7,"died":[1,4],"active_months":3,"marks":marks,"adoptions":adoptions})
    );
    Ok(())
}
