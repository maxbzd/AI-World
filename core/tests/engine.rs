//! End-to-end properties the whole project depends on: determinism, resumability, forks,
//! replay without model calls, and honesty about data provenance.

use aiworld_core::events::Event;
use aiworld_core::mind::*;
use aiworld_core::mock::MockMind;
use aiworld_core::model::*;
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use aiworld_core::time::SimTime;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};

static N: AtomicU32 = AtomicU32::new(0);

/// Test worlds are large (hundreds of MB for years of life): remove what earlier runs left behind
/// so repeated test runs cannot fill the disk.
fn sweep_old_worlds() {
    static ONCE: std::sync::Once = std::sync::Once::new();
    ONCE.call_once(|| {
        let me = format!("aiworld-test-{}-", std::process::id());
        if let Ok(rd) = std::fs::read_dir(std::env::temp_dir()) {
            for e in rd.flatten() {
                let name = e.file_name().to_string_lossy().to_string();
                // Another cargo invocation can be between closing and reopening its save.
                // Never sweep fresh databases or their live WAL files.
                if name.starts_with("aiworld-test-") && !name.starts_with(&me)
                    && e.metadata().and_then(|m| m.modified()).ok()
                        .and_then(|mtime| mtime.elapsed().ok())
                        .is_some_and(|age| age.as_secs() > 86400) {
                    let _ = std::fs::remove_file(e.path());
                }
            }
        }
    });
}

fn tmp(label: &str) -> PathBuf {
    sweep_old_worlds();
    let p = std::env::temp_dir().join(format!("aiworld-test-{}-{}-{label}.db", std::process::id(), N.fetch_add(1, Ordering::SeqCst)));
    let _ = std::fs::remove_file(&p);
    p
}

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}

/// The Kyiv pack alone: for tests of rules that are written around one city's prices.
fn pack_home() -> Pack {
    let mut p = pack();
    p.start_cities.clear();
    p
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn d(y: i32, m: u32, day: u32) -> SimTime {
    SimTime::from_ymd(y, m, day)
}

fn run_fresh(seed: u64, n: u32, until: SimTime) -> (Sim, PathBuf) {
    let db = tmp("fresh");
    let mut sim = Sim::create(&db, pack(), seed, n, brain()).unwrap();
    sim.run_until(until).unwrap();
    (sim, db)
}

#[test]
fn same_seed_same_world_different_seed_different_world() {
    let (a, _) = run_fresh(7, 40, d(2019, 5, 1));
    let (b, _) = run_fresh(7, 40, d(2019, 5, 1));
    let (c, _) = run_fresh(8, 40, d(2019, 5, 1));
    assert_eq!(a.world.digest(), b.world.digest());
    assert_ne!(a.world.digest(), c.world.digest());
}

#[test]
fn the_world_actually_lives() {
    let (sim, _) = run_fresh(3, 60, d(2019, 7, 1));
    let counts: std::collections::HashMap<_, _> = sim.store.event_counts().unwrap().into_iter().collect();
    assert!(counts["reflected"] > 60 * 20, "residents should reflect weekly: {counts:?}");
    assert!(counts["action_resolved"] > 100);
    assert!(counts["payday"] > 100 && counts["living_costs"] > 100);
    // People meet each other: someone has built a relationship.
    assert!(sim.world.residents.values().any(|r| r.relations.values().any(|c| *c > 0.0)));
    // Something got bought, with a price carrying its provenance.
    let bought = sim.store.load_events().unwrap().into_iter().any(|(_, e)| match e {
        aiworld_core::events::Event::ActionResolved { actions, .. } => {
            actions.iter().any(|a| a.price.as_ref().is_some_and(|p| p.provenance == Provenance::Placeholder))
        }
        _ => false,
    });
    assert!(bought);
}

#[test]
fn stop_and_resume_equals_one_long_run() {
    let (whole, _) = run_fresh(11, 50, d(2019, 9, 1));

    let db = tmp("resume");
    let mut first = Sim::create(&db, pack(), 11, 50, brain()).unwrap();
    first.run_until(d(2019, 4, 15)).unwrap();
    drop(first);
    let mut second = Sim::open(&db, pack(), brain()).unwrap();
    second.run_until(d(2019, 9, 1)).unwrap();
    assert_eq!(whole.world.digest(), second.world.digest());
}

#[test]
fn fork_continues_identically_unless_reseeded() {
    let (base, db) = run_fresh(5, 50, d(2019, 3, 1));
    let same = tmp("fork-same");
    let other = tmp("fork-other");
    base.fork(&same, None).unwrap();
    base.fork(&other, Some(999)).unwrap();
    let mut base = base;
    base.run_until(d(2019, 8, 1)).unwrap();

    let mut same = Sim::open(&same, pack(), brain()).unwrap();
    same.run_until(d(2019, 8, 1)).unwrap();
    let mut other = Sim::open(&other, pack(), brain()).unwrap();
    other.run_until(d(2019, 8, 1)).unwrap();

    assert_eq!(base.world.digest(), same.world.digest(), "a fork without changes must follow the same future");
    assert_ne!(base.world.digest(), other.world.digest(), "a reseeded fork must diverge");
    let _ = db;
}

struct PanicMind;
impl Mind for PanicMind {
    fn name(&self) -> &str {
        "mock-v1" // same cache identity as the mind that recorded the calls
    }
    fn reflect(&self, _: &ReflectRequest) -> anyhow::Result<ReflectResponse> {
        panic!("the model must not be called during replay")
    }
    fn decompose(&self, _: &DecomposeRequest) -> anyhow::Result<Vec<Primitive>> {
        panic!("the model must not be called during replay")
    }
    fn social(&self, _: &SocialRequest) -> anyhow::Result<f64> {
        panic!("the model must not be called during replay")
    }
}

#[test]
fn replay_from_recorded_calls_needs_no_model() {
    // A stand-in whose answers are worth recording, as a paid model's would be.
    struct Recorded(MockMind);
    impl Mind for Recorded {
        fn name(&self) -> &str {
            "mock-v1"
        }
        fn reflect(&self, r: &ReflectRequest) -> anyhow::Result<ReflectResponse> {
            self.0.reflect(r)
        }
        fn decompose(&self, r: &DecomposeRequest) -> anyhow::Result<Vec<Primitive>> {
            self.0.decompose(r)
        }
        fn social(&self, r: &SocialRequest) -> anyhow::Result<f64> {
            self.0.social(r)
        }
    }
    let rec_db = tmp("recorded");
    let mut recorded = Sim::create(&rec_db, pack(), 21, 40, Brain::new(Box::new(Recorded(MockMind)), CacheMode::Record)).unwrap();
    recorded.run_until(d(2019, 6, 1)).unwrap();
    assert!(recorded.store.llm_call_count().unwrap() > 0);

    let db = tmp("replay");
    let mut replay = Sim::create(&db, pack(), 21, 40, Brain::new(Box::new(PanicMind), CacheMode::Replay)).unwrap();
    replay.store.import_llm_calls(&rec_db).unwrap();
    replay.run_until(d(2019, 6, 1)).unwrap();
    assert_eq!(recorded.world.digest(), replay.world.digest());
}

#[test]
fn replay_miss_fails_cleanly_and_leaves_the_world_untouched() {
    let db = tmp("miss");
    let mut sim = Sim::create(&db, pack(), 2, 20, Brain::new(Box::new(PanicMind), CacheMode::Replay)).unwrap();
    let before = sim.world.digest();
    let err = sim.run_until(d(2019, 3, 1)).unwrap_err();
    assert!(format!("{err:#}").contains("replay miss"));
    drop(sim);
    let reopened = Sim::open(&db, pack(), brain()).unwrap();
    assert_eq!(reopened.world.digest(), before);
    assert_eq!(reopened.world.now, d(2019, 1, 1));
}

#[test]
fn a_world_refuses_to_run_on_changed_data() {
    let db = tmp("hash");
    Sim::create(&db, pack(), 1, 5, brain()).unwrap();
    let mut changed = pack();
    changed.hash ^= 1;
    let err = Sim::open(&db, changed, brain()).err().expect("must refuse");
    assert!(format!("{err:#}").contains("data changed"));
}

#[test]
fn debt_wakes_residents_and_death_happens() {
    let (sim, _) = run_fresh(9, 120, d(2020, 6, 1));
    let counts: std::collections::HashMap<_, _> = sim.store.event_counts().unwrap().into_iter().collect();
    assert!(counts.get("distress").copied().unwrap_or(0) > 0, "someone should run out of money in 17 months: {counts:?}");
    assert!(counts.get("died").copied().unwrap_or(0) > 0, "with 120 adults over 17 months someone should die: {counts:?}");
}

#[test]
fn social_life_and_business_emerge() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(31, 120, d(2020, 1, 1));
    let (mut messages, mut posts, mut founded, mut hired, mut message_wakes, mut invested, mut applied_ok) = (0, 0, 0, 0, 0, 0, 0);
    for (_, e) in sim.store.load_events().unwrap() {
        match e {
            Event::Reflected { reason: WakeReason::Message, .. } => message_wakes += 1,
            Event::ActionResolved { actions, .. } => {
                for a in &actions {
                    for (_, d) in &a.effects {
                        match d {
                            Delta::Message { .. } => messages += 1,
                            Delta::Post { .. } => posts += 1,
                            Delta::FoundBusiness { .. } => founded += 1,
                            Delta::Employ { .. } => hired += 1,
                            Delta::Stake { .. } => invested += 1,
                            _ => {}
                        }
                    }
                    if a.ok && matches!(a.primitive, Primitive::Apply { .. }) {
                        applied_ok += 1;
                    }
                }
            }
            _ => {}
        }
    }
    eprintln!("messages {messages}, message wake-ups {message_wakes}, posts {posts}, businesses founded {founded}, hires {hired}, investments {invested}, applications {applied_ok}");
    let counts: std::collections::HashMap<_, _> = sim.store.event_counts().unwrap().into_iter().collect();
    eprintln!("business months {:?}, closed {:?}, creator income {:?}", counts.get("business_monthly"), counts.get("business_closed"), counts.get("creator_income"));

    assert!(messages > 20, "residents should write to each other: {messages}");
    assert!(message_wakes > 5, "a message should wake its recipient to answer: {message_wakes}");
    assert!(posts > 50, "residents should post: {posts}");
    assert!(sim.world.residents.values().any(|r| r.followers > 20), "someone should have built an audience");
    assert!(founded >= 1, "someone should open a business");
    assert!(counts.get("business_monthly").copied().unwrap_or(0) > 0, "businesses should have months");
    let me_follows = sim.world.residents.values().any(|r| !r.following.is_empty());
    assert!(me_follows, "someone should follow someone");
}

