//! Synthetic roster in a new, private Store. No inheritance rules here:
//! advancing one minute over the real month boundary invokes Sim::estate/bequeath.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Marital},
    pack::Pack,
    rng::Rng,
    sim::Sim,
    store::Store,
    time::SimTime,
    world::World,
};
use serde_json::{Value, json};
use std::{env, path::Path};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn event(v: Value) -> Event {
    serde_json::from_value(v).unwrap()
}

// Large, disjoint bands. Choose ONLY on the owner's mortality draw at age 70.
// The real hazard and sampled result are still checked by running the engine.
fn seed_for(index: u64, at: SimTime) -> u64 {
    let first = index * 1_000_000;
    (first..first + 1_000_000)
        .find(|&s| Rng::keyed(s, &[1, at.0 as u64, 0xDEAD]).chance(0.001))
        .unwrap()
}

fn roster(at: SimTime, seed: u64, case: &str) -> Vec<Event> {
    let mut rng = Rng::keyed(seed, &[31]);
    let mut events = vec![];
    let cash = match case {
        "debt" => 4_000,
        "zero_net" => 12_000,
        "tiny" => 12_001,
        "overdraft" => 1_000,
        "remainders" | "partner" => 32_003,
        _ => rng.range(16_000, 62_001),
    };
    let without_children = matches!(case, "none" | "ascendant" | "negative_firm" | "partner_only");
    let mut effects = vec![];
    for id in 1..=8_u32 {
        let child = (3..=7).contains(&id);
        let linked = child && !without_children;
        let years = match id {
            1 => 70,
            2 => 48,
            3 | 4 if case == "minor" => 16,
            3 => 21,
            4 => 19,
            5 => 18,
            6 => 14,
            7 => 12,
            8 if case == "ascendant" => 92,
            _ => 43,
        };
        let birth = at.plus_minutes(-years * 525_960)
            .plus_days(if id == 5 { rng.range(1, 81) } else { 0 });
        let city = if matches!(id, 3..=5 | 8) && rng.chance(0.25) { "lviv" } else { "kyiv" };
        events.push(event(json!({
            "type":"born", "id":id, "name":format!("Synthetic {id}"), "born":birth,
            "sex":if matches!(id, 2 | 3 | 5 | 8) {"female"} else {"male"},
            "traits":{"openness":rng.f64(),"conscientiousness":rng.f64(),
                      "extraversion":0.5,"agreeableness":0.5,"neuroticism":0.5},
            "body":{"health":90.0,"energy":90.0,"fitness":90.0,"mood":50.0,"appearance":50.0},
            "skill":if matches!(id,1 | 2 | 8) {75.0} else {0.0},
            "district":"podilskyi","city":city,"profession":null,"wage_minor":0,
            "cash_minor":if id==1 {cash} else {0}, "owns_home":false,"lifestyle":"standard",
            "mother":if child && case!="absent" {Some(2)} else {None},
            "father":if linked && id!=4 {Some(1)} else {None}
        })));
        if linked && id == 4 {
            effects.push((4, Delta::Parent { parent: 1, mother: false }));
        }
    }
    if case == "ascendant" {
        effects.push((1, Delta::Parent { parent: 8, mother: true }));
    }
    if matches!(case, "partner" | "step" | "partner_only") {
        effects.push((1, Delta::Couple {
            with: if case == "step" { 8 } else { 2 }, status: Marital::Married
        }));
    }
    // Initial endowment, NOT a transaction or evidence of ability.
    let debt = if case == "overdraft" { 0 } else { 12_000 };
    let assets = event(json!({
        "type":"effects", "id":1, "cause":"lab: initial inventory",
        "effects":[
            [1,{"type":"deposit_move","amount_minor":3000}],
            [1,{"type":"home","owns":true,"value_minor":600000,"district":"podilskyi"}],
            [1,{"type":"property_add","prop":{"id":1,"kind":"land","city":"kyiv",
                "district":"podilskyi","area_m2":40.0,"paid_minor":200000,
                "value_minor":200000,"bought_at":at.plus_minutes(-1)}}],
            [1,{"type":"vehicle_add","v":{"id":2,"class":"van","name":"Lab","model_year":2018,
                "new_price_minor":70000,"bought_at":at.plus_minutes(-1),"bought_new":false,
                "paid_minor":60000,"value_minor":60000,"km":1,"condition":0.95,"insured":true,
                "loan":if debt>0 {Some(1)} else {None}}}],
            [1,{"type":"found_business","id":1,"name":"Lab Sorting","archetype":"shop",
                "pitch":"","fit":0.5,"capital_minor":15001,"district":"podilskyi",
                "city":"kyiv","target_staff":1,"wage_minor":0}]
        ]
    }));
    events.push(assets);
    if debt > 0 {
        effects.push((1, Delta::TakeLoan { loan: aiworld_core::model::Loan {
            id:1, kind:"auto".into(), principal_minor:debt, apr:0.12,
            payment_minor:1200, months_left:12, missed:0,
        }}));
    }
    if case == "endowed_heir" {
        let owned = event(json!({
            "type":"effects", "id":3, "cause":"lab: pre-existing heir inventory",
            "effects":[
                [3,{"type":"home","owns":true,"value_minor":700000,"district":"podilskyi"}],
                [3,{"type":"property_add","prop":{"id":1,"kind":"land","city":"kyiv",
                    "district":"podilskyi","area_m2":20.0,"paid_minor":40000,
                    "value_minor":40000,"bought_at":at.plus_minutes(-1)}}]
            ]
        }));
        events.push(owned);
    }
    if case == "negative_firm" {
        effects.push((1, Delta::BusinessCash { id: 1, amount: -30_002 }));
    }
    if matches!(case, "none" | "negative_firm") {
        effects.push((8, Delta::Stake { business: 1, pct: 0.5 }));
        effects.push((2, Delta::Employ { business: 1, wage_minor: 1234 }));
    }
    events.push(Event::Effects { id: 1, cause: "lab: links and liabilities".into(), effects });
    events.push(Event::Died { id:7, cause:"lab: prior history".into() });
    if case == "absent" {
        events.push(Event::Died { id:2, cause:"lab: prior history".into() });
    }
    if case == "closed" {
        events.push(Event::BusinessClosed { id:1, reason:"lab: closed earlier".into() });
    }
    events
}

