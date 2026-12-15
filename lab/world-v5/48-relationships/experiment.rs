//! Lab only: synthetic worlds, real Sim/MockMind/SQLite, no provider access.
use aiworld_core::{
    dossier::dossier,
    events::Event,
    lab48::{self, Frequency, Options, key},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Marital, Primitive, Sex},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::{Result, bail, ensure};
use serde_json::{Value, json};
use std::{
    collections::BTreeSet,
    io::{self, BufRead},
    path::Path,
};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}

fn create(db: &Path, seed: u64, n: u32, arm: &str) -> Result<Sim> {
    let options = Options {
        different_only: matches!(arm, "C" | "C-rare" | "C-off"),
        frequency: match arm {
            "A" => return Sim::create_studio(db, pack()?, seed, n, brain()),
            "B" | "C" => Frequency::Regular,
            "B-rare" | "C-rare" => Frequency::Rare,
            "B-off" | "C-off" => Frequency::Off,
            _ => bail!("unknown arm"),
        },
    };
    Sim::create_trial(db, pack()?, seed, n, brain(), options)
}

fn founding_names(s: &Sim) -> Result<usize> {
    let mut distinct = BTreeSet::new();
    for r in s.world.residents.values() {
        let (male, female, surnames) = if r.city == s.pack.world.home_city {
            let n = &s.pack.world.names;
            (&n.male, &n.female, &n.surname)
        } else {
            let n = s
                .pack
                .start_cities
                .iter()
                .find(|c| c.city == r.city)
                .unwrap();
            (&n.male, &n.female, &n.surname)
        };
        let names = if r.sex == Sex::Female { female } else { male };
        ensure!(
            names.iter().any(|f| r
                .name
                .strip_prefix(f)
                .and_then(|rest| rest.strip_prefix(' '))
                .is_some_and(|last| surnames.iter().any(|v| v == last))),
            "generated name/pool mismatch: #{}",
            r.id
        );
        distinct.insert(r.name.to_lowercase());
    }
    Ok(s.world.residents.len() - distinct.len())
}

fn dossiers(s: &Sim) -> Result<usize> {
    for (id, r) in &s.world.residents {
        let card = dossier(&s.world, &s.pack, *id, &[]).unwrap();
        ensure!(
            card["id"] == *id
                && card["name"] == r.name
                && card["sex"]
                    == if r.sex == Sex::Female {
                        "female"
                    } else {
                        "male"
                    },
            "identity mismatch #{id}"
        );
        let partner = &card["love"]["partner"];
        if let Some(pid) = r.partner {
            let p = &s.world.residents[&pid];
            if !r.alive {
                let history = if s.world.lab48.options.is_some() {
                    ensure!(partner.is_null(), "live link in archived dossier #{id}");
                    &card["love"]["historical_partner"]
                } else {
                    partner // R6 presents a historical link as though it were current.
                };
                ensure!(
                    r.died.is_some()
                        && r.marital.paired()
                        && p.partner != Some(*id)
                        && pid != *id
                        && history["id"] == pid
                        && history["name"] == p.name,
                    "history mismatch #{id}"
                );
                continue;
            }
            ensure!(
                pid != *id
                    && p.partner == Some(*id)
                    && p.marital == r.marital
                    && r.alive
                    && p.alive
                    && r.marital.paired()
                    && p.partner_since == r.partner_since
                    && partner["id"] == pid
                    && partner["name"] == p.name,
                "partner mismatch #{id}"
            );
        } else {
            ensure!(
                !r.marital.paired() && partner.is_null(),
                "orphan partner #{id}"
            );
        }
    }
    Ok(s.world.residents.len())
}

fn snapshot(w: &World, a: u32, b: u32, at: SimTime, seq: usize) -> Value {
    let people = [a, b].map(|p| {
        let r = &w.residents[&p];
        let other = if p == a { b } else { a };
        json!({"id":p,"name":r.name,"sex":r.sex,"age":r.age(at),
               "interest":format!("{:?}",w.lab48.choice(p).interest),
               "closeness":r.relations.get(&other).copied().unwrap_or_default()})
    });
    json!({"seq":seq,"date":at.date_string(),"people":people,"history":w.lab48.track(a,b)})
}