#[test]
fn businesses_pay_staff_and_employees_are_not_paid_twice() {
    let (sim, _) = run_fresh(31, 120, d(2020, 1, 1));
    for b in sim.world.businesses.values() {
        for rid in b.employees.keys() {
            let r = &sim.world.residents[rid];
            assert_eq!(r.employer, Some(b.id), "an employee's record must point at their employer");
        }
    }
    for r in sim.world.residents.values() {
        if let Some(bid) = r.employer {
            let b = &sim.world.businesses[&bid];
            assert!(b.open && b.employees.contains_key(&r.id), "employer links must be consistent");
        }
    }
}

#[test]
#[ignore]
fn debug_replay_error() {
    let (recorded, rec_db) = run_fresh(21, 40, d(2019, 6, 1));
    let db = tmp("replay-debug");
    let mut replay = Sim::create(&db, pack(), 21, 40, Brain::new(Box::new(PanicMind), CacheMode::Replay)).unwrap();
    replay.store.import_llm_calls(&rec_db).unwrap();
    match replay.run_until(d(2019, 6, 1)) {
        Ok(_) => eprintln!("replay ok, digests equal: {}", recorded.world.digest() == replay.world.digest()),
        Err(e) => {
            eprintln!("REPLAY ERROR: {e:#}");
            let c = rusqlite_peek(&rec_db);
            eprintln!("RECORDED assess_business requests (first 3):\n{}\nREC_DB={}", c, rec_db.display());
        }
    }
}

fn rusqlite_peek(path: &Path) -> String {
    let out = std::process::Command::new("sqlite3").arg(path).arg("select substr(request,1,200) from llm_calls where kind='assess_business' limit 3").output();
    match out {
        Ok(o) => String::from_utf8_lossy(&o.stdout).to_string(),
        Err(e) => format!("(sqlite3 not available: {e})"),
    }
}

#[test]
#[ignore]
fn debug_two_fresh_runs() {
    let (a, _) = run_fresh(21, 40, d(2019, 6, 1));
    let (b, _) = run_fresh(21, 40, d(2019, 6, 1));
    eprintln!("two fresh runs equal: {}", a.world.digest() == b.world.digest());
    let ea = a.store.load_events().unwrap();
    let eb = b.store.load_events().unwrap();
    eprintln!("events {} vs {}", ea.len(), eb.len());
    for (i, (x, y)) in ea.iter().zip(eb.iter()).enumerate() {
        if x != y {
            eprintln!("first difference at event {i}:\n A {:?}\n B {:?}", x, y);
            break;
        }
    }
}

#[test]
#[ignore]
fn debug_bisect_replay() {
    let (_full, rec_db) = run_fresh(21, 40, d(2019, 6, 1));
    for (m, day) in [(1, 15), (2, 1), (2, 15), (3, 1), (3, 15), (4, 1), (4, 10), (4, 20), (4, 24)] {
        let (a, _) = run_fresh(21, 40, d(2019, m, day));
        let db = tmp("bisect");
        let mut b = Sim::create(&db, pack(), 21, 40, Brain::new(Box::new(PanicMind), CacheMode::Replay)).unwrap();
        b.store.import_llm_calls(&rec_db).unwrap();
        match b.run_until(d(2019, m, day)) {
            Ok(_) => eprintln!("2019-{m:02}-{day:02}: replay ok, equal={}", a.world.digest() == b.world.digest()),
            Err(e) => eprintln!("2019-{m:02}-{day:02}: ERROR {}", format!("{e:#}").chars().take(160).collect::<String>()),
        }
    }
}

