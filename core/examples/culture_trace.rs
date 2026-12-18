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
    let mut s = Sim::create_studio(db, pack()?, seed, 10, brain())?;
    // Desktop marks a new editable profile pending, then locally casts its roster.
    s.store.meta_set("studio", "pending")?;
    s.cast_batch(
        aiworld_core::casting::CastBrief::Realistic,
        None,
        true,
        |_, _, _| {},
    )?;
    let start = s.world.now;
    let rev = format!("{:016x}", s.world.digest());
    let mut cast: Vec<_> = s
        .world
        .residents
        .values()
        .map(|r| aiworld_core::studio::Founder::from_resident(r, start))
        .collect();
    for p in &mut cast {
        p.age = match p.id {
            1 | 4 => 61,
            2 | 5 => 21,
            _ => 32,
        };
        p.city = "kyiv".into();
        p.district = "podilskyi".into();
        p.traits.openness = 0.9;
        p.traits.agreeableness = 0.45;
        p.body.energy = 88.;
    }
    let scenario = serde_json::from_value(json!({"links":[
        {"from":2,"to":1,"kind":"родитель","story":"","scores":[0,0,0,0,0,0]},
        {"from":5,"to":4,"kind":"родитель","story":"","scores":[0,0,0,0,0,0]}]}))?;
    s.start_scenario(cast, &rev, scenario)?;
    s.culture_enabled = true;
    for (child, parent) in [(2, 1), (5, 4)] {
        let r = &s.world.residents[&child];
        ensure!(r.mother == Some(parent) || r.father == Some(parent));
        ensure!(s.world.residents[&parent].children.contains(&child));
    }
    let mut groups = vec![];
    for i in [1, 4] {
        ensure!(act(
            &mut s,
            i,
            Primitive::CreateGroup {
                name: format!("Кружок {i}"),
                topic: "вымышленная практика".into()
            },
            "создать группу"
        )?);
        groups.push(s.world.last_group);
    }
    s.run_until(start.plus_minutes(125))?;
    for ((i, j), g) in [(1, 2), (4, 5)].into_iter().zip(groups.iter().copied()) {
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
    s.run_until(start.plus_minutes(246))?;
    let line = "Звичай: Після ремонту ділимося прийомом";
    for id in [1, 4] {
        ensure!(act(
            &mut s,
            id,
            Primitive::Post {
                text: line.into(),
                topic: "craft".into()
            },
            "явная локальная формулировка"
        )?);
    }
    s.run_until(s.world.now.plus_minutes(30))?;
    let control = db.with_extension("no-contact.sqlite");
    ensure!(!control.exists(), "control destination already exists");
    s.fork(&control, None)?;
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
    let departure = s.world.now;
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
                        adoptions.push(json!({"seq":n+1,"at":t.0,"actor":id,"founder":new.founder,"contact_seq":heard,"carrier_seq":old.carrier,"root":new.root,"old_meaning":old.form.register,"new_meaning":new.register,"heard_phrase":old.form.phrase(),"enacted_wording":new.phrase(),"instead":instead,"subject":new.subject,"minutes":a.minutes,"cash_delta":a.cash_delta_for(*id)}))
                    }
                    Some(Receipt::Heard { .. }) => *marks.entry("heard").or_insert(0) += 1,
                    Some(Receipt::Published { .. }) => *marks.entry("published").or_insert(0) += 1,
                    Some(Receipt::Origin { .. }) => *marks.entry("origin").or_insert(0) += 1,
                    None => {}
                }
            }
        }
    }
    let mut other = Sim::open_saved(&control, pack()?, brain())?;
    other.culture_enabled = true;
    other.run_until(departure)?;
    other.god(
        vec![1, 4],
        vec![GodOp::Kill],
        "Контроль ухода двух основателей",
    )?;
    other.run_until(start.plus_days(84))?;
    drop(other);
    let other = Sim::open_saved(&control, pack()?, brain())?;
    let mut ctrl = vec![];
    for (ix, (_, ev)) in other.store.load_events()?.into_iter().enumerate() {
        if let Event::ActionResolved { id, actions, .. } = ev {
            for a in actions {
                if let Some(Receipt::Adopt { new, .. }) = a.culture
                    && [x.root, y.root].contains(&new.root)
                {
                    ctrl.push((ix + 1, id, new.founder))
                }
            }
        }
    }
    ensure!(
        ctrl.is_empty(),
        "unplanned contact with parent in control: {ctrl:?}"
    );
    println!(
        "{}",
        json!({"seed":seed,"no_scheduled_contact_root_adoptions":ctrl,"founder_departure":departure.0,"families":[{"parent":1,"child":2},{"parent":4,"child":5}],"groups":groups,"origins":[x,y],"contacts":contacts,"outside_repeated_words_without_practice":7,"died":[1,4],"active_months":3,"marks":marks,"adoptions":adoptions})
    );
    Ok(())
}
