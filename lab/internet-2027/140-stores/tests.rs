use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
    stores::*,
    time::SimTime,
};
use anyhow::Result;
use rusqlite::Connection;
use serde_json::json;
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};

const KEY: &str = "test.140";
const PRICE: i64 = 12345;
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        // Parent was privately and exclusively created by this test.
        let _ = std::fs::remove_dir_all(self.0.parent().unwrap());
    }
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(db: &Temp) -> Result<Sim> {
    Sim::open_saved(&db.0, pack()?, brain())
}
fn as_actor(actor: u32) -> Access<'static> {
    Access::God {
        world_id: KEY,
        actor,
    }
}
fn start() -> Result<(Temp, Sim, Edition)> {
    seeded(140001)
}
fn seeded(seed: u64) -> Result<(Temp, Sim, Edition)> {
    static N: AtomicUsize = AtomicUsize::new(0);
    let path = std::env::temp_dir().join(format!(
        "aiw-stores-{}-{}",
        std::process::id(),
        N.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir(&path)?;
    let db = Temp(path.join("world.db"));
    let mut s = Sim::create_studio(&db.0, pack()?, seed, 16, brain())?;
    s.store.meta_set("studio", "pending")?;
    assert!(s.stores_catalog(as_actor(1)).is_err());
    let people = (1..=16)
        .map(|id| {
            let mut p = s.studio_random_founder(id);
            if id <= 4 {
                p.city = "kyiv".into();
                p.district = "podilskyi".into();
                p.age = 34;
                p.cash = if id == 4 { 0. } else { 600000. };
            }
            p
        })
        .collect();
    let scenario = serde_json::from_value(
        json!({"firms":[{"owner":1,"name":"Мастерская","kind":"manufacturing","capital":300000}]}),
    )?;
    s.start_scenario(people, &format!("{:016x}", s.world.digest()), scenario)?;
    let product = s.stores_catalog(as_actor(1))?.products[0].product_id;
    let item = Edition {
        business_id: 1,
        product_id: product,
        variant: "Орех".into(),
        units: 1,
        price_minor: PRICE,
        handmade: true,
        bid_end: Some(60),
    };
    Ok((db, s, item))
}
fn req(s: &Sim, actor: u32, target: Option<i64>, action: Action) -> Request {
    Request {
        actor,
        target,
        action,
        request_id: format!("cmd-{}-{}", actor, s.world.journal_revision),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        world_id: KEY.into(),
    }
}
fn publish(s: &mut Sim, e: Edition) -> Result<i64> {
    let request = req(s, 1, None, Action::Publish { edition: e });
    let out = s.stores_command(as_actor(1), request)?;
    assert_eq!(out.reason, Reason::Applied);
    Ok(out.lot_id.unwrap())
}
fn buy(service_key: Channel) -> Action {
    Action::Buy {
        service_key,
        price_minor: PRICE,
    }
}
fn go(s: &mut Sim, actor: u32, lot: i64, action: Action, reason: Reason) -> Result<()> {
    let r = req(s, actor, Some(lot), action);
    let before = (s.world.digest(), s.world.journal_revision);
    let out = s.stores_command(as_actor(actor), r)?;
    assert_eq!(out.reason, reason);
    if reason != Reason::Applied {
        assert!(!out.accepted && out.event_refs.is_empty() && out.amount_minor == 0);
        assert_eq!(before, (s.world.digest(), s.world.journal_revision));
    } else {
        assert!(out.accepted);
        assert_eq!(out.event_refs, [before.1 + 1])
    }
    Ok(())
}

#[test]
fn exact_minute_with_restart_cancel_rebid_and_claim() -> Result<()> {
    let (db, mut s, e) = start()?;
    let id = publish(&mut s, e)?;
    go(
        &mut s,
        2,
        id,
        Action::Bid {
            amount_minor: PRICE,
        },
        Reason::Applied,
    )?;
    go(
        &mut s,
        3,
        id,
        Action::Bid {
            amount_minor: PRICE,
        },
        Reason::BidTooLow,
    )?;
    go(&mut s, 3, id, Action::CancelBid, Reason::NoAward)?;
    go(&mut s, 2, id, Action::CancelBid, Reason::Applied)?;
    assert_eq!(s.stores_catalog(as_actor(2))?.offers[0].available, 1);
    s.run_until(SimTime(59))?;
    go(
        &mut s,
        2,
        id,
        Action::Bid {
            amount_minor: PRICE,
        },
        Reason::Applied,
    )?;
    go(
        &mut s,
        3,
        id,
        Action::Bid {
            amount_minor: PRICE + 1,
        },
        Reason::Applied,
    )?;
    go(&mut s, 1, id, Action::Withdraw, Reason::Reserved)?;
    go(&mut s, 3, id, buy(Channel::Ebay), Reason::NoAward)?;
    s.run_until(SimTime(60))?;
    drop(s);
    let mut s = open(&db)?;
    go(&mut s, 3, id, Action::CancelBid, Reason::AuctionClosed)?;
    go(
        &mut s,
        2,
        id,
        Action::Bid {
            amount_minor: PRICE + 2,
        },
        Reason::AuctionClosed,
    )?;
    go(&mut s, 2, id, buy(Channel::Ebay), Reason::NoAward)?;
    go(&mut s, 3, id, buy(Channel::Ebay), Reason::PriceChanged)?;
    go(&mut s, 2, id, buy(Channel::Workshop), Reason::Reserved)?;
    let before = s.world.residents[&3].cash_minor;
    go(
        &mut s,
        3,
        id,
        Action::Buy {
            service_key: Channel::Ebay,
            price_minor: PRICE + 1,
        },
        Reason::Applied,
    )?;
    assert_eq!(s.world.residents[&3].cash_minor, before - PRICE - 1);
    assert_eq!(s.world.businesses[&1].sales_month, PRICE + 1);
    assert_eq!(s.world.digest(), open(&db)?.world.digest());
    Ok(())
}

#[test]
fn unclaimed_unit_released_at_deadline_not_at_last_minute() -> Result<()> {
    let (db, mut s, e) = start()?;
    let id = publish(&mut s, e)?;
    go(
        &mut s,
        2,
        id,
        Action::Bid {
            amount_minor: PRICE,
        },
        Reason::Applied,
    )?;
    s.run_until(SimTime(1499))?;
    go(&mut s, 3, id, buy(Channel::Amazon), Reason::Reserved)?;
    s.run_until(SimTime(1500))?;
    let mut fresh = open(&db)?;
    go(&mut fresh, 2, id, buy(Channel::Ebay), Reason::NoAward)?;
    go(&mut fresh, 3, id, buy(Channel::Etsy), Reason::Applied)?;
    Ok(())
}
#[test]
fn insufficient_on_claim_does_not_pay_or_lose_stock() -> Result<()> {
    let (_db, mut s, e) = start()?;
    let id = publish(&mut s, e)?;
    go(
        &mut s,
        2,
        id,
        Action::Bid {
            amount_minor: PRICE,
        },
        Reason::Applied,
    )?;
    s.run_until(SimTime(60))?;
    s.god(vec![2], vec![GodOp::SetCash { uah: 0. }], "")?;
    go(&mut s, 2, id, buy(Channel::Ebay), Reason::Insufficient)?;
    assert_eq!(s.stores_catalog(as_actor(1))?.offers[0].remaining, 1);
    Ok(())
}

#[test]
fn cross_handle_conflict_retry_on_restart_and_forced_sqlite_failure() -> Result<()> {
    let (db, mut s, mut e) = start()?;
    e.units = 2;
    let id = publish(&mut s, e)?;
    let mut stale = open(&db)?;
    let request = req(&s, 2, Some(id), buy(Channel::Amazon));
    let before = s.world.digest();
    let c = Connection::open(&db.0)?;
    c.execute_batch(
        "CREATE TRIGGER deny BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT, 'full'); END",
    )?;
    assert!(s.stores_command(as_actor(2), request.clone()).is_err());
    assert_eq!(s.world.digest(), before);
    assert_eq!(open(&db)?.world.digest(), before);
    c.execute_batch("DROP TRIGGER deny")?;
    let first = s.stores_command(as_actor(2), request.clone())?;
    assert_eq!(first.reason, Reason::Applied);
    go(&mut stale, 3, id, buy(Channel::Etsy), Reason::Stale)?;
    assert!(stale.stores_catalog(as_actor(3)).is_err());
    let after = s.world.digest();
    drop(s);
    let mut fresh = open(&db)?;
    for _ in 0..10 {
        let again = fresh.stores_command(as_actor(2), request.clone())?;
        assert_eq!(again.event_refs, first.event_refs);
        assert_eq!(again.reason, Reason::Replayed);
    }
    let mut changed = request;
    changed.action = buy(Channel::Etsy);
    assert_eq!(
        fresh.stores_command(as_actor(2), changed)?.reason,
        Reason::Conflict
    );
    assert_eq!(after, fresh.world.digest());
    assert_eq!(fresh.stores_catalog(as_actor(2))?.offers[0].available, 1);
    go(&mut fresh, 3, id, buy(Channel::Etsy), Reason::Applied)?;
    go(&mut fresh, 2, id, buy(Channel::Workshop), Reason::SoldOut)?;
    Ok(())
}
#[test]
fn wrong_identity_disabled_bad_variant_and_impossible_terms() -> Result<()> {
    let (_db, mut s, e) = start()?;
    let request = req(&s, 1, None, Action::Publish { edition: e.clone() });
    for a in [
        Access::Disabled,
        Access::Observe { world_id: KEY },
        Access::God {
            world_id: "another",
            actor: 1,
        },
        as_actor(2),
    ] {
        assert!(!s.stores_command(a, request.clone())?.accepted);
    }
    let before = s.world.digest();
    for patch in [
        json!({"units":0}),
        json!({"price_minor":0}),
        json!({"price_minor":i64::MAX}),
        json!({"variant":"<script>"}),
        json!({"bid_end":-1}),
        json!({"bid_end":i64::MAX}),
        json!({"product_id":9999}),
    ] {
        let mut body = serde_json::to_value(&e)?;
        body.as_object_mut()
            .unwrap()
            .extend(patch.as_object().unwrap().clone());
        let r = req(
            &s,
            1,
            None,
            Action::Publish {
                edition: serde_json::from_value(body)?,
            },
        );
        assert!(!s.stores_command(as_actor(1), r)?.accepted);
    }
    assert_eq!(before, s.world.digest());
    let lot = publish(&mut s, e.clone())?;
    let mut lower = e;
    lower.variant = "орех".into();
    let duplicate = req(&s, 1, None, Action::Publish { edition: lower });
    assert_eq!(
        s.stores_command(as_actor(1), duplicate)?.reason,
        Reason::Duplicate
    );
    go(&mut s, 4, lot, buy(Channel::Workshop), Reason::Insufficient)?;
    go(&mut s, 1, lot, buy(Channel::Workshop), Reason::OwnShop)?;
    go(&mut s, 3, lot, Action::Withdraw, Reason::NotOwner)?;
    go(&mut s, 1, lot, Action::Withdraw, Reason::Applied)?;
    go(&mut s, 2, lot, buy(Channel::Workshop), Reason::Unavailable)?;
    Ok(())
}
#[test]
fn rozetka_uses_actual_city_and_etsy_requires_handmade() -> Result<()> {
    let (db, mut s, mut e) = start()?;
    e.handmade = false;
    let lot = publish(&mut s, e)?;
    s.god(
        vec![2],
        vec![GodOp::MoveCity {
            city: "warsaw".into(),
            district: "centrum".into(),
        }],
        "",
    )?;
    go(&mut s, 2, lot, buy(Channel::Rozetka), Reason::NotLocal)?;
    go(&mut s, 2, lot, buy(Channel::Etsy), Reason::Unavailable)?;
    go(&mut s, 3, lot, buy(Channel::Rozetka), Reason::Applied)?;
    let fresh = open(&db)?;
    assert_eq!(fresh.world.residents[&3].items.len(), 1);
    assert_eq!(fresh.world.digest(), s.world.digest());
    Ok(())
}
#[test]
fn damaged_price_is_not_replayed_even_by_comparison() -> Result<()> {
    let (db, mut s, e) = start()?;
    let lot = publish(&mut s, e)?;
    go(&mut s, 2, lot, buy(Channel::Amazon), Reason::Applied)?;
    let before = s.world.digest();
    let events = s.store.load_events()?;
    let (at, ev) = events.last().unwrap();
    assert!(matches!(ev, Event::Stores { .. }));
    s.world.apply(*at, ev);
    assert_eq!(s.world.digest(), before);
    drop(s);
    let c = Connection::open(&db.0)?;
    assert_eq!(c.execute("UPDATE events SET payload=json_set(payload,'$.record.request.action.price_minor',1) WHERE seq=?1",[lot+1])?,1);
    assert!(open(&db).is_err());
    assert!(Sim::open(&db.0, pack()?, brain()).is_err());
    let mut log = aiworld_core::replay::SavedReplay::read(&c)?;
    let mut w = aiworld_core::world::World::default();
    let rows = aiworld_core::store::Store::open(&db.0)?.load_events()?;
    for (i, (t, e)) in rows.iter().enumerate() {
        assert_eq!(
            log.apply(&mut w, (i + 1) as i64, *t, e).is_err(),
            i + 1 == rows.len()
        );
    }
    Ok(())
}