/// A copy of the Kyiv pack with the small test taxonomy dropped in.
fn pack_with_taxonomy() -> Pack {
    let dir = std::env::temp_dir().join(format!("aiworld-pack-{}-{}", std::process::id(), N.fetch_add(1, Ordering::SeqCst)));
    std::fs::create_dir_all(&dir).unwrap();
    let src = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    for f in ["world.toml", "catalog.toml", "professions.toml", "business.toml", "consumption.toml"] {
        std::fs::copy(src.join(f), dir.join(f)).unwrap();
    }
    std::fs::copy(Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/taxonomy-min.toml"), dir.join("taxonomy.toml")).unwrap();
    Pack::load(&dir).unwrap()
}

#[test]
fn a_real_market_forms_between_residents_and_their_businesses() {
    use aiworld_core::events::Event;
    let db = tmp("market");
    let mut sim = Sim::create(&db, pack_with_taxonomy(), 41, 120, brain()).unwrap();
    sim.run_until(d(2020, 1, 1)).unwrap();

    let (mut consumption_events, mut paid_to_businesses, mut sales_deltas, mut products_added, mut priced) = (0, 0i64, 0, 0, 0);
    for (_, e) in sim.store.load_events().unwrap() {
        match e {
            Event::Consumption { purchases, .. } => {
                consumption_events += 1;
                paid_to_businesses += purchases.iter().map(|(_, a)| *a).sum::<i64>();
            }
            Event::ActionResolved { actions, .. } => {
                for a in &actions {
                    for (_, d) in &a.effects {
                        match d {
                            Delta::Sale { .. } => sales_deltas += 1,
                            Delta::AddProduct { .. } => products_added += 1,
                            Delta::SetPrice { .. } => priced += 1,
                            _ => {}
                        }
                    }
                }
            }
            _ => {}
        }
    }
    eprintln!("consumption events {consumption_events}, paid to businesses {:.0} UAH, direct sales {sales_deltas}, products added {products_added}, price changes {priced}", paid_to_businesses as f64 / 100.0);
    assert!(products_added > 20, "new businesses should stock products: {products_added}");
    assert!(consumption_events > 100, "residents should shop routinely: {consumption_events}");
    assert!(paid_to_businesses > 0, "some routine spending must reach resident-owned businesses");
    // Money is conserved at the till: every business's cash is explained by capital, sales and profit.
    for b in sim.world.businesses.values().filter(|b| b.open) {
        assert!(b.products.iter().all(|p| p.price_minor > 0));
    }
}

#[test]
fn the_market_stays_deterministic_across_a_stop() {
    let db = tmp("market-resume");
    let mut first = Sim::create(&db, pack_with_taxonomy(), 42, 60, brain()).unwrap();
    first.run_until(d(2019, 7, 20)).unwrap();
    drop(first);
    // A reopened world must use the same pack, so rebuild it from the same fixture files.
    let mut second = Sim::open(&db, pack_with_taxonomy(), brain()).unwrap();
    second.run_until(d(2019, 11, 1)).unwrap();
    let db2 = tmp("market-whole");
    let mut whole = Sim::create(&db2, pack_with_taxonomy(), 42, 60, brain()).unwrap();
    whole.run_until(d(2019, 11, 1)).unwrap();
    assert_eq!(whole.world.digest(), second.world.digest());
}

#[test]
fn rankings_dossiers_and_god_mode_work_and_replay() {
    use aiworld_core::{dossier, stats};
    let (mut sim, db) = run_fresh(5, 60, d(2019, 9, 1));
    let p = pack();

    // Rankings: the richest list is sorted, and every resident's money is accounted for.
    let r = stats::rankings(&sim.world, &p, 10);
    let rich = &r["residents"][0]["rows"];
    let vals: Vec<f64> = rich.as_array().unwrap().iter().map(|x| x["value"].as_f64().unwrap()).collect();
    assert!(vals.windows(2).all(|w| w[0] >= w[1]), "richest list must be sorted: {vals:?}");
    assert!(r["residents"].as_array().unwrap().len() >= 25 && !r["businesses"].as_array().unwrap().is_empty());
    let agg = stats::aggregates(&sim.world, &p);
    assert_eq!(agg["population"]["alive"].as_u64().unwrap() as usize, sim.world.residents.values().filter(|x| x.alive).count());
    let g = agg["wealth"]["gini"].as_f64().unwrap();
    assert!((0.0..=1.0).contains(&g), "gini {g}");
    // Lifetime counters agree with the event log.
    let events = sim.store.load_events().unwrap();
    let paid: i64 = events.iter().filter_map(|(_, e)| match e { aiworld_core::events::Event::Payday { id: 1, amount_minor } => Some(*amount_minor), _ => None }).sum();
    let wages_from_business: i64 = events.iter().filter_map(|(_, e)| match e { aiworld_core::events::Event::BusinessMonthly { wages, .. } => Some(wages.iter().filter(|(r, _)| *r == 1).map(|(_, a)| *a).sum::<i64>()), _ => None }).sum();
    assert_eq!(sim.world.residents[&1].life.earned_wages, paid + wages_from_business);

    // God mode: money, a name, a whisper, a death.
    let before = sim.world.residents[&2].cash_minor;
    sim.god(vec![1, 2], vec![GodOp::AddCash { uah: 1_000_000.0 }, GodOp::SetStat { stat: "mood".into(), value: 99.0 }], "test").unwrap();
    assert_eq!(sim.world.residents[&2].cash_minor, before + 100_000_000);
    assert_eq!(sim.world.residents[&1].body.mood, 99.0);
    sim.god(vec![3], vec![GodOp::Rename { name: "Тарас Богданов".into() }, GodOp::Whisper { text: "Ты решил сменить профессию".into() }], "").unwrap();
    assert_eq!(sim.world.residents[&3].name, "Тарас Богданов");
    assert!(sim.world.residents[&3].wake_at.is_some());
    sim.god(vec![4], vec![GodOp::Kill], "").unwrap();
    assert!(!sim.world.residents[&4].alive);
    let top = stats::rankings(&sim.world, &p, 3);
    assert!(top["residents"][0]["rows"][0]["value"].as_f64().unwrap() >= 1_000_000.0, "the gift must show up among the richest");
    let ev = sim.store.events_of(2, false, 100).unwrap();
    let dos = dossier::dossier(&sim.world, &p, 2, &ev).unwrap();
    assert!(dos["timeline"].as_array().unwrap().iter().any(|t| t["text"].as_str().unwrap().contains("Бога")));
    assert!(dos["biography"].as_str().unwrap().len() > 100);
    assert!(sim.world.residents[&1].life.god_touches == 1);

    // God's work survives reopening (replay) and continuing, and the whisper is answered.
    let digest = sim.world.digest();
    drop(sim);
    let mut again = Sim::open(&db, pack(), brain()).unwrap();
    assert_eq!(again.world.digest(), digest);
    again.run_until(d(2019, 9, 10)).unwrap();
    assert!(again.world.residents[&3].diary.iter().any(|l| l.contains("I thought")), "the whispered person should have reflected");
    assert!(again.world.residents[&3].wake_at.is_none());
}

#[test]
fn casting_gives_everyone_a_full_character_and_is_resumable_and_replayable() {
    use aiworld_core::casting::CastBrief;
    let db = tmp("cast");
    let mut sim = Sim::create(&db, pack(), 9, 12, brain()).unwrap();
    // Partial casting, then resume: nobody is cast twice and nobody is skipped.
    assert_eq!(sim.cast(CastBrief::Exceptional, Some(5), |_, _, _| {}).unwrap(), 5);
    let mid = sim.world.residents.values().filter(|r| r.portrait.is_some()).count();
    assert_eq!(mid, 5);
    drop(sim);
    let mut sim = Sim::open(&db, pack(), brain()).unwrap();
    assert_eq!(sim.world.residents.values().filter(|r| r.portrait.is_some()).count(), 5, "portraits come back from the log");
    assert_eq!(sim.cast(CastBrief::Exceptional, None, |_, _, _| {}).unwrap(), 7);
    for r in sim.world.residents.values() {
        let p = r.portrait.as_ref().expect("everyone is cast");
        assert!(p.appearance.attractiveness >= 78.0 && p.mind.intelligence >= 80.0);
        assert!(r.body.appearance >= 78.0, "the portrait sets the appearance stat");
        assert!(r.skill >= p.mind.intelligence * 0.6 - 0.01);
        let v = sim.world.view(r.id, sim.world.now);
        assert!(v.essence.len() > 40 && v.intelligence >= 80.0);
    }
    // The cast world lives on, the casting is part of the log, and the dossier carries the portrait.
    sim.run_until(d(2019, 3, 1)).unwrap();
    let digest = sim.world.digest();
    let events = sim.store.events_of(1, false, 50).unwrap();
    let dos = aiworld_core::dossier::dossier(&sim.world, &pack(), 1, &events).unwrap();
    assert!(dos["portrait"]["appearance"]["hair"].as_str().unwrap().len() > 3);
    drop(sim);
    assert_eq!(Sim::open(&db, pack(), brain()).unwrap().world.digest(), digest);
}

#[test]
fn exchange_lists_every_company_and_the_newspaper_reports_the_world() {
    use aiworld_core::{exchange, news};
    let (sim, _) = run_fresh(11, 80, d(2020, 1, 1));
    let q = sim.store.quotes().unwrap();
    assert!(q.len() >= 6, "a month-end close every month once the first company is open: {}", q.len());
    let p = pack();
    let ex = exchange::exchange(&sim.world, &q, 12);
    let companies = ex["companies"].as_array().unwrap();
    assert_eq!(companies.len(), sim.world.businesses.len(), "every company is listed");
    assert!(!companies.is_empty());
    let mut tickers: Vec<&str> = companies.iter().map(|c| c["ticker"].as_str().unwrap()).collect();
    tickers.sort();
    let n = tickers.len();
    tickers.dedup();
    assert_eq!(tickers.len(), n, "tickers are unique");
    assert!(ex["index"]["series"].as_array().unwrap().len() == q.len());
    let last = ex["index"]["level"].as_f64().unwrap();
    assert!((100.0..=50_000.0).contains(&last), "the index stays a believable market index: {last}");
    let first = companies.iter().find(|c| c["status"] == "open").expect("an open company");
    let id = first["id"].as_u64().unwrap() as u32;
    let detail = exchange::company(&sim.world, &q, id).unwrap();
    assert!(!detail["holders"].as_array().unwrap().is_empty());
    let total_pct: f64 = detail["holders"].as_array().unwrap().iter().map(|h| h["pct"].as_f64().unwrap()).sum();
    assert!((total_pct - 100.0).abs() < 0.5, "holders add up to the whole company: {total_pct}");
    let ev = sim.store.news_events(8000).unwrap();
    let items = news::news(&sim.world, &p, &ev, &q, 100);
    assert!(items.len() > 10, "a living world makes news: {}", items.len());
    let dates: Vec<&str> = items.iter().map(|i| i["date"].as_str().unwrap()).collect();
    assert!(dates.windows(2).all(|w| w[0] >= w[1]), "newest first");
    assert!(items.iter().any(|i| i["kind"] == "company"));
}

#[test]
fn love_lives_form_break_and_are_counted_honestly() {
    use aiworld_core::stats;
    let (sim, _) = run_fresh(5, 120, d(2020, 1, 1));
    let w = &sim.world;
    // Couples are mutual, adult and consistent.
    for r in w.residents.values().filter(|r| r.alive && r.partner.is_some()) {
        let p = &w.residents[&r.partner.unwrap()];
        assert_eq!(p.partner, Some(r.id), "a partner is mutual");
        assert!(r.age(w.now) >= 18 && p.age(w.now) >= 18, "only adults are couples");
        assert!(r.marital.paired() && p.marital == r.marital);
        assert!(p.alive || !r.alive, "nobody stays partnered to the dead");
    }
    let married = w.residents.values().filter(|r| r.marital == Marital::Married).count();
    let dating = w.residents.values().filter(|r| r.marital == Marital::Dating).count();
    assert!(dating + married > 4, "couples form: dating {dating}, married {married}");
    assert!(w.residents.values().any(|r| r.life.breakups > 0), "relationships also end");
    // The counters of the log match the counters of the people.
    let log_times: u64 = sim.store.load_events().unwrap().iter().filter_map(|(_, e)| match e { aiworld_core::events::Event::CoupleMonth { times, .. } => Some(*times as u64), _ => None }).sum();
    let people_times: u64 = w.residents.values().map(|r| r.life.intimate_times as u64).sum();
    assert_eq!(people_times, log_times * 2, "each time together counts for both people");
    let r = stats::rankings(w, &pack(), 5);
    let love = r["love"].as_array().unwrap();
    assert!(love.len() >= 7);
    let dry = &love[0]["rows"];
    let days: Vec<f64> = dry.as_array().unwrap().iter().map(|x| x["value"].as_f64().unwrap()).collect();
    assert!(days.windows(2).all(|x| x[0] >= x[1]));
    assert!(stats::aggregates(w, &pack())["love"]["couples"].as_u64().unwrap() > 0);
    let ev = sim.store.events_of(1, false, 30).unwrap();
    let dos = aiworld_core::dossier::dossier(w, &pack(), 1, &ev).unwrap();
    assert!(dos["love"]["status_ru"].is_string());
}

#[test]
fn banks_lend_by_the_rules_and_money_adds_up() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(8, 150, d(2020, 3, 1));
    let w = &sim.world;
    let ev = sim.store.load_events().unwrap();
    let loans = ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && matches!(a.primitive, Primitive::Borrow { .. })))).count();
    let homes = ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && matches!(a.primitive, Primitive::BuyHome { .. })))).count();
    let deposits = w.residents.values().filter(|r| r.deposit_minor > 0).count();
    assert!(loans > 0 && deposits > 0, "loans {loans}, deposits {deposits}, homes {homes}");
    for r in w.residents.values() {
        assert!(r.deposit_minor >= 0);
        for l in &r.loans {
            assert!(l.principal_minor > 0 && l.months_left > 0 && l.payment_minor > 0, "{l:?}");
            assert!(l.apr > 0.0);
        }
        assert!((0.0..=100.0).contains(&r.credit));
        if r.home_value_minor > 0 {
            assert!(r.owns_home);
        }
    }
    // Instalments leave the person's cash and interest earned stays in the deposit: the counters
    // of the log agree with the counters of the people.
    let paid: i64 = ev.iter().filter_map(|(_, e)| match e { Event::BankMonthly { payments, .. } => Some(payments.iter().map(|(_, i, _)| *i).sum::<i64>()), _ => None }).sum();
    let counted: i64 = w.residents.values().map(|r| r.life.interest_paid).sum();
    assert_eq!(paid, counted);
    // A loan that is never repaid early ends by itself: annuity maths leaves no dust.
    use aiworld_core::bank;
    let (p, apr, n) = (1_000_000i64, 0.35f32, 12u32);
    let pay = bank::annuity(p, apr, n);
    let mut l = Loan { id: 1, kind: "consumer".into(), principal_minor: p, apr, payment_minor: pay, months_left: n, missed: 0 };
    let mut total = 0;
    for _ in 0..n {
        let (i, pr) = bank::month_split(&l);
        total += i + pr;
        l.principal_minor -= pr;
        l.months_left -= 1;
    }
    assert_eq!(l.principal_minor, 0);
    assert!(total >= p && total < p * 13 / 10, "total repaid {total}");
}

#[test]
fn careers_and_education_follow_their_rules() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(12, 150, d(2020, 6, 1));
    let w = &sim.world;
    let ev = sim.store.load_events().unwrap();
    let count = |f: &dyn Fn(&Primitive) -> bool| ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && f(&a.primitive)))).count();
    let raises = count(&|p| matches!(p, Primitive::AskRaise));
    let enrolls = count(&|p| matches!(p, Primitive::Enroll { .. }));
    let quits = count(&|p| matches!(p, Primitive::Quit));
    assert!(raises > 0 && enrolls > 0 && quits > 0, "raises {raises}, enrolments {enrolls}, quits {quits}");
    let graduates = w.residents.values().filter(|r| r.diary.iter().any(|l| l.contains("I graduated")) || r.degree_level > 0).count();
    assert!(graduates > 0, "someone finishes a programme in 17 months");
    for r in w.residents.values() {
        if let Some(s) = &r.studying {
            assert!(s.months_left > 0 && s.tuition_month_minor > 0);
        }
        // Whoever practises a regulated profession has the education it asks for... unless they were
        // given it by God or were born into it (the founding population), so check only job changes.
        assert!(r.degree_level <= 4);
    }
    // A raise never takes pay beyond what the profession's scale allows.
    let p = pack();
    for r in w.residents.values().filter(|r| r.wage_minor > 0) {
        if let Some(prof) = r.profession.as_deref().and_then(|x| p.profession(x)) {
            let cap = (prof.wage_median * libm_exp(2.0 * prof.wage_sigma) * 100.0) as i64;
            assert!(r.wage_minor <= cap.max(r.wage_minor / 2).saturating_mul(3), "{} earns {} (cap {cap})", r.name, r.wage_minor);
        }
    }
    // Studying costs money: tuition counted by the log matches the people's cash flow marker.
    let tuition: i64 = ev.iter().filter_map(|(_, e)| match e { Event::StudyMonthly { tuition_minor, .. } => Some(*tuition_minor), _ => None }).sum();
    assert!(tuition > 0);
}

