//! Real game entry point; uses the original commands and seed of №218, not a payout mock.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    studio::Founder,
};
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        static N: AtomicUsize = AtomicUsize::new(0);
        loop {
            let p = std::env::temp_dir().join(format!(
                "aw238-{}-{}",
                std::process::id(),
                N.fetch_add(1, Ordering::Relaxed)
            ));
            match std::fs::create_dir(&p) {
                Ok(()) => return Self(p),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("{e}"),
            }
        }
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn prepared(db: &Path) -> Sim {
    let mut s = Sim::create_studio(db, pack(), 21821, 4, brain()).unwrap();
    s.store.meta_set("studio", "pending").unwrap();
    let mut founders = Vec::new();
    for id in 1..=4 {
        let mut p = Founder::from_resident(&s.world.residents[&id], s.world.now);
        p.name = format!("Ledger {id}");
        p.real = false;
        p.age = 35;
        p.cash = 90000.;
        p.city = "kyiv".into();
        p.district = s.studio_districts()[&p.city][0].clone();
        p.profession = Some("engineer".into());
        p.occupation = None;
        p.wage = 42000.;
        founders.push(p);
    }
    s.start_cast(founders, &format!("{:016x}", s.world.digest()))
        .unwrap();
    let commands: Vec<Value> =
        serde_json::from_str(include_str!("../../lab/mind-first-run/243/fixtures/commands.json")).unwrap();
    for c in &commands[..8] {
        let op: Primitive = serde_json::from_value(c["op"].clone()).unwrap();
        s.act_now(
            c["who"].as_u64().unwrap() as u32,
            "scripted bench218",
            vec![op],
            s.world.now,
        )
        .unwrap();
    }
    assert_eq!(s.world.businesses[&1].cash_minor, 2_224_690);
    s
}
fn wallets(s: &Sim) -> [i64; 2] {
    [
        s.world.residents[&1].cash_minor,
        s.world.residents[&2].cash_minor,
    ]
}
fn diff(s: &Sim, initial: [i64; 2]) -> [i64; 2] {
    let w = wallets(s);
    [w[0] - initial[0], w[1] - initial[1]]
}
#[test]
fn firm18_sqlite() {
    let tmp = Temp::new();
    let db = tmp.0.join("synthetic.db");
    let mut s = prepared(&db);
    let prev = wallets(&s);
    for _ in 0..2 {
        s.act_now(
            1,
            "scripted bench218",
            vec![Primitive::CloseBusiness { business: 1 }],
            s.world.now,
        )
        .unwrap();
    }
    let amounts = diff(&s, prev);
    assert_eq!(
        amounts,
        [1_668_518, 556_172],
        "firm:18 payouts, actual sum {}",
        amounts.iter().sum::<i64>()
    );
    assert_eq!(s.world.businesses[&1].cash_minor, 0);
    assert!(!s.world.businesses[&1].open);
    let saved = s.store.load_events().unwrap();
    let accepted: Vec<_> = saved
        .iter()
        .filter_map(|(_, e)| {
            if let Event::ActionResolved { actions, .. } = e {
                actions.first()
            } else {
                None
            }
        })
        .filter(|a| matches!(a.primitive, Primitive::CloseBusiness { .. }) && a.ok)
        .collect();
    assert_eq!(accepted.len(), 1);
    let wire = serde_json::to_value(accepted[0]).unwrap();
    assert_eq!(wire["effects"][0][1]["settlement"], "largest_remainder_v1");
    let actual_events: Vec<_> = saved
        .iter()
        .filter_map(|(_, e)| match e {
            Event::ActionResolved { actions, .. } => actions
                .first()
                .filter(|a| matches!(a.primitive, Primitive::CloseBusiness { .. }))
                .map(|a| a.ok),
            _ => None,
        })
        .collect();
    assert_eq!(actual_events, [false, true, false]);
    assert_eq!(
        s.world.residents[&1].life.earned_business_payout,
        amounts[0]
    );
    assert_eq!(
        s.world.residents[&2].life.earned_business_payout,
        amounts[1]
    );
    drop(s);
    let reopened = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(diff(&reopened, prev), amounts);
    assert_eq!(saved, reopened.store.load_events().unwrap());
}
// Feed historical wire payloads through the real SQLite decoder without an upgrade or rewrite.
#[test]
fn unversioned_close_and_death_replay_unchanged() {
    for evt in [
        json!({"type":"effects","id":1,"cause":"legacy","effects":[[1,{"type":"close_biz","id":1}]]}),
        json!({"type":"business_closed","id":1,"reason":"legacy"}),
        json!({"type":"died","id":1,"cause":"legacy"}),
    ] {
        let tmp = Temp::new();
        let db = tmp.0.join("legacy.db");
        let s = prepared(&db);
        let prev = wallets(&s);
        let t = s.world.now;
        drop(s);
        let conn = rusqlite::Connection::open(&db).unwrap();
        let raw = evt.to_string();
        conn.execute(
            "insert into events(t,kind,payload) values(?1,?2,?3)",
            rusqlite::params![t.0, evt["type"].as_str().unwrap(), raw],
        )
        .unwrap();
        drop(conn);
        let reopened = Sim::open_saved(&db, pack(), brain()).unwrap();
        assert_eq!(diff(&reopened, prev), [1_668_518, 556_173]);
        drop(reopened);
        let c = rusqlite::Connection::open(&db).unwrap();
        let after: String = c
            .query_row(
                "select payload from events order by seq desc limit 1",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(raw, after);
    }
}
#[test]
fn dividend_pool_is_not_rounded_per_recipient() {
    use aiworld_core::{business::month, rng::Rng, time::SimTime};
    let tmp = Temp::new();
    let s = prepared(&tmp.0.join("source.db"));
    let mut alone = s.world.businesses[&1].clone();
    alone.cash_minor = 100_000_000;
    alone.stakes.clear();
    alone.founded = SimTime::from_ymd(2018, 1, 1);
    let mut split = alone.clone();
    split.stakes.insert(2, 0.25);
    let t = SimTime::from_ymd(2019, 9, 1);
    let mut paying = 0;
    for seed in 0..128 {
        let a = month(&s.pack, &s.world, &alone, t, &mut Rng::keyed(2, &[seed]));
        let b = month(&s.pack, &s.world, &split, t, &mut Rng::keyed(2, &[seed]));
        let total = |rows: &[(u32, i64)]| rows.iter().map(|r| r.1).sum::<i64>();
        assert_eq!(a.profit_minor, b.profit_minor);
        if !a.dividends.is_empty() {
            paying += 1;
        }
        assert_eq!(
            total(&a.dividends),
            total(&b.dividends),
            "seed {seed}: sole {:?} vs split {:?}",
            a.dividends,
            b.dividends
        );
    }
    assert!(paying >= 20);
}
#[test]
fn event_closures_dont_redirect_public_debt_or_double_pay() {
    for (kind, amount, owner, investor) in [
        ("business_closed", 2_224_690, 1_112_345, 556_173),
        ("died", 2_224_690, 1_112_345, 556_173),
        ("business_closed", 0, 0, 0),
        ("business_closed", -105, 0, 0),
        ("business_closed", 1, 1, 0),
    ] {
        let tmp = Temp::new();
        let db = tmp.0.join("case.db");
        let mut s = prepared(&db);
        let b = s.world.businesses.get_mut(&1).unwrap();
        b.cash_minor = amount;
        b.float_pct = 0.25;
        let prev = wallets(&s);
        let ev:Event=serde_json::from_value(json!({"type":kind,"id":1,"cause":"audit","reason":"audit","settlement":"largest_remainder_v1"})).unwrap();
        for _ in 0..2 {
            s.world.apply(s.world.now, &ev);
        }
        assert_eq!(diff(&s, prev), [owner, investor]);
        assert_eq!(s.world.businesses[&1].cash_minor, 0);
    }
}
#[test]
fn unrepresentable_and_malformed_close_refused_before_mutation() {
    for scenario in 0..4 {
        let tmp = Temp::new();
        let db = tmp.0.join("case.db");
        let mut s = prepared(&db);
        let initial = s.world.businesses[&1].cash_minor;
        match scenario {
            0 => s.world.residents.get_mut(&2).unwrap().cash_minor = i64::MAX,
            1 => {
                s.world
                    .residents
                    .get_mut(&2)
                    .unwrap()
                    .life
                    .earned_business_payout = i64::MAX
            }
            2 => {
                s.world
                    .businesses
                    .get_mut(&1)
                    .unwrap()
                    .stakes
                    .insert(3, 0.9);
            }
            _ => {
                s.world
                    .businesses
                    .get_mut(&1)
                    .unwrap()
                    .stakes
                    .insert(999, 0.1);
            }
        }
        let prev = wallets(&s);
        let actions = s
            .act_now(
                1,
                "audit",
                vec![Primitive::CloseBusiness { business: 1 }],
                s.world.now,
            )
            .unwrap();
        assert!(!actions[0].ok);
        assert!(actions[0].effects.is_empty());
        assert_eq!(wallets(&s), prev);
        assert!(s.world.businesses[&1].open);
        assert_eq!(s.world.businesses[&1].cash_minor, initial);
    }
}
#[test]
fn monthly_log_replays_concrete_historical_amounts() {
    let tmp = Temp::new();
    let db = tmp.0.join("case.db");
    let s = prepared(&db);
    let prev = wallets(&s);
    let t = s.world.now;
    let before = s.world.businesses[&1].cash_minor;
    let sales = s.world.businesses[&1].sales_month;
    drop(s);
    let raw =
        json!({"type":"business_monthly","id":1,"revenue_minor":0,"costs_minor":0,"profit_minor":0,
        "wages":[],"dividends":[[1,3],[2,1]],"reputation_d":0.0})
        .to_string();
    let c = rusqlite::Connection::open(&db).unwrap();
    c.execute(
        "insert into events(t,kind,payload) values(?1,'business_monthly',?2)",
        rusqlite::params![t.0, raw],
    )
    .unwrap();
    drop(c);
    let s = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(diff(&s, prev), [3, 1]);
    assert_eq!(s.world.businesses[&1].cash_minor, before - 4 - sales);
    assert_eq!(s.world.residents[&2].life.earned_dividends, 1);
}
#[test]
fn simulated_month_emits_versioned_auto_close_and_reopens() {
    let tmp = Temp::new();
    let db = tmp.0.join("auto.db");
    let mut s = prepared(&db);
    s.pack
        .archetypes
        .iter_mut()
        .for_each(|a| a.monthly_failure_hazard = 1.0);
    s.run_until(s.world.now.plus_days(32)).unwrap();
    let rows = s.store.load_events().unwrap();
    let log = rows
        .iter()
        .find(|(_, e)| matches!(e, Event::BusinessClosed { id: 1, .. }))
        .expect("automatic close");
    assert_eq!(
        serde_json::to_value(&log.1).unwrap()["settlement"],
        "largest_remainder_v1"
    );
    let state = (
        wallets(&s),
        s.world.businesses[&1].cash_minor,
        s.world.businesses[&1].closed,
    );
    assert!(state.2.is_some());
    drop(s);
    let s = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(
        (
            wallets(&s),
            s.world.businesses[&1].cash_minor,
            s.world.businesses[&1].closed
        ),
        state
    );
}
#[test]
fn death_with_a_living_heir_transfers_ownership_not_cash() {
    let tmp = Temp::new();
    let mut s = prepared(&tmp.0.join("heir.db"));
    let prev = wallets(&s);
    s.world.residents.get_mut(&1).unwrap().partner = Some(3);
    let e: Event = serde_json::from_value(
        json!({"type":"died","id":1,"cause":"audit","settlement":"largest_remainder_v1"}),
    )
    .unwrap();
    s.world.apply(s.world.now, &e);
    assert_eq!(wallets(&s), prev);
    assert_eq!(s.world.businesses[&1].owner, 3);
    assert!(s.world.businesses[&1].open);
    assert_eq!(s.world.businesses[&1].cash_minor, 2_224_690);
}

#[path = "support/joint243.rs"]
mod joint243;