fn snapshot(w: &World) -> Value {
    let mut people = serde_json::Map::new();
    for (id, r) in &w.residents {
        people.insert(id.to_string(), json!({
            "mother":r.mother, "father":r.father, "partner":r.partner,
            "alive":r.alive, "cash":r.cash_minor, "deposit":r.deposit_minor,
            "debt":r.loans.iter().map(|l| l.principal_minor).sum::<i64>(),
            "home":r.home_value_minor, "owns":r.owns_home, "skill":r.skill,
            "employer":r.employer, "profession":r.profession,
            "properties":r.properties.iter().map(|p| (p.id,p.value_minor,p.loan)).collect::<Vec<_>>(),
            "vehicles":r.vehicles.iter().map(|p| (p.id,p.value_minor,p.loan)).collect::<Vec<_>>()
        }));
    }
    let b = &w.businesses[&1];
    json!({"people":people, "company":{"owner":b.owner, "open":b.open, "cash":b.cash_minor,
          "stakes":b.stakes, "employees":b.employees, "reputation":b.reputation}})
}

fn replay_in_store(
    mut pack: Pack,
    dir: &Path,
    at: SimTime,
    prefix: &[(SimTime, Event)],
    normal: &Value,
) -> (Pack, Vec<Value>) {
    // Isolate the accepted prefix from unrelated events at the monthly boundary.
    // Two levels of repetition: normal open, then a physical second record
    // with a NEW Store seq. No calls to World::apply from the replay tests here.
    let path = dir.join("prefix.db");
    let store = Store::create(&path).unwrap();
    store.begin().unwrap();
    for (n, (t, ev)) in prefix.iter().enumerate() {
        assert_eq!(store.append(*t, ev).unwrap(), (n + 1) as i64);
    }
    store.meta_set("now", &at.0.to_string()).unwrap();
    store.commit().unwrap();
    let clean = Sim::open(&path, pack, brain()).unwrap();
    assert_eq!(normal, &snapshot(&clean.world));
    let original = serde_json::to_value(&clean.world.residents).unwrap();
    pack = clean.pack;
    let mut evidence = Vec::new();
    for (seq, (t, ev)) in prefix.iter().enumerate().filter(|(_, (t, _))| *t == at) {
        let duplicate = dir.join(format!("repeat-{}.db", ev.kind()));
        store.fork_to(&duplicate).unwrap();
        let copy = Store::open(&duplicate).unwrap();
        let new_seq = copy.append(*t, ev).unwrap();
        copy.commit().unwrap();
        drop(copy);
        assert_eq!(new_seq, prefix.len() as i64 + 1);
        let reloaded = Sim::open(&duplicate, pack, brain()).unwrap();
        let residents = serde_json::to_value(&reloaded.world.residents).unwrap();
        let changed: Vec<_> = original.as_object().unwrap().iter()
            .filter_map(|(id, person)| (&residents[id] != person).then_some(id)).collect();
        evidence.push(json!({
          "kind":ev.kind(), "source_seq":seq + 1, "inserted_seq":new_seq,
          "after":snapshot(&reloaded.world), "residents_changed":changed
        }));
        pack = reloaded.pack;
    }
    (pack, evidence)
}