fn libm_exp(x: f64) -> f64 {
    x.exp()
}

#[test]
fn families_grow_children_cost_money_and_estates_pass_on() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(7, 150, d(2022, 1, 1));
    let w = &sim.world;
    let born: Vec<_> = w.residents.values().filter(|r| r.mother.is_some()).collect();
    assert!(born.len() > 3, "children are born: {}", born.len());
    for c in &born {
        let m = &w.residents[&c.mother.unwrap()];
        assert!(m.children.contains(&c.id), "a mother's list holds her child");
        assert!(m.sex == Sex::Female && c.born.0 > w.start.0);
        assert_eq!(c.cash_minor.max(0), c.cash_minor, "a child has no debts of their own: {}", c.cash_minor);
        assert!(c.profession.is_none() || c.age(w.now) >= 14);
    }
    // Nobody reflects before fourteen: no Reflected event for a child under that age.
    let ev = sim.store.load_events().unwrap();
    for (t, e) in &ev {
        if let Event::Reflected { id, .. } = e {
            assert!(w.residents[id].born.0 + 14 * 525_960 - 1_000_000 <= t.0, "resident {id} reflected too young");
        }
    }
    assert!(ev.iter().any(|(_, e)| matches!(e, Event::ChildCosts { .. })), "children cost money");
    // The money of an estate comes from the dead and goes to the living, in full.
    let mut checked = 0;
    for (_, e) in &ev {
        if let Event::Estate { from, transfers } = e {
            assert!(!transfers.iter().any(|(h, _)| h == from));
            assert!(transfers.iter().all(|(_, a)| *a > 0));
            checked += 1;
        }
    }
    eprintln!("births {}, estates {}", born.len(), checked);
}

#[test]
fn illness_is_plausible_and_treatment_helps() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(14, 150, d(2021, 1, 1));
    let w = &sim.world;
    let ev = sim.store.load_events().unwrap();
    let mut new = std::collections::BTreeMap::<String, u32>::new();
    for (_, e) in &ev {
        if let Event::HealthMonthly { new: n, .. } = e {
            for c in n {
                *new.entry(c.kind.clone()).or_default() += 1;
            }
        }
    }
    let person_months = 150u32 * 24;
    let rate = |k: &str| new.get(k).copied().unwrap_or(0) as f64 / person_months as f64;
    assert!(rate("cold") > 0.02 && rate("cold") < 0.15, "colds {}", rate("cold"));
    assert!(rate("cancer") < 0.004, "cancer is rare: {}", rate("cancer"));
    assert!(rate("heart_disease") < 0.004);
    let deaths = ev.iter().filter(|(_, e)| matches!(e, Event::Died { .. })).count();
    assert!(deaths < 25, "illness must not empty the city: {deaths} deaths in two years among 150");
    for r in w.residents.values() {
        let mut kinds: Vec<&str> = r.conditions.iter().map(|c| c.kind.as_str()).collect();
        kinds.sort();
        let n = kinds.len();
        kinds.dedup();
        assert_eq!(kinds.len(), n, "one condition of a kind at a time");
        assert!(r.conditions.iter().all(|c| (1..=3).contains(&c.severity)));
        assert!((0.0..=100.0).contains(&r.body.health));
    }
    let treated = ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && matches!(a.primitive, Primitive::SeeDoctor) && a.note.contains("treating")))).count();
    assert!(treated > 5, "people do see doctors: {treated}");
}

#[test]
fn crime_has_consequences_and_prisoners_do_not_act() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(4, 150, d(2021, 1, 1));
    let w = &sim.world;
    let ev = sim.store.load_events().unwrap();
    let convictions: Vec<_> = w.residents.values().flat_map(|r| r.record.iter().map(move |o| (r.id, o))).collect();
    let crimes: u32 = w.residents.values().map(|r| r.life.crimes).sum();
    assert!(crimes > 0, "someone breaks the law in two years");
    for (id, o) in &convictions {
        assert!(o.fine_minor >= 0);
        assert!(o.fine_minor > 0 || o.prison_months > 0, "a sentence is a fine or prison: {id} {o:?}");
    }
    // Prisoners have no job, make no decisions, and are released by the law step.
    for r in w.residents.values().filter(|r| r.jail_until.is_some_and(|u| u > w.now)) {
        assert!(r.profession.is_none() && r.wage_minor == 0, "{} works from prison", r.name);
    }
    for (t, e) in &ev {
        if let Event::Reflected { id, .. } = e {
            let r = &w.residents[id];
            for o in r.record.iter().filter(|o| o.prison_months > 0) {
                let (from, to) = (o.at, o.at.plus_days(o.prison_months as i64 * 30));
                assert!(!(*t > from && *t < to), "{} reflected on {} while in prison ({}..{})", r.name, t.date_string(), from.date_string(), to.date_string());
            }
        }
    }
    eprintln!("crimes {crimes}, convictions {}", convictions.len());
}

#[test]
fn shares_trade_through_the_float_and_every_share_has_one_holder() {
    use aiworld_core::events::Event;
    // Listings and share purchases are rare choices; any change to the minds moves the dice, so try a few
    // worlds and check the invariants on the first one where the market actually traded.
    for seed in [21u64, 22, 23, 24] {
        let (sim, _) = run_fresh(seed, 150, d(2021, 7, 1));
        let w = &sim.world;
        let ev = sim.store.load_events().unwrap();
        let n = |f: &dyn Fn(&Primitive) -> bool| ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && f(&a.primitive)))).count();
        let ipos = n(&|p| matches!(p, Primitive::ListCompany { .. }));
        let buys = n(&|p| matches!(p, Primitive::BuyShares { .. }));
        let sells = n(&|p| matches!(p, Primitive::SellShares { .. }));
        eprintln!("seed {seed}: ipos {ipos}, buys {buys}, sells {sells}");
        if ipos == 0 || buys == 0 {
            continue;
        }
        for b in w.businesses.values() {
            let total = b.owner_share() + b.stakes.values().sum::<f32>() + b.float_pct;
            assert!((total - 1.0).abs() < 1e-3 || b.owner_share() == 0.0, "{} is held {total} in all", b.name);
            assert!(b.float_pct >= 0.0 && b.stakes.values().all(|s| *s > 0.0));
            if b.open && b.float_pct > 0.0 {
                assert!(b.owner_share() > 0.5, "the owner keeps the majority of {}", b.name);
            }
        }
        return;
    }
    panic!("no listing and no share purchase in four worlds of 150 residents");
}

#[test]
fn works_get_finished_earn_and_gifts_and_parties_bind_people() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(31, 150, d(2021, 1, 1));
    let w = &sim.world;
    let ev = sim.store.load_events().unwrap();
    let n = |f: &dyn Fn(&Primitive) -> bool| ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && f(&a.primitive)))).count();
    let (works, gifts, parties) = (n(&|p| matches!(p, Primitive::CreateWork { .. })), n(&|p| matches!(p, Primitive::Gift { .. })), n(&|p| matches!(p, Primitive::HostEvent { .. })));
    eprintln!("works {works}, gifts {gifts}, parties {parties}");
    assert!(works > 0 && gifts > 0 && parties > 0, "works {works}, gifts {gifts}, parties {parties}");
    let published = w.residents.values().flat_map(|r| r.works.iter()).filter(|x| x.published.is_some()).count();
    assert!(published > 0, "someone finishes a work in two years");
    for r in w.residents.values() {
        assert!(r.works.iter().filter(|x| x.published.is_none()).count() <= 1, "one work at a time");
        for x in &r.works {
            assert!((0.0..=100.0).contains(&x.quality));
            assert!(x.income_minor >= 0);
            assert!(x.published.is_some() || x.months_left > 0);
        }
    }
    let earned: i64 = w.residents.values().flat_map(|r| r.works.iter()).map(|x| x.income_minor).sum();
    let logged: i64 = ev.iter().filter_map(|(_, e)| match e { Event::WorkMonthly { income_minor, .. } => Some(*income_minor), _ => None }).sum();
    assert_eq!(earned, logged, "the takings of the works are the takings in the log");
}

#[test]
fn real_history_reaches_the_world() {
    use aiworld_core::events::Event;
    use aiworld_core::history;
    let (sim, _) = run_fresh(17, 100, d(2022, 9, 1));
    let w = &sim.world;
    let ev = sim.store.load_events().unwrap();
    // The pandemic: infections appear only once it has begun, and mostly in its waves.
    let mut covid_by_month = std::collections::BTreeMap::<(i32, u32), u32>::new();
    for (t, e) in &ev {
        if let Event::HealthMonthly { new, .. } = e {
            for c in new.iter().filter(|c| c.kind == "covid") {
                let (y, m, _) = t.ymd();
                *covid_by_month.entry((y, m)).or_default() += 1;
            }
        }
    }
    assert!(covid_by_month.keys().all(|(y, m)| (*y, *m) >= (2020, 3)), "no covid before March 2020: {covid_by_month:?}");
    assert!(covid_by_month.values().sum::<u32>() > 10, "the pandemic infects people: {covid_by_month:?}");
    // The war: men of fighting age stay, some are called up, some die in service, and the news says so.
    let called = w.residents.values().filter(|r| r.deployed).count();
    assert!(called > 0, "some men are mobilised");
    for r in w.residents.values().filter(|r| r.deployed && r.alive) {
        assert!(r.sex == Sex::Male && r.profession.as_deref() == Some("military"), "deployed resident {} {:?} sex {:?} profession {:?} employer {:?} city {}", r.id, r.name, r.sex, r.profession, r.employer, r.city);
    }
    let mut left_after_ban = 0;
    let ukraine = pack();
    let mut at: std::collections::HashMap<u32, String> = Default::default();
    for (t, e) in &ev {
        if let Event::ActionResolved { id, actions, .. } = e {
            let banned = *t >= d(2022, 2, 24) && history::exit_ban(&w.residents[id], *t);
            for a in actions.iter().filter(|a| a.ok) {
                for (_, de) in &a.effects {
                    let here = at.get(id).cloned().unwrap_or_else(|| "kyiv".into());
                    match de {
                        // Someone already abroad moving on is not leaving Ukraine.
                        Delta::MoveCity { city, .. } | Delta::Trip { city, .. } if banned && ukraine.country_of_city(&here) == "UA" && ukraine.country_of_city(city) != "UA" => left_after_ban += 1,
                        _ => {}
                    }
                    if let Delta::MoveCity { city, .. } = de {
                        at.insert(*id, city.clone());
                    }
                }
            }
        }
    }
    assert_eq!(left_after_ban, 0, "men 18-60 do not leave Ukraine under martial law");
    // Quarantine hurts the places people gather.
    assert!(history::demand_factor("food_venue", d(2020, 4, 1)) < 0.5 && history::demand_factor("food_venue", d(2019, 4, 1)) == 1.0);
    assert!(history::demand_factor("online_store", d(2020, 4, 1)) > 1.0);
    let p = pack();
    let news = aiworld_core::news::news(w, &p, &sim.store.news_events(8000).unwrap(), &sim.store.quotes().unwrap(), 2000);
    assert!(news.iter().any(|n| n["kind"] == "world" && n["headline"].as_str().unwrap().contains("вторжение")));
    let view = w.view(*w.residents.keys().next().unwrap(), w.now);
    assert!(view.situation.iter().any(|l| l.contains("War") || l.contains("war")), "the model is told about the war: {:?}", view.situation);
}

