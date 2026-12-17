// Local harness. Run with campaign.py from the repository root.
// Build no services by title: every step, role and threshold comes from JSON.
use aiworld_core::{
    composer::*,
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    store::Store,
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeSet, env, fs, path::Path};

#[derive(Deserialize)]
struct Case {
    id: u32,
    spec: Value,
    pledges: Vec<(usize, String, u16)>,
    runs: Vec<(usize, String)>,
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn request(o: &Owner<'_>, intent: Intent) -> Result<Request> {
    let d = o.desk(0)?;
    Ok(Request {
        actor: d.actor,
        request_id: format!("c{}", d.revision),
        expected_revision: d.revision,
        expected_minute: d.now_minute,
        world_id: d.world_id,
        intent,
    })
}
fn act(o: &Owner<'_>, intent: Intent, why: &str) -> Result<Reply> {
    let q = request(o, intent)?;
    let r = o.submit(q.clone())?;
    ensure!(r.reason == why, "{q:?} expected {why}, got {r:?}");
    if !r.accepted {
        ensure!(
            r.event_refs.is_empty()
                && r.revision == q.expected_revision
                && r.cost_minutes == 0
                && r.amount_minor == 0
        );
    }
    Ok(r)
}
fn desired(v: &SelfView, output: &Output) -> Value {
    match output {
        Output::Exercise {} => json!([v.body.fitness, v.body.energy, v.body.mood, v.body.health]),
        Output::Rest {} => json!([v.body.energy, v.body.mood]),
        Output::Language { code } => json!(v.languages.get(code).copied().unwrap_or_default()),
        Output::Plan { .. } => json!(v.plan_ids),
    }
}
fn run(db: &Path, p: &Pack, c: &Case, roster: &[(u32, String)]) -> Result<Value> {
    let Ok(spec) = serde_json::from_value::<Spec>(c.spec.clone()) else {
        ensure!(c.runs.is_empty(), "lost supported input {}", c.id);
        return Ok(json!({"case":c.id,"reason":"UnsupportedPrinciple"}));
    };
    ensure!(!c.runs.is_empty(), "silently accepted an unknown principle");
    let mut ids = roster.iter().map(|x| x.0).collect::<Vec<_>>();
    let mut outsider = None;
    if spec.local_city {
        let same = roster.iter().find_map(|(a, x)| {
            roster
                .iter()
                .find(|(b, y)| a != b && x == y)
                .map(|(b, _)| (*a, *b, x))
        });
        let Some((a, b, city)) = same else {
            return Ok(json!({"case":c.id,"reason":"NoLocalPair"}));
        };
        ids = vec![a, b];
        outsider = roster.iter().find(|(_, y)| city != y).map(|x| x.0);
    }
    let owner = |i: usize| Owner::open(db, p, ids[i - 1], true);
    let target = act(
        &owner(1)?,
        Intent::Publish {
            spec: spec.clone(),
            source: None,
        },
        "Applied",
    )?
    .target
    .unwrap();
    if let Some(id) = outsider {
        ensure!(Owner::open(db, p, id, true)?.desk(0)?.cards.is_empty());
    }
    let ((last, role, units), first) = c.pledges.split_last().unwrap();
    for (i, role, units) in first {
        act(
            &owner(*i)?,
            Intent::Pledge {
                target,
                role: role.clone(),
                units: *units,
            },
            "Applied",
        )?;
    }
    let use_it = |route: &str| Intent::Run {
        target,
        route: route.into(),
    };
    let pledge = Intent::Pledge {
        target,
        role: role.clone(),
        units: *units,
    };
    for (i, route) in &c.runs {
        act(&owner(*i)?, use_it(route), "MissingQuorum")?;
    }
    act(&owner(*last)?, pledge.clone(), "Applied")?;
    act(&owner(*last)?, Intent::Withdraw { target }, "Applied")?;
    for (i, route) in &c.runs {
        act(&owner(*i)?, use_it(route), "MissingQuorum")?;
    }
    act(&owner(*last)?, pledge, "Applied")?;
    let mut steps = vec![];
    for (i, route) in &c.runs {
        let o = owner(*i)?;
        let desk = o.desk(0)?;
        let cards = &desk.cards[0];
        let available = cards.steps.iter().find(|x| x.route.key == *route).unwrap();
        for alternative in cards.steps.iter().filter(|x| x.route.key != *route) {
            if let Some(reason) = alternative.reason {
                act(&o, use_it(&alternative.route.key), reason)?;
            }
        }
        let before = o.personal()?;
        let q = request(&o, use_it(route))?;
        let r = o.submit(q.clone())?;
        let after = owner(*i)?.personal()?;
        ensure!(
            r.accepted == available.available,
            "{} {r:?} {available:?}",
            c.id
        );
        let output = &available.route.output;
        let change = [desired(&before, output), desired(&after, output)];
        if r.accepted {
            ensure!(
                r.event_refs == [before.revision + 1, before.revision + 2]
                    && r.cost_minutes == available.minutes
            );
            ensure!(before.cash_minor == after.cash_minor && r.amount_minor == 0);
            let rows = Store::open(db)?.load_events()?;
            let (time, Event::ActionResolved { id, actions, .. }) = &rows[r.revision as usize - 1]
            else {
                anyhow::bail!("no result")
            };
            ensure!(
                *id == before.actor
                    && time.0 == before.now_minute
                    && actions.len() == 1
                    && actions[0].ok
            );
            ensure!(actions[0].minutes == r.cost_minutes && actions[0].cash_delta_for(*id) == 0);
            let again = owner(*i)?.submit(q)?;
            ensure!(
                again.reason == "Replayed"
                    && again.event_refs == r.event_refs
                    && again.cost_minutes == 0
            );
            act(&o, use_it(route), "AlreadyDone")?;
            ensure!(serde_json::to_value(o.personal()?)? == serde_json::to_value(&after)?);
        } else {
            ensure!(
                matches!(
                    r.reason,
                    "Busy"
                        | "DayBudget"
                        | "Meeting"
                        | "Сначала разберите открытые планы"
                        | "Такая цель уже есть"
                ),
                "{r:?}"
            );
            ensure!(
                change[0] == change[1]
                    && before.revision == after.revision
                    && r.event_refs.is_empty()
            );
        }
        steps.push(json!({"actor":before.actor,"route":route,"events":r.event_refs,
            "reason":r.reason,"minutes":r.cost_minutes,"before_after":change,
            "alternatives":cards.steps.iter().filter(|x|x.route.key!=*route).map(|x|x.reason).collect::<Vec<_>>()}));
    }
    Ok(json!({"case":c.id,"workflow":target.workflow_id,"outsider":outsider,"steps":steps}))
}
// Two fixed first founders; do not search for the most successful pair.
// Proposals are generated by the resident policy. Publication, pledges,
// confirmation and closure are assigned by the owner, not natural adoption.
fn generated(db: &Path, p: &Pack, roster: &[(u32, String)]) -> Result<Vec<Value>> {
    let mut results = vec![];
    for (id, city) in roster.iter().take(2) {
        let founder = Owner::open(db, p, *id, true)?;
        let spec = founder.proposal()?;
        let target = act(
            &founder,
            Intent::Publish {
                spec: spec.clone(),
                source: None,
            },
            "Applied",
        )?
        .target
        .unwrap();
        let route = &spec.routes[0];
        let principal = spec.slots.iter().find(|s| s.founder_only);
        if let Some(host) = principal {
            act(
                &founder,
                Intent::Pledge {
                    target,
                    role: host.role.clone(),
                    units: 1,
                },
                "Applied",
            )?;
        }
        let peers = route
            .needs
            .iter()
            .find(|x| x.role == route.for_role)
            .unwrap()
            .people as usize;
        let volunteers: Vec<_> = roster
            .iter()
            .filter(|(other, town)| {
                (!spec.local_city || town == city) && (principal.is_none() || id != other)
            })
            .take(peers)
            .collect();
        for (other, _) in &volunteers {
            let voter = Owner::open(db, p, *other, true)?;
            act(
                &voter,
                Intent::Pledge {
                    target,
                    role: route.for_role.clone(),
                    units: 1,
                },
                "Applied",
            )?;
        }
        let mut trace = json!({"founder":id,"version":target,"class":route.output,"requested":peers,
            "present":volunteers.len(),"routes":spec.routes.len(),"local":spec.local_city,"reason":"NoParticipant"});
        if let Some((other, _)) = volunteers.first() {
            let member = Owner::open(db, p, *other, true)?;
            let desk = member.desk(0)?;
            let card = desk.cards.iter().find(|x| x.target == target).unwrap();
            let before = member.personal()?;
            let r = act(
                &member,
                Intent::Run {
                    target,
                    route: route.key.clone(),
                },
                card.steps[0].reason.unwrap_or("Applied"),
            )?;
            let after = member.personal()?;
            trace["reason"] = json!(r.reason);
            trace["events"] = json!(r.event_refs);
            trace["before_after"] = json!([
                desired(&before, &route.output),
                desired(&after, &route.output)
            ]);
            ensure!(before.cash_minor == after.cash_minor);
            if !r.accepted {
                ensure!(trace["before_after"][0] == trace["before_after"][1]);
            }
        }
        act(&founder, Intent::Close { target }, "Applied")?;
        ensure!(founder.desk(0)?.cards.iter().all(|x| x.target != target));
        results.push(trace);
    }
    Ok(results)
}

// Matched unguarded alternative for the first brief only, before anyone
// has even proposed a service. Ordinary R6 can study a language; it cannot
// enforce the founder's conditions on that bypass. Never count this as uptake.
fn direct_control(db: &Path, actor: u32, t: SimTime) -> Result<Value> {
    use aiworld_core::model::Primitive;
    let mut sim = Sim::open_saved(
        db,
        pack()?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let initial = sim.world.residents[&actor]
        .languages
        .get("pl")
        .copied()
        .unwrap_or_default();
    let cash = sim.world.residents[&actor].cash_minor;
    let actions = sim.act_now(
        actor,
        "Проверка без условий",
        vec![Primitive::StudyLanguage {
            language: "pl".into(),
            minutes: 30,
        }],
        t,
    )?;
    ensure!(actions.len() == 1 && actions[0].ok && actions[0].minutes == 30);
    ensure!(cash == sim.world.residents[&actor].cash_minor);
    let result = sim.world.residents[&actor].languages["pl"];
    ensure!(
        sim.store
            .event_counts()?
            .iter()
            .all(|(k, _)| k != "composer_v1")
    );
    Ok(
        json!({"no_quorum":true,"actor":actor,"before_after":[initial,result],"minutes":30,"amount_minor":0}),
    )
}

fn main() -> Result<()> {
    let dir = env::args()
        .nth(1)
        .expect("private temp dir from campaign.py");
    let dir = Path::new(&dir);
    let db = dir.join("start.db");
    let cases: Vec<Case> = serde_json::from_str(include_str!("cases.json"))?;
    ensure!(cases.iter().map(|c| c.id).collect::<Vec<_>>() == (1..=12).collect::<Vec<_>>());
    let mut sim = Sim::open_saved(
        &db,
        pack()?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    ensure!(
        sim.world.now == SimTime(0) && sim.world.residents.len() == 16,
        "expected a fresh synthetic world"
    );
    sim.run_until(SimTime(4 * 1440 + 1335))?;
    let t = sim.world.now;
    let seed = sim.world.seed;
    let roster = sim
        .world
        .residents
        .values()
        .filter(|r| !r.real && r.age(t) >= 18 && aiworld_core::life::available(r, t))
        .map(|r| (r.id, r.away_now(t).unwrap_or(&r.city).to_owned()))
        .collect::<Vec<_>>();
    drop(sim);
    ensure!(!dir.join("start.db-wal").exists() && roster.len() >= 3);
    let p = pack()?;
    let unguarded = dir.join("direct.db");
    ensure!(!unguarded.exists());
    fs::copy(&db, &unguarded)?;
    let baseline = direct_control(&unguarded, roster[1].0, t)?;
    let mut variants = BTreeSet::new();
    for (id, _) in &roster {
        let o = Owner::open(&db, &p, *id, true)?;
        variants.insert(serde_json::to_string(&o.proposal()?)?);
    }
    let prototypes = dir.join("prototypes.db");
    ensure!(!prototypes.exists());
    fs::copy(&db, &prototypes)?;
    let examples = generated(&prototypes, &p, &roster)?;
    let mut rows = vec![];
    for c in cases {
        let mut rerun = vec![];
        for k in 0..2 {
            let file = dir.join(format!("case-{}-{k}.db", c.id));
            ensure!(!file.exists());
            fs::copy(&db, &file)?;
            let v = run(&file, &p, &c, &roster)?;
            rerun.push(v);
        }
        ensure!(rerun[0] == rerun[1], "repeat mismatch: {rerun:?}");
        rows.push(rerun.remove(0));
    }
    println!(
        "{}",
        json!({"seed":seed,"minute":t.0,"eligible":roster.len(),"direct":baseline,"proposals":variants.len(),"generated":examples,"cases":rows})
    );
    Ok(())
}