fn play(pack: Pack, db: &Path, index: u64, case: &str, replay_mode: bool) -> Pack {
    let at = SimTime::from_ymd(2019, 2, 1);
    let seed = seed_for(index, at);
    let created = Sim::create(db, pack, seed, 0, brain()).unwrap();
    let before = at.plus_minutes(-1);
    for ev in roster(at, seed, case) {
        created.store.append(before, &ev).unwrap();
    }
    created.store.meta_set("now", &before.0.to_string()).unwrap();
    drop(created.store);
    let mut sim = Sim::open(db, created.pack, brain()).unwrap();
    let start = snapshot(&sim.world);
    sim.run_until(at).unwrap();

    let mut replay = World::default();
    let mut prefix = vec![];
    let mut accepted = vec![];
    let mut extra = 0;
    let mut death = false;
    // Keep only contiguous settlement events, before other residents' monthly charges.
    for (n, (t, ev)) in sim.store.load_events().unwrap().into_iter().enumerate() {
        if t == at {
            match &ev {
                Event::Died { id:1, .. } => death = true,
                Event::Estate { from:1, .. } | Event::Bequest { from:1, .. } => assert!(death),
                _ => break,
            }
        }
        replay.apply(t, &ev);
        if let Event::Estate { .. } = &ev {
            let cash = |w: &World| w.residents.values().map(|r| r.cash_minor).sum::<i64>();
            let mut duplicate = replay.clone();
            duplicate.apply(t, &ev);
            extra = cash(&duplicate) - cash(&replay);
        }
        prefix.push(json!({"seq":n+1,"t":t,"payload":ev}));
        if replay_mode {
            accepted.push((t, ev));
        }
    }
    assert!(death, "mortality fixture no longer matches the engine");
    let end = snapshot(&replay);
    drop(sim.store);
    let reopened = Sim::open(db, sim.pack, brain()).unwrap();
    assert_eq!(serde_json::to_value(&sim.world.residents).unwrap(),
               serde_json::to_value(&reopened.world.residents).unwrap());
    assert_eq!(serde_json::to_value(&sim.world.businesses).unwrap(),
               serde_json::to_value(&reopened.world.businesses).unwrap());
    let mut response = json!({"index":index,"seed":seed,"case":case,"at":at,"events":prefix,
                               "before":start,"after":end,"extra_on_duplicate":extra});
    let mut pack = reopened.pack;
    if replay_mode {
        let dir = db.with_extension("checks");
        std::fs::create_dir(&dir).unwrap();
        let (returned, evidence) = replay_in_store(pack, &dir, at, &accepted, &end);
        pack = returned;
        response["persisted_replay"] = json!(evidence);
    }
    println!("{}", response);
    pack
}

fn main() {
    let mut args = env::args().skip(1);
    let dir = args.next().unwrap();
    let replay_mode = args.next().as_deref() == Some("replay");
    let mut pack = Pack::load(Path::new("data/world/kyiv-2019")).unwrap();
    for (n, item) in args.enumerate() {
        let (index, case) = item.split_once(':').unwrap();
        let db = Path::new(&dir).join(format!("synthetic-{n}.db"));
        pack = play(pack, &db, index.parse().unwrap(), case, replay_mode);
    }
}