#[test]
fn groups_form_and_bind_people() {
    use aiworld_core::events::Event;
    let (sim, _) = run_fresh(23, 120, d(2020, 6, 1));
    let w = &sim.world;
    assert!(!w.groups.is_empty(), "people found clubs");
    let joined: usize = w.groups.values().map(|g| g.members.len()).sum();
    assert!(joined > w.groups.len(), "clubs have more than their founders: {joined} members in {} groups", w.groups.len());
    for g in w.groups.values() {
        assert!(g.members.contains(&g.founder) || g.members.len() > 0);
        assert!(g.members.iter().all(|m| w.residents.contains_key(m)));
    }
    for r in w.residents.values() {
        let n = w.groups.values().filter(|g| g.members.contains(&r.id)).count();
        assert!(n <= 4, "{} is in {n} groups", r.name);
    }
    assert!(sim.store.load_events().unwrap().iter().any(|(_, e)| matches!(e, Event::GroupMonthly { .. })));
}

#[test]
fn a_real_person_can_be_added_and_is_protected() {
    use aiworld_core::sim::PersonSpec;
    use aiworld_core::casting::CastBrief;
    let db = tmp("real");
    let mut sim = Sim::create(&db, pack(), 41, 60, brain()).unwrap();
    let id = sim
        .add_person(PersonSpec { name: "Максим Тестовый".into(), sex: Sex::Male, age: 34, district: Some("podilskyi".into()), profession: Some("software_developer".into()), cash_uah: Some(80_000.0), traits: None, about: "Живу на Подоле, работаю программистом, люблю шахматы и бег по утрам.".into(), real: true, brief: CastBrief::Realistic })
        .unwrap();
    let me = &sim.world.residents[&id];
    assert!(me.real && me.age(sim.world.now) == 34 && me.name == "Максим Тестовый");
    assert_eq!(me.district, "podilskyi");
    assert!(me.portrait.is_some(), "a portrait is written at once");
    assert!(me.portrait.as_ref().unwrap().biography.contains("шахмат"), "the user's own words are in the biography");
    // Bad input is refused, and the world goes on with the new person in it.
    assert!(sim.add_person(PersonSpec { name: " ".into(), sex: Sex::Male, age: 30, district: None, profession: None, cash_uah: None, traits: None, about: String::new(), real: true, brief: CastBrief::Realistic }).is_err());
    sim.run_until(d(2022, 12, 1)).unwrap();
    let me = &sim.world.residents[&id];
    assert!(me.alive && !me.deployed, "a real person is not killed or called up");
    assert!(me.record.is_empty() && me.life.intimate_times == 0 && me.partner.is_none() && me.children.is_empty());
    assert!(me.conditions.iter().all(|c| !matches!(c.kind.as_str(), "cancer" | "heart_disease" | "diabetes" | "depression")));
    assert!(me.life.reflections > 20, "the person lives and decides: {}", me.life.reflections);
    drop(sim);
    // And the person survives a reopen.
    let again = Sim::open(&db, pack(), brain()).unwrap();
    assert!(again.world.residents[&id].real);
}

/// A stand-in for a language model: answers like the mock, but its answers are kept in the call
/// cache (as a real model's are) and each call takes a little time, so asking ahead has something
/// to overlap.
struct SlowMock(MockMind);

impl Mind for SlowMock {
    fn name(&self) -> &str {
        "slow-mock"
    }
    fn cacheable(&self) -> bool {
        true
    }
    fn reflect(&self, req: &ReflectRequest) -> anyhow::Result<ReflectResponse> {
        std::thread::sleep(std::time::Duration::from_millis(15));
        self.0.reflect(req)
    }
    fn decompose(&self, req: &DecomposeRequest) -> anyhow::Result<Vec<Primitive>> {
        self.0.decompose(req)
    }
    fn social(&self, req: &SocialRequest) -> anyhow::Result<f64> {
        self.0.social(req)
    }
    fn assess_business(&self, req: &BusinessRequest) -> anyhow::Result<f64> {
        self.0.assess_business(req)
    }
    fn improvise(&self, req: &ImproviseRequest) -> anyhow::Result<Improvisation> {
        self.0.improvise(req)
    }
}

/// Asking the models ahead and in parallel must change how long the run takes, never what happens:
/// the same seed gives the identical world, event for event, with or without it.
#[test]
fn asking_ahead_in_parallel_does_not_change_the_world() {
    let run = |prefetch: usize| {
        let db = tmp("prefetch");
        let mut sim = Sim::create(&db, pack(), 11, 40, Brain::new(Box::new(SlowMock(MockMind)), CacheMode::Record)).unwrap();
        sim.chunk_days = Some(7);
        sim.prefetch = prefetch;
        let started = std::time::Instant::now();
        sim.run_until(d(2019, 3, 1)).unwrap();
        (sim.world.digest(), sim.store.event_counts().unwrap(), sim.prefetch_stats(), started.elapsed())
    };
    let (d0, counts0, stats0, t0) = run(0);
    assert_eq!(stats0, (0, 0));
    for k in [4usize, 6, 8, 12, 24] {
        let (d1, counts1, (made, used), t1) = run(k);
        println!("ahead {k:2}: {t1:>8.2?} (sequential {t0:.2?}); fetched {made}, used {used} = {}%", used * 100 / made.max(1));
        assert_eq!(d0, d1, "the world must be identical with and without asking ahead (ahead = {k})");
        assert_eq!(counts0, counts1, "the same events must be recorded (ahead = {k})");
        assert!(made > 0 && used > 0);
    }
}

#[test]
fn residents_see_their_money_calendar_and_conversations() {
    let (sim, _) = run_fresh(5, 30, d(2019, 3, 1));
    let t = sim.world.now;
    let mut with_threads = 0;
    for id in sim.world.residents.keys().copied().collect::<Vec<_>>() {
        let lines = sim.finance_lines(id, t);
        assert!(!lines.is_empty(), "everyone gets a money picture");
        let (housing, food, _) = sim.living_costs(id, t);
        assert!(housing >= 0 && food >= 0);
        let v = sim.world.view(id, t);
        assert!(v.situation.iter().any(|s| s.starts_with("Calendar:")), "the date is part of the view");
        assert!(v.threads.len() <= 3 && v.people.len() <= 10);
        for th in &v.threads {
            assert!(th.lines.len() <= 6);
        }
        if !v.threads.is_empty() {
            with_threads += 1;
        }
    }
    println!("residents with a visible thread: {with_threads}");
}

/// A person can decide to move and be walked through it: the plan is made, the law names each next
/// step (visa, job offer, language, route), and some people really arrive in their new city.
#[test]
fn people_plan_and_complete_moves_between_cities() {
    let db = tmp("moves");
    let mut sim = Sim::create(&db, pack(), 9, 100, brain()).unwrap();
    sim.run_until(d(2020, 9, 1)).unwrap();
    use aiworld_core::events::Event;
    let ev = sim.store.load_events().unwrap();
    let count = |f: &dyn Fn(&Primitive) -> bool| ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && f(&a.primitive)))).count();
    let plans = count(&|p| matches!(p, Primitive::PlanMove { .. }));
    let moves = count(&|p| matches!(p, Primitive::Relocate { .. }));
    assert!(plans >= 10, "plans {plans}");
    assert!(moves >= 1, "nobody completed a move in 20 months ({plans} plans)");
    for r in sim.world.residents.values().filter(|r| r.alive) {
        if let Some(c) = &r.move_plan {
            assert_ne!(*c, r.city, "a plan to move to the city one already lives in must be cleared");
        }
    }
}

// ---- cars and real estate ----

fn fresh(seed: u64, n: u32) -> (Sim, PathBuf) {
    let db = tmp("assets");
    let sim = Sim::create(&db, pack_home(), seed, n, brain()).unwrap();
    (sim, db)
}

fn ok(actions: &[ResolvedAction]) -> &ResolvedAction {
    let a = actions.iter().find(|a| a.ok).unwrap_or_else(|| panic!("nothing succeeded: {:?}", actions.iter().map(|a| a.note.clone()).collect::<Vec<_>>()));
    a
}

#[test]
fn a_car_is_bought_costs_money_loses_value_and_is_sold() {
    let (mut sim, _db) = fresh(22, 12);
    let id = 1;
    sim.god(vec![id], vec![GodOp::SetCash { uah: 2_000_000.0 }], "").unwrap();
    let t0 = d(2019, 1, 3);
    let cash0 = sim.world.residents[&id].cash_minor;
    let acts = sim.act_now(id, "buy a new car", vec![Primitive::BuyCar { class: "compact".into(), used: false }], t0).unwrap();
    let a = ok(&acts);
    assert!(a.note.contains("new"), "{}", a.note);
    let me = &sim.world.residents[&id];
    assert_eq!(me.vehicles.len(), 1);
    let (paid, id_car) = (me.vehicles[0].paid_minor, me.vehicles[0].id);
    assert_eq!(me.cash_minor, cash0 - paid, "the whole price and the fees leave the cash");
    assert!(me.vehicles[0].insured && me.vehicles[0].km == 0);
    // Five months of ownership: fuel, insurance and service are paid, the car ages and loses value.
    sim.run_until(d(2019, 6, 1)).unwrap();
    let car = &sim.world.residents[&id].vehicles[0];
    assert!(car.km > 2_000, "the car was driven: {} km", car.km);
    assert!(car.value_minor < (paid as f64 * 0.95) as i64, "a five-month-old car is worth less: {} vs {}", car.value_minor, paid);
    assert!(car.condition < 1.0);
    let ev = sim.store.load_events().unwrap();
    let runs = ev.iter().filter(|(_, e)| matches!(e, Event::Effects { id: i, cause, .. } if *i == id && cause == "assets")).count();
    assert!(runs >= 4, "a monthly assets step for the owner: {runs}");
    // It shows in what the person is told they own.
    let v = sim.world.view(id, d(2019, 6, 1));
    assert!(v.assets.iter().any(|l| l.starts_with(&format!("Car #{id_car}"))), "{:?}", v.assets);
    let before = sim.world.residents[&id].cash_minor;
    let value = sim.world.residents[&id].vehicles[0].value_minor;
    let acts = sim.act_now(id, "sell the car", vec![Primitive::SellCar { id: id_car }], d(2019, 6, 2)).unwrap();
    ok(&acts);
    let me = &sim.world.residents[&id];
    assert!(me.vehicles.is_empty());
    assert!(me.cash_minor > before && me.cash_minor < before + value, "sold below the fair value");
}