fn run(seed: u64, n: u32, days: i64, arm: &str) -> Result<Value> {
    ensure!((1..=1000).contains(&n) && (1..=3650).contains(&days));
    let mut s = create(Path::new(":memory:"), seed, n, arm)?;
    let initial = s.world.digest();
    let duplicate_names = founding_names(&s)?;
    ensure!(s.world.residents.values().all(|r| r.partner.is_none()));
    s.run_until(s.world.start.plus_days(days))?;
    let log = s.store.load_events()?;
    let journal = fnv1a(&serde_json::to_vec(&log)?);
    let mut w = World::default();
    w.lab48.options = s.world.lab48.options;
    let mut asks = 0;
    let mut yes = 0;
    let mut no = 0;
    let mut propose = 0;
    let mut married = 0;
    let mut marriage_no = 0;
    let mut splits = 0;
    let mut pairs = BTreeSet::new();
    let mut people = BTreeSet::new();
    let mut friend_pairs = BTreeSet::new();
    let mut pair = None;
    let mut friend = None;
    let mut refusal = None;
    let mut same = 0;
    for (i, (at, e)) in log.iter().enumerate() {
        if let Event::ActionResolved { id, actions, .. } = e {
            let mut batch = false;
            for action in actions {
                if action.ok
                    && matches!(
                        action.primitive,
                        Primitive::Date { .. } | Primitive::Propose { .. } | Primitive::Breakup
                    )
                {
                    ensure!(
                        lab48::gate(&w, &w.residents[id], &action.primitive, *at, &mut batch)
                            .is_ok(),
                        "accepted despite gate: seed {seed} #{i}"
                    );
                }
                let declined = lab48::refused(action);
                match action.primitive {
                    Primitive::Date { who } => {
                        asks += 1;
                        if action.ok {
                            ensure!(action.effects.iter().any(|(a,d)|a==id&&matches!(d,Delta::Couple{with,status:Marital::Dating} if *with==who)));
                            yes += 1;
                            if pairs.insert(key(*id, who)) {
                                same += usize::from(w.residents[id].sex == w.residents[&who].sex);
                                people.extend([*id, who]);
                            }
                            if arm != "A" && pair.is_none() {
                                pair = Some(snapshot(&w, *id, who, *at, i + 1));
                            }
                        } else if declined {
                            no += 1;
                            if arm != "A" && refusal.is_none() {
                                refusal = Some(snapshot(&w, *id, who, *at, i + 1));
                            }
                        }
                    }
                    Primitive::Propose { .. } => {
                        propose += 1;
                        married += usize::from(action.ok);
                        marriage_no += usize::from(declined);
                    }
                    _ => {}
                }
                if !action.ok {
                    ensure!(
                        !action
                            .effects
                            .iter()
                            .any(|(_, d)| matches!(d, Delta::Couple { .. }))
                    );
                }
                splits += action
                    .effects
                    .iter()
                    .filter(|(_, d)| matches!(d, Delta::Uncouple { .. }))
                    .count();
            }
        } else if let Event::Effects { effects, .. } = e {
            splits += effects
                .iter()
                .filter(|(_, d)| matches!(d, Delta::Uncouple { .. }))
                .count();
        }
        w.apply(*at, e);
        if arm != "A" {
            if let Event::ActionResolved { id, actions, .. } = e {
                for action in actions {
                    if let Primitive::Meet { who, .. } = action.primitive {
                        let (a, b) = (&w.residents[id], &w.residents[&who]);
                        // Actual reciprocal meeting, not a no-show or one-way follow.
                        if lab48::exchanges(action).contains(&key(*id, who))
                            && w.lab48.track(*id, who).dates >= 2
                            && a.partner != Some(who)
                            && lab48::safe(&w, a, b, *at)
                            && w.lab48.choice(*id).likes(b.sex) != w.lab48.choice(who).likes(a.sex)
                            && a.relations.get(&who).is_some_and(|v| *v >= 0.1)
                            && b.relations.get(id).is_some_and(|v| *v >= 0.1)
                        {
                            friend_pairs.insert(key(*id, who));
                            if friend.is_none() {
                                friend = Some(snapshot(&w, *id, who, *at, i + 1));
                            }
                        }
                    }
                }
            }
        }
    }
    w.now = s.world.now;
    ensure!(
        w.lab48 == s.world.lab48 && w.digest() == s.world.digest(),
        "replay diverged: seed {seed}"
    );
    let cards = dossiers(&s)?;
    let alive: Vec<_> = w.residents.values().filter(|r| r.alive).collect();
    let paired = alive.iter().filter(|r| r.partner.is_some()).count();
    ensure!(
        paired % 2 == 0
            && (!arm.starts_with('C') || same == 0)
            && (!arm.ends_with("-off") || yes == 0)
    );
    Ok(
        json!({"seed":seed,"archived":w.residents.values().filter(|r|!r.alive && r.partner.is_some()).count(),"duplicate_names":duplicate_names,"n":n,"days":days,"arm":arm,"initial":format!("{initial:016x}"),
        "digest":format!("{:016x}",w.digest()),"journal":format!("{journal:016x}"),
        "events":log.len(),"asks":asks,"yes":yes,"no":no,"blocked":asks-yes-no,
        "propose":propose,"married":married,"marriage_no":marriage_no,"splits":splits,
        "pairs":pairs.len(),"same":same,"ever":people.len(),"cards":cards,
        "alive":alive.len(),"paired":paired,"has_pair":usize::from(!pairs.is_empty()),
        "friends":(arm!="A").then_some(friend_pairs.len()),"pair":pair,"friend":friend,"refusal":refusal}),
    )
}

mod checks;
fn main() -> Result<()> {
    match std::env::args().nth(1).as_deref() {
        Some("checks") => return checks::all(),
        Some("legacy") => return checks::legacy(),
        Some(_) => bail!("expected checks, legacy or stdin"),
        None => {}
    }
    for line in io::stdin().lock().lines() {
        let line = line?;
        let fields: Vec<_> = line.split_whitespace().collect();
        let [seed, n, days, arm] = fields[..] else {
            bail!("expected: seed size days arm");
        };
        println!("{}", run(seed.parse()?, n.parse()?, days.parse()?, arm)?);
    }
    Ok(())
}