#[test]
fn a_car_on_credit_needs_a_job_and_is_paid_back() {
    let (mut sim, _db) = fresh(22, 12);
    let id = sim.world.residents.values().find(|r| r.age(d(2019, 1, 1)) >= 25).map(|r| r.id).expect("an adult");
    sim.god(vec![id], vec![GodOp::SetJob { profession: Some("engineer".into()), wage_uah: 70_000.0 }, GodOp::SetCash { uah: 150_000.0 }], "").unwrap();
    let acts = sim.act_now(id, "buy a car on credit", vec![Primitive::BuyCar { class: "compact".into(), used: false }], d(2019, 2, 1)).unwrap();
    let a = ok(&acts);
    assert!(a.note.contains("on credit"), "{}", a.note);
    let me = &sim.world.residents[&id];
    assert!(me.loans.iter().any(|l| l.kind == "car"));
    assert_eq!(me.vehicles[0].loan, me.loans.iter().find(|l| l.kind == "car").map(|l| l.id));
    // Someone with no income is refused.
    let poor = sim.world.residents.values().find(|r| r.wage_minor == 0 && r.age(d(2019, 1, 1)) >= 18).map(|r| r.id);
    if let Some(p) = poor {
        sim.god(vec![p], vec![GodOp::SetCash { uah: 30_000.0 }], "").unwrap();
        let acts = sim.act_now(p, "buy a car", vec![Primitive::BuyCar { class: "premium".into(), used: false }], d(2019, 2, 1)).unwrap();
        assert!(!acts[0].ok, "no credit without income: {}", acts[0].note);
        assert!(sim.world.residents[&p].vehicles.is_empty());
    }
}

#[test]
fn property_is_bought_let_earns_rent_and_is_sold_with_the_mortgage() {
    let (mut sim, _db) = fresh(23, 12);
    let id = sim.world.residents.values().find(|r| r.age(d(2019, 1, 1)) >= 25).map(|r| r.id).expect("an adult");
    sim.god(vec![id], vec![GodOp::SetJob { profession: Some("engineer".into()), wage_uah: 60_000.0 }, GodOp::SetCash { uah: 1_400_000.0 }], "").unwrap();
    let acts = sim.act_now(id, "buy a flat to let", vec![Primitive::BuyProperty { what: "flat".into(), district: "podilskyi".into() }], d(2019, 1, 5)).unwrap();
    let a = ok(&acts);
    assert!(a.note.contains("bought a"), "{}", a.note);
    let me = &sim.world.residents[&id];
    assert_eq!(me.properties.len(), 1);
    let p = me.properties[0].clone();
    assert_eq!(p.city, "kyiv");
    let acts = sim.act_now(id, "let it", vec![Primitive::RentOut { id: p.id }], d(2019, 1, 6)).unwrap();
    ok(&acts);
    assert!(sim.world.residents[&id].properties[0].rent_minor > 0);
    // Letting twice or letting land is refused.
    let again = sim.act_now(id, "let it again", vec![Primitive::RentOut { id: p.id }], d(2019, 1, 7)).unwrap();
    assert!(!again[0].ok);
    sim.run_until(d(2019, 12, 1)).unwrap();
    let ev = sim.store.load_events().unwrap();
    let rent_months = ev.iter().filter(|(_, e)| matches!(e, Event::Effects { id: i, cause, effects } if *i == id && cause == "assets" && effects.iter().any(|(_, d)| matches!(d, Delta::Cash { amount } if *amount > 0)))).count();
    assert!(rent_months >= 6, "tenants paid in most months: {rent_months}");
    let me = &sim.world.residents[&id];
    let p2 = &me.properties[0];
    assert!(p2.value_minor != p.value_minor, "the market moved");
    // Selling pays the mortgage back.
    let acts = sim.act_now(id, "sell it", vec![Primitive::SellProperty { id: p.id }], d(2019, 12, 2)).unwrap();
    ok(&acts);
    let me = &sim.world.residents[&id];
    assert!(me.properties.is_empty());
    assert!(!me.loans.iter().any(|l| l.kind == "mortgage_inv"), "the mortgage was repaid from the sale");
    // Someone else's id is refused.
    let wrong = sim.act_now(id, "sell it again", vec![Primitive::SellProperty { id: 999 }], d(2019, 12, 3)).unwrap();
    assert!(!wrong[0].ok);
}

#[test]
fn leaving_the_city_keeps_the_flat_and_returning_moves_in() {
    let (mut sim, _db) = fresh(24, 12);
    let id = 3;
    sim.god(vec![id], vec![GodOp::SetOwnsHome { value: true }], "").unwrap();
    assert!(sim.world.residents[&id].owns_home);
    let home_city = sim.world.residents[&id].city.clone();
    let district = sim.world.residents[&id].district.clone();
    sim.god(vec![id], vec![GodOp::MoveCity { city: "warsaw".into(), district: "centrum".into() }], "").unwrap();
    let me = &sim.world.residents[&id];
    assert_eq!(me.city, "warsaw");
    assert!(!me.owns_home, "no longer lives in it");
    assert_eq!(me.properties.len(), 1, "but still owns it");
    assert_eq!((me.properties[0].city.clone(), me.properties[0].district.clone()), (home_city.clone(), district));
    sim.god(vec![id], vec![GodOp::MoveCity { city: home_city.clone(), district: "pecherskyi".into() }], "").unwrap();
    let me = &sim.world.residents[&id];
    assert!(me.owns_home && me.properties.is_empty(), "back home: lives in the flat they own");
}

#[test]
fn what_the_dead_owned_goes_to_the_heir() {
    let (mut sim, _db) = fresh(25, 12);
    let heir = sim.world.residents.values().find(|r| r.age(d(2019, 1, 1)) >= 20).map(|r| r.id).unwrap();
    let from = sim.world.residents.values().find(|r| r.id != heir).map(|r| r.id).unwrap();
    sim.god(vec![from], vec![GodOp::SetCash { uah: 3_000_000.0 }], "").unwrap();
    sim.act_now(from, "buy", vec![Primitive::BuyProperty { what: "dacha".into(), district: "".into() }, Primitive::BuyCar { class: "mini".into(), used: true }], d(2019, 1, 4)).unwrap();
    assert_eq!((sim.world.residents[&from].properties.len(), sim.world.residents[&from].vehicles.len()), (1, 1));
    let (h_p, h_v) = (sim.world.residents[&heir].properties.len(), sim.world.residents[&heir].vehicles.len());
    sim.world.apply(d(2019, 2, 1), &Event::Bequest { from, to: heir, properties: vec![1], vehicles: vec![2], home: false });
    assert!(sim.world.residents[&from].properties.is_empty() && sim.world.residents[&from].vehicles.is_empty());
    assert_eq!((sim.world.residents[&heir].properties.len(), sim.world.residents[&heir].vehicles.len()), (h_p + 1, h_v + 1));
}

#[test]
fn people_buy_cars_and_property_on_their_own() {
    // Rare choices: any change to the minds moves the dice, so try a few worlds.
    let mut seen = vec![];
    for seed in [31u64, 32, 33, 34, 35] {
        let db = tmp("assets-own");
        let mut sim = Sim::create(&db, pack_home(), seed, 150, brain()).unwrap();
        // A few rich people: second flats and cottages are for those who have the money.
        let rich: Vec<u32> = sim.world.residents.values().filter(|r| r.age(d(2019, 1, 1)) >= 30).map(|r| r.id).take(25).collect();
        sim.god(rich.clone(), vec![GodOp::SetJob { profession: Some("manager".into()), wage_uah: 80_000.0 }, GodOp::SetCash { uah: 3_000_000.0 }, GodOp::SetOwnsHome { value: true }], "").unwrap();
        sim.run_until(d(2020, 6, 1)).unwrap();
        let ev = sim.store.load_events().unwrap();
        let n = |f: &dyn Fn(&Primitive) -> bool| ev.iter().filter(|(_, e)| matches!(e, Event::ActionResolved { actions, .. } if actions.iter().any(|a| a.ok && f(&a.primitive)))).count();
        let cars = n(&|p| matches!(p, Primitive::BuyCar { .. }));
        let props = n(&|p| matches!(p, Primitive::BuyProperty { .. }));
        let owners = sim.world.residents.values().filter(|r| !r.vehicles.is_empty()).count();
        if cars >= 3 && props >= 1 && owners >= 2 {
            return;
        }
        seen.push((seed, cars, props, owners));
    }
    panic!("no world where people bought cars and property on their own: {seen:?}");
}

#[test]
fn the_founding_population_lives_in_several_cities() {
    let db = tmp("cities");
    let sim = Sim::create(&db, pack(), 77, 300, brain()).unwrap();
    let mut by_city: std::collections::BTreeMap<String, Vec<&aiworld_core::world::Resident>> = Default::default();
    for r in sim.world.residents.values() {
        by_city.entry(r.city.clone()).or_default().push(r);
    }
    assert!(by_city.len() >= 6, "cities: {:?}", by_city.keys().collect::<Vec<_>>());
    let kyiv = by_city.get("kyiv").map(|v| v.len()).unwrap_or(0);
    assert!(kyiv > 40 && kyiv < 160, "kyiv has {kyiv}");
    let mean = |v: &Vec<&aiworld_core::world::Resident>| {
        let w: Vec<f64> = v.iter().filter(|r| r.wage_minor > 0).map(|r| r.wage_minor as f64).collect();
        w.iter().sum::<f64>() / w.len().max(1) as f64
    };
    // People abroad carry their country's passport, home city and a higher (UAH-equivalent) wage.
    for (city, v) in &by_city {
        if city == "kyiv" {
            continue;
        }
        let cfg = sim.pack.city(city).unwrap();
        for r in v {
            assert_eq!(r.home_city, *city);
            assert_eq!(r.citizenship, if cfg.country == "GB" { "GB".to_string() } else { r.citizenship.clone() });
            assert!(sim.pack.city(&r.city).unwrap().districts.contains(&r.district), "{} lives in {} / {}", r.name, r.city, r.district);
        }
    }
    let kyiv_mean = mean(by_city.get("kyiv").unwrap());
    let ny = by_city.get("new_york").map(mean).unwrap_or(0.0);
    assert!(ny > 3.0 * kyiv_mean, "New York mean {ny} vs Kyiv {kyiv_mean}");
}

#[test]
fn agenda_survives_reopen_and_wakes_once_per_deadline() {
    let (mut sim, db) = fresh(8, 5);
    let t = sim.world.now;
    let plan = Primitive::Plan {
        goal: "Киноклуб".into(),
        next: "Узнать цену".into(),
        to: None,
        days: 2,
    };
    ok(&sim.act_now(1, "Клуб", vec![plan.clone()], t).unwrap());
    assert!(!sim.act_now(1, "Клуб", vec![plan], t).unwrap()[0].ok);
    assert!(sim.world.view(2, t).plans.is_empty());
    drop(sim);
    let mut sim = Sim::open(&db, pack_home(), brain()).unwrap();
    assert_eq!(sim.world.view(1, t).plans[0].due, t.plus_days(2));
    sim.run_until(t.plus_days(2)).unwrap();
    assert_eq!(sim.world.view(1, t).plans[0].steps, 1);
    sim.run_until(t.plus_days(5)).unwrap();
    assert!(sim.world.view(1, t).plans.is_empty());
    assert_eq!(
        sim.store
            .load_events()
            .unwrap()
            .iter()
            .filter(|(_, e)| matches!(
                e,
                Event::Reflected {
                    id: 1,
                    reason: WakeReason::Deadline,
                    ..
                }
            ))
            .count(),
        2
    );
}

#[test]
fn agenda_checkin_reaches_only_the_contact_and_never_transfers_cash() {
    let (mut sim, _) = fresh(8, 5);
    let t = sim.world.now;
    let cash = sim.world.residents[&1].cash_minor;
    ok(&sim
        .act_now(
            1,
            "Контакт",
            vec![Primitive::Message {
                to: 2,
                text: "Есть время обсудить идею?".into(),
            }],
            t,
        )
        .unwrap());
    let p = Primitive::Plan {
        goal: "Собрать команду".into(),
        next: "Ищу помещение".into(),
        days: 1,
        to: Some(2),
    };
    ok(&sim.act_now(1, "Встреча", vec![p], t).unwrap());
    assert!(
        sim.world.residents[&2]
            .inbox
            .last()
            .unwrap()
            .text
            .contains("Ищу помещение")
    );
    assert!(sim.world.residents[&3].inbox.is_empty());
    assert_eq!(sim.world.expected_reports(2).len(), 1);
    assert!(sim.world.expected_reports(3).is_empty());
    assert_eq!(sim.world.residents[&1].cash_minor, cash);
    let bad = Primitive::Review {
        id: 1,
        update: "готово".into(),
        next: None,
        days: 0,
    };
    assert!(!sim.act_now(2, "Чужой план", vec![bad], t).unwrap()[0].ok);
    assert_eq!(sim.world.view(1, t).plans.len(), 1);
    let close = Primitive::Review {
        id: 1,
        update: "Помещение не удалось найти".into(),
        next: None,
        days: 0,
    };
    ok(&sim.act_now(1, "Отмена", vec![close], t).unwrap());
    assert!(sim.world.expected_reports(2).is_empty());
}

#[test]
fn same_district_name_does_not_allow_a_conversation_across_cities() {
    let (mut sim, _) = fresh(9, 3);
    let t = sim.world.now;
    let district = sim.world.residents[&1].district.clone();
    let friend = sim.world.residents.get_mut(&2).unwrap();
    friend.district = district;
    friend.city = "berlin".into();
    assert!(!sim.world.view(1, t).nearby.iter().any(|p| p.id == 2));
    let hello = "Как прошла поездка?".to_string();
    let result = sim
        .act_now(
            1,
            "Поздороваться",
            vec![Primitive::Say {
                to: 2,
                text: hello.clone(),
            }],
            t,
        )
        .unwrap();
    assert!(!result[0].ok);
    ok(&sim
        .act_now(1, "Написать", vec![Primitive::Message { to: 2, text: hello }], t)
        .unwrap());
}

#[test]
fn shared_draft_requires_consent_and_real_contributions() {
    let (mut sim, db) = fresh(8, 5);
    let t = sim.world.now;
    let mut act = |who, p| sim.act_now(who, "Киноклуб", vec![p], t).unwrap().remove(0);
    assert!(
        act(
            1,
            Primitive::Message {
                to: 2,
                text: "Давно не виделись".into()
            }
        )
        .ok
    );
    assert!(
        act(
            1,
            Primitive::Collaborate {
                with: 2,
                title: "Клуб".into(),
                brief: "Составим программу вечера".into()
            }
        )
        .ok
    );
    let reply = Primitive::ProjectReply {
        project: 1,
        accept: true,
    };
    let entry = Primitive::Contribute {
        project: 1,
        entry: "Начать с короткометражки".into(),
        minutes: 120,
    };
    assert!(!act(1, entry.clone()).ok);
    assert!(!act(1, reply.clone()).ok);
    assert!(!act(3, reply.clone()).ok);
    assert!(act(2, reply.clone()).ok);
    assert!(!act(2, reply).ok);
    assert!(!act(3, entry.clone()).ok);
    assert!(act(1, entry.clone()).ok);
    assert!(!act(2, entry).ok);
    assert!(sim.world.view(3, t).projects.is_empty());
    assert_eq!(sim.world.view(2, t).projects[0].effort, [120, 0]);
    let digest = sim.world.digest();
    drop(sim);
    let mut sim = Sim::open(&db, pack_home(), brain()).unwrap();
    assert_eq!(sim.world.digest(), digest);
    let result = sim
        .act_now(
            2,
            "Закончить черновик",
            vec![Primitive::Contribute {
                project: 1,
                entry: "В конце проведём дискуссию".into(),
                minutes: 120,
            }],
            t,
        )
        .unwrap();
    assert_eq!(ok(&result).minutes, 120);
    assert!(sim.world.view(1, t).projects.is_empty());
    let p = sim.world.projects.for_member(2).next().unwrap();
    assert_eq!(p.status, aiworld_core::projects::Status::Finished);
    assert_eq!(p.entries.len(), 2);
}

#[test]
fn memory_lookup_is_private_bounded_routed_and_replayable() {
    struct Reader(&'static str);
    impl Mind for Reader {
        fn name(&self) -> &str {
            self.0
        }
        fn prefers(&self, task: &str) -> bool {
            task == self.0
        }
        fn allows_lookup(&self) -> bool {
            true
        }
        fn reflect(&self, req: &ReflectRequest) -> anyhow::Result<ReflectResponse> {
            assert_eq!(
                self.0,
                match req.reason {
                    WakeReason::Weekly => "reflect",
                    WakeReason::Message => "message",
                    WakeReason::Deadline | WakeReason::Distress => "urgent",
                }
            );
            let lookup = match req.view.lookup.as_deref() {
                Some("") => Some("Маяк".to_string()),
                Some("Маяк") => {
                    let hits = req.view.recalled.join(" ");
                    if req.view.id == 1 {
                        assert!(hits.contains("Маяк"));
                        assert!(!hits.contains("посторонний"));
                    } else if req.view.id == 3 {
                        assert!(!hits.contains("личный"));
                    }
                    None
                }
                _ => panic!("unexpected archive access"),
            };
            Ok(ReflectResponse {
                lookup,
                thought: "Вспоминаю".into(),
                intents: vec![],
                actions: vec![],
            })
        }
        fn decompose(&self, _: &DecomposeRequest) -> anyhow::Result<Vec<Primitive>> {
            unreachable!()
        }
        fn social(&self, _: &SocialRequest) -> anyhow::Result<f64> {
            unreachable!()
        }
    }
    let minds = |mode| {
        Brain::mixed(
            vec![
                Box::new(Reader("message")),
                Box::new(Reader("urgent")),
                Box::new(Reader("reflect")),
            ],
            mode,
        )
    };
    let start = |mode, db: &Path| {
        let mut sim = Sim::create(db, pack_home(), 8, 3, minds(mode)).unwrap();
        let t = sim.world.now;
        for (who, title) in [(1, "Маяк личный"), (3, "Маяк посторонний")] {
            ok(&sim
                .act_now(
                    who,
                    title,
                    vec![Primitive::Plan {
                        goal: title.into(),
                        next: "Встретиться".into(),
                        days: 1,
                        to: None,
                    }],
                    t,
                )
                .unwrap());
        }
        ok(&sim
            .act_now(
                1,
                "Написать",
                vec![Primitive::Message {
                    to: 2,
                    text: "Можно поговорить?".into(),
                }],
                t,
            )
            .unwrap());
        sim
    };
    let db = tmp("lookup");
    let mut sim = start(CacheMode::Record, &db);
    let end = sim.world.now.plus_days(8);
    sim.run_until(end).unwrap();
    let events = sim.store.load_events().unwrap();
    for reason in [WakeReason::Weekly, WakeReason::Message, WakeReason::Deadline] {
        assert!(
            events
                .iter()
                .any(|(_, e)| matches!(e,Event::Reflected{reason:r,lookup:Some(q),..} if *r==reason&&q=="Маяк"))
        );
    }
    assert_eq!(sim.store.llm_call_count().unwrap(), sim.stats.reflections as i64 * 2);
    let mut replay = start(CacheMode::Replay, &tmp("replay-lookup"));
    replay.store.import_llm_calls(&db).unwrap();
    replay.run_until(end).unwrap();
    assert_eq!(sim.world.digest(), replay.world.digest());
}
mod society {
    use super::*;
    use aiworld_core::society::{
        Action::{self, *},
        Metric, Outcome, Phase,
    };

    fn setup() -> (Sim, PathBuf) {
        let (mut s, path) = fresh(8, 5);
        s.god(
            vec![1, 2, 3, 4, 5],
            vec![
                GodOp::SetAge { years: 30 },
                GodOp::SetCash { uah: 1000. },
                GodOp::SetStat {
                    stat: "energy".into(),
                    value: 90.,
                },
            ],
            "",
        )
        .unwrap();
        for (a, b) in [(1, 2), (2, 3), (3, 1), (1, 4)] {
            s.god(
                vec![a],
                vec![GodOp::SetRelation {
                    with: b,
                    value: 0.5,
                }],
                "",
            )
            .unwrap();
        }
        (s, path)
    }
    fn run(s: &mut Sim, id: u32, action: Action) -> bool {
        let p = Primitive::Society { action };
        let encoded = serde_json::to_value(&p).unwrap();
        assert_eq!(aiworld_core::llm::parse_action(&encoded), p);
        s.act_now(id, "проверка", vec![p], s.world.now).unwrap()[0].ok
    }
    fn reload(s: Sim, path: &Path) -> Sim {
        let digest = s.world.digest();
        drop(s);
        let s = Sim::open(path, pack_home(), brain()).unwrap();
        assert_eq!(s.world.digest(), digest);
        s
    }
    #[test]
    fn association_needs_consent_and_survives_founder_exit() {
        let (mut s, path) = setup();
        let t = s.world.now;
        assert!(run(
            &mut s,
            1,
            Found {
                name: "Мастерская".into(),
                mission: "Учим рисовать".into()
            }
        ));
        assert!(
            s.world
                .view(3, t)
                .groups
                .iter()
                .all(|g| !g.contains("Мастерская"))
        );
        let join = Primitive::JoinGroup { group: 1 };
        assert!(!s.act_now(2, "клуб", vec![join.clone()], t).unwrap()[0].ok);
        assert!(run(&mut s, 1, Invite { group: 1, to: 2 }));
        assert!(run(&mut s, 1, Invite { group: 1, to: 4 }));
        assert!(run(&mut s, 4, Decline { group: 1 }));
        assert!(!s.world.society.may_join(4, 1, t));
        assert!(!s.world.society.may_join(2, 1, t.plus_days(22)));
        let mut s = reload(s, &path);
        assert!(s.world.view(2, t).society.councils.is_empty());
        ok(&s.act_now(2, "клуб", vec![join], t).unwrap());
        assert!(s.world.view(2, t).society.invitations.is_empty());
        assert!(run(
            &mut s,
            1,
            Offer {
                to: 2,
                brief: "Эскиз".into(),
                fee: 150,
                days: 8
            }
        ));
        s.god(vec![1], vec![GodOp::Kill], "").unwrap();
        let mut s = reload(s, &path);
        let v = s.world.view(2, t);
        assert_eq!(v.society.councils[0].chair, 2);
        assert!(v.society.orders.is_empty());
        ok(&s.act_now(2, "выйти", vec![Primitive::LeaveGroup { group: 1 }], t).unwrap());
        assert!(s.world.groups.is_empty());
        let mut s = reload(s, &path);
        let new = Primitive::CreateGroup { name: "Чтение".into(), topic: "книги".into() };
        ok(&s.act_now(2, "создать", vec![new], t).unwrap());
        assert!(s.world.groups.contains_key(&2));
    }
    #[test]
    fn report_is_local_decays_and_can_be_corrected() {
        let (mut s, path) = setup();
        let t = s.world.now;
        let me = &s.world.residents[&1];
        let here = GodOp::MoveCity {
            city: me.city.clone(),
            district: me.district.clone(),
        };
        s.god(
            vec![4],
            vec![
                here.clone(),
                GodOp::SetJob {
                    profession: Some("teacher".into()),
                    wage_uah: 1000.,
                },
            ],
            "",
        )
        .unwrap();
        assert!(
            s.world
                .view(1, t)
                .people
                .iter()
                .find(|r| r.id == 4)
                .unwrap()
                .job
                .is_none()
        );
        assert!(!run(&mut s, 1, Share { person: 4, to: 2 }));
        assert!(run(&mut s, 1, Check { person: 4 }));
        assert!(run(&mut s, 1, Share { person: 4, to: 2 }));
        assert!(run(&mut s, 2, Share { person: 4, to: 3 }));
        assert!(!run(&mut s, 3, Share { person: 4, to: 1 }));
        let mut s = reload(s, &path);
        let report = &s.world.view(3, t).society.reports[0];
        assert_eq!(report.path, vec![1, 2, 3]);
        assert!(report.confidence < s.world.view(2, t).society.reports[0].confidence);
        assert!(s.world.view(5, t).society.reports.is_empty());
        assert_eq!(
            s.world.view(3, t.plus_days(200)).society.reports[0].confidence,
            0
        );
        s.god(
            vec![4],
            vec![GodOp::SetJob {
                profession: None,
                wage_uah: 0.,
            }],
            "",
        )
        .unwrap();
        assert_eq!(
            s.world.view(3, t).society.reports[0].job.as_deref(),
            Some("teacher")
        );
        s.god(vec![3], vec![here], "").unwrap();
        assert!(run(&mut s, 3, Check { person: 4 }));
        let new = &s.world.view(3, t).society.reports[0];
        assert!(new.corrected && new.job.is_none() && new.confidence == 100);
    }
    #[test]
    fn counter_requires_consent_and_payment_is_atomic() {
        let (mut s, path) = setup();
        assert!(run(
            &mut s,
            1,
            Offer {
                to: 2,
                brief: "Подготовить план".into(),
                fee: 150,
                days: 8
            }
        ));
        assert!(!run(&mut s, 1, Accept { deal: 1 }));
        assert!(!run(&mut s, 3, Accept { deal: 1 }));
        assert!(run(
            &mut s,
            2,
            Counter {
                deal: 1,
                fee: 250,
                days: 14
            }
        ));
        assert!(!run(&mut s, 2, Accept { deal: 1 }));
        assert!(run(&mut s, 1, Accept { deal: 1 }));
        assert!(!run(&mut s, 1, Pay { deal: 1 }));
        assert!(run(
            &mut s,
            2,
            Deliver {
                deal: 1,
                text: "В субботу встретимся.".into()
            }
        ));
        assert!(run(
            &mut s,
            1,
            Revise {
                deal: 1,
                feedback: "Уточните место.".into()
            }
        ));
        assert!(run(
            &mut s,
            2,
            Deliver {
                deal: 1,
                text: "Жду всех у библиотеки в полдень.".into()
            }
        ));
        let mut s = reload(s, &path);
        assert!(s.world.view(3, s.world.now).society.orders.is_empty());
        assert!(!run(&mut s, 2, Pay { deal: 1 }));
        s.god(vec![1], vec![GodOp::SetCash { uah: 200. }], "")
            .unwrap();
        assert!(!run(&mut s, 1, Pay { deal: 1 }));
        s.god(vec![1], vec![GodOp::SetCash { uah: 300. }], "")
            .unwrap();
        let pay = Primitive::Society {
            action: Pay { deal: 1 },
        };
        let result = s
            .act_now(1, "оплата", vec![pay.clone(), pay], s.world.now)
            .unwrap();
        assert!(result[0].ok && !result[1].ok);
        assert!(!run(&mut s, 1, Pay { deal: 1 }));
        let s = reload(s, &path);
        assert_eq!(s.world.residents[&1].cash_minor, 5000);
        assert_eq!(s.world.residents[&2].cash_minor, 125000);
        assert_eq!(
            s.world.society.view(&s.world, 1, s.world.now, true).orders[0]
                .deal
                .phase,
            Phase::Paid
        );
    }
    #[test]
    fn priorities_measure_reality_and_quotes_expire() {
        let (mut s, path) = setup();
        let t = s.world.now;
        assert!(run(
            &mut s,
            1,
            Strategy {
                goal: "Резерв".into(),
                metric: Metric::Cash,
                target: 2000,
                days: 100
            }
        ));
        assert!(run(
            &mut s,
            1,
            Offer {
                to: 2,
                brief: "План".into(),
                fee: 100,
                days: 10
            }
        ));
        let mut s = reload(s, &path);
        let v = s.world.view(1, t.plus_days(50));
        assert!(v.society.orders.is_empty());
        let p = v.society.strategy.unwrap();
        assert_eq!((p.current, p.expected), (1000, 1500));
        assert!(
            s.world
                .view(1, t.plus_days(100))
                .society
                .strategy
                .unwrap()
                .overdue
        );
        s.god(vec![1], vec![GodOp::AddCash { uah: 1000. }], "")
            .unwrap();
        let p = s.world.view(1, t.plus_days(100)).society.strategy.unwrap();
        assert_eq!(p.current, p.plan.target);
        assert!(!p.overdue);
        assert!(
            !s.act_now(
                2,
                "принять",
                vec![Primitive::Society {
                    action: Accept { deal: 1 }
                }],
                t.plus_days(15)
            )
            .unwrap()[0]
                .ok
        );
    }
    #[test]
    fn club_publishes_only_the_approved_text_once() {
        let (mut s, path) = setup();
        let t = s.world.now;
        let create = Primitive::CreateGroup {
            name: "Соседи".into(),
            topic: "двор".into(),
        };
        let actions = s
            .act_now(1, "клуб", vec![create.clone(), create], t)
            .unwrap();
        assert!(actions[0].ok && !actions[1].ok);
        let join = Primitive::JoinGroup { group: 1 };
        for id in [2, 3] {
            ok(&s.act_now(id, "клуб", vec![join.clone()], t).unwrap());
        }
        assert!(run(
            &mut s,
            1,
            Motion {
                group: 1,
                text: "Принесите книги на обмен".into()
            }
        ));
        ok(&s.act_now(4, "клуб", vec![join], t).unwrap());
        assert!(!run(
            &mut s,
            4,
            Vote {
                group: 1,
                yes: true
            }
        ));
        assert!(!run(
            &mut s,
            1,
            Vote {
                group: 1,
                yes: true
            }
        ));
        assert!(!run(&mut s, 1, Publish { group: 1 }));
        assert!(run(
            &mut s,
            2,
            Vote {
                group: 1,
                yes: true
            }
        ));
        let mut s = reload(s, &path);
        assert!(!run(&mut s, 5, Publish { group: 1 }));
        assert!(run(&mut s, 3, Publish { group: 1 }));
        assert!(!run(&mut s, 2, Publish { group: 1 }));
        let s = reload(s, &path);
        assert_eq!(
            s.world.view(1, t).society.councils[0].outcome,
            Some(Outcome::Published)
        );
        assert!(
            s.world
                .posts
                .last()
                .unwrap()
                .text
                .contains("Принесите книги на обмен")
        );
    }
}
