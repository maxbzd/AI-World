//! Real R6 worlds; only a finite supply quote is substituted in this unit lab.
//! The joint run replaces it with #104 and #140 at their pinned commits.
use aiworld_core::{
    checkout::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::Result;
use rusqlite::Connection;
use serde_json::json;
use std::{
    path::{Path, PathBuf},
    sync::{
        Arc, Barrier,
        atomic::{AtomicUsize, Ordering},
    },
    time::Instant,
};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(p: &Path) -> Result<Sim> {
    Sim::open_saved(p, pack(), brain())
}

struct Lab(PathBuf);
impl Lab {
    fn new() -> Result<Lab> {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let p = std::env::temp_dir().join(format!(
            "shop141-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&p)?;
        Ok(Lab(p))
    }
    fn db(&self) -> PathBuf {
        self.0.join("world.db")
    }
}
impl Drop for Lab {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

const SHOP: &str = "fiction.141";
fn actor(actor: u32) -> Access<'static> {
    Access::God {
        world_id: SHOP,
        actor,
    }
}
const LAST: i64 = 7;
const EXTRA: i64 = 8;

fn studio(seed: u64) -> Result<(Lab, Sim)> {
    let temp = Lab::new()?;
    let mut s = Sim::create_studio(&temp.db(), pack(), seed, 16, brain())?;
    s.store.meta_set("studio", "pending")?;
    let roster = (1..=16)
        .map(|id| {
            let mut f = s.studio_random_founder(id);
            if id <= 5 {
                f.city = "kyiv".into();
                f.district = if id == 2 {
                    "shevchenkivskyi"
                } else {
                    "podilskyi"
                }
                .into();
                f.age = 28 + id;
                f.cash = if id == 4 { 0. } else { 600000. };
            }
            f
        })
        .collect();
    let setup = serde_json::from_value(
        json!({"firms":[{"owner":1,"name":"Уголок","kind":"manufacturing","capital":300000},{"owner":5,"name":"Ясень","kind":"consulting","capital":50000}]}),
    )?;
    s.start_scenario(roster, &format!("{:016x}", s.world.digest()), setup)?;
    assert!(!s.world.businesses[&1].products.is_empty());
    Ok((temp, s))
}

#[derive(Clone, Copy)]
struct Supply {
    price: i64,
    first: u16,
    second: u16,
    intent: Option<i64>,
    market: bool,
}
const STOCK: Supply = Supply {
    price: 12345,
    first: 1,
    second: 3,
    intent: None,
    market: true,
};
impl Source for Supply {
    fn snapshot(
        &self,
        w: &World,
        world_id: &str,
        _: u32,
        cart: &Cart,
        t: SimTime,
    ) -> Option<Snapshot> {
        if world_id != SHOP || !self.market {
            return None;
        }
        let shop = w.businesses.get(&1)?;
        let lots = cart
            .items
            .iter()
            .map(|c| {
                let (price_minor, available) = match c.lot_id {
                    LAST => (self.price, self.first),
                    EXTRA => (600, self.second),
                    _ => return None,
                };
                Some(Lot {
                    lot_id: c.lot_id,
                    price_minor,
                    product_id: shop.products[0].id,
                    available,
                })
            })
            .collect::<Option<Vec<_>>>()?;
        let (fee, eta) = match cart.method {
            Method::Pickup => (0, 60),
            Method::LocalDelivery => (300, 120),
        };
        Some(Snapshot {
            world_id: SHOP.into(),
            revision: w.journal_revision,
            now_minute: t.0,
            seller: 1,
            owner: 1,
            service_key: "workshop".into(),
            currency: "UAH".into(),
            lots,
            method: cart.method,
            delivery_minor: fee,
            ready_minute: t.0 + eta,
            intent: self.intent.map(|id| Intent {
                submission_id: id,
                buyer: 2,
                owner: 1,
                lot_id: LAST,
                quantity: 1,
                unit_minor: 12345,
                total_minor: 12345,
            }),
        })
    }
}
fn basket() -> Cart {
    Cart {
        seller: 1,
        service_key: "workshop".into(),
        items: vec![Choice {
            lot_id: LAST,
            quantity: 1,
        }],
        method: Method::Pickup,
        submission_id: None,
    }
}
fn price(s: &Sim, buyer: u32, cart: &Cart) -> Quote {
    s.checkout_preview(actor(buyer), &STOCK, cart)
        .unwrap()
        .unwrap()
}
fn confirm(s: &Sim, buyer: u32, key: &str) -> Command {
    Command::confirm(key.into(), price(s, buyer, &basket()))
}
fn cancel(s: &Sim, buyer: u32, id: i64) -> Command {
    Command {
        actor: buyer,
        world_id: SHOP.into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        action: Action::Cancel { order_id: id },
        request_id: format!("cancel-{id}"),
    }
}
fn reject(s: &mut Sim, as_who: Access<'_>, stock: Supply, c: Command, why: Reason) -> Result<()> {
    let before = (s.world.digest(), s.world.journal_revision, s.stats.events);
    let out = s.checkout_command(as_who, &stock, c)?;
    assert_eq!(why, out.reason);
    assert!(
        !out.accepted
            && out.event_refs.is_empty()
            && out.order_id.is_none()
            && out.amount_minor == 0
            && out.total_minor.is_none()
    );
    assert_eq!(
        before,
        (s.world.digest(), s.world.journal_revision, s.stats.events)
    );
    Ok(())
}

#[test]
fn basket_prices_method_and_all_or_nothing() -> Result<()> {
    let (_db, mut s) = studio(141001)?;
    let mut b = basket();
    b.method = Method::LocalDelivery;
    b.set(EXTRA, 2).unwrap();
    b.set(LAST, 0).unwrap();
    b.set(LAST, 1).unwrap();
    let before = (s.world.digest(), s.world.journal_revision);
    let q = price(&s, 2, &b);
    assert_eq!(
        (
            q.total_minor,
            q.goods_minor,
            q.delivery_minor,
            q.ready_minute,
            q.deadline
        ),
        (13845, 13545, 300, 120, 30)
    );
    assert_eq!(q.address.district, s.world.residents[&2].district);
    assert_eq!(
        price(&s, 2, &basket()).address.district,
        s.world.businesses[&1].district
    );
    assert_eq!(before, (s.world.digest(), s.world.journal_revision));
    let cmd = Command::confirm("two".into(), q.clone());
    for (stock, why) in [
        (
            Supply {
                price: 12346,
                ..STOCK
            },
            Reason::PriceChanged,
        ),
        (Supply { first: 0, ..STOCK }, Reason::Stock),
        (Supply { second: 1, ..STOCK }, Reason::Stock),
        (
            Supply {
                market: false,
                ..STOCK
            },
            Reason::Unavailable,
        ),
    ] {
        reject(&mut s, actor(2), stock, cmd.clone(), why)?;
    }
    let mut changed = q.clone();
    changed.address.district = "not-the-address".into();
    reject(
        &mut s,
        actor(2),
        STOCK,
        Command::confirm("wrong".into(), changed),
        Reason::Changed,
    )?;
    for id in [LAST, EXTRA] {
        assert_eq!(s.world.checkout_reserved(SHOP, id, s.world.now), Some(0))
    }
    let out = s.checkout_command(actor(2), &STOCK, cmd)?;
    assert_eq!(
        (out.reason, out.total_minor, out.state),
        (Reason::Applied, Some(13845), Some(State::Reserved))
    );
    assert_eq!(s.world.checkout_reserved(SHOP, LAST, s.world.now), Some(1));
    assert_eq!(s.world.checkout_reserved(SHOP, EXTRA, s.world.now), Some(2));
    let mut b = basket();
    b.set(LAST, 0).unwrap();
    b.set(EXTRA, 1).unwrap();
    let c = Command::confirm("second".into(), price(&s, 3, &b));
    assert!(s.checkout_command(actor(3), &STOCK, c)?.accepted);
    assert_eq!(s.world.checkout_reserved(SHOP, EXTRA, s.world.now), Some(3));
    let c = cancel(&s, 2, out.order_id.unwrap());
    assert!(s.checkout_command(actor(2), &STOCK, c)?.accepted);
    assert_eq!(s.world.checkout_reserved(SHOP, EXTRA, s.world.now), Some(1));
    Ok(())
}
#[test]
fn identity_currency_stale_minute_and_invalid_input() -> Result<()> {
    let (_db, mut s) = studio(141002)?;
    let cmd = confirm(&s, 2, "q1");
    for (a, err) in [
        (Access::Observe, Reason::Unavailable),
        (Access::Off, Reason::Disabled),
        (actor(3), Reason::Unavailable),
        (
            Access::God {
                world_id: "copy",
                actor: 2,
            },
            Reason::Unavailable,
        ),
    ] {
        reject(&mut s, a, STOCK, cmd.clone(), err)?;
    }
    for (id, why) in [(1, Reason::Unavailable), (4, Reason::Funds)] {
        assert_eq!(s.checkout_preview(actor(id), &STOCK, &basket())?, Err(why));
    }
    let mut c = cmd.clone();
    c.request_id = "bad key".into();
    reject(&mut s, actor(2), STOCK, c, Reason::Invalid)?;
    let mut c = cmd.clone();
    if let Action::Reserve { quote } = &mut c.action {
        quote.currency = "XXX".into()
    }
    reject(&mut s, actor(2), STOCK, c, Reason::Changed)?;
    let mut c = cmd.clone();
    if let Action::Reserve { quote } = &mut c.action {
        quote.total_minor = i64::MAX
    }
    reject(&mut s, actor(2), STOCK, c, Reason::PriceChanged)?;
    let mut c = cmd.clone();
    if let Action::Reserve { quote } = &mut c.action {
        quote.items.push(quote.items[0].clone())
    }
    reject(&mut s, actor(2), STOCK, c, Reason::Invalid)?;
    let mut c = cmd.clone();
    if let Action::Reserve { quote } = &mut c.action {
        quote.items[0].quantity = 0;
    }
    reject(&mut s, actor(2), STOCK, c, Reason::Invalid)?;
    let mut c = cmd.clone();
    if let Action::Reserve { quote } = &mut c.action {
        quote.deadline = i64::MAX
    }
    reject(&mut s, actor(2), STOCK, c, Reason::Changed)?;
    for price in [-1, 0, i64::MAX] {
        reject(
            &mut s,
            actor(2),
            Supply { price, ..STOCK },
            cmd.clone(),
            Reason::Invalid,
        )?;
    }
    s.run_until(SimTime(1))?;
    reject(&mut s, actor(2), STOCK, cmd.clone(), Reason::Stale)?;
    let mut refreshed = cmd;
    refreshed.expected_revision = s.world.journal_revision;
    refreshed.expected_minute = s.world.now.0;
    reject(&mut s, actor(2), STOCK, refreshed, Reason::Changed)?;
    Ok(())
}
#[test]
fn replay_and_active_expiry_are_decided_by_r6_clock() -> Result<()> {
    let (tmp, mut s) = studio(141003)?;
    let command = confirm(&s, 2, "keep");
    let id = s
        .checkout_command(actor(2), &STOCK, command.clone())?
        .order_id
        .unwrap();
    s.run_until(SimTime(29))?;
    drop(s);
    let mut s = open(&tmp.db())?;
    assert_eq!(
        s.checkout_order(actor(2), id)?.unwrap().state,
        State::Reserved
    );
    assert_eq!(
        s.checkout_preview(actor(3), &STOCK, &basket())?,
        Err(Reason::Stock)
    );
    s.run_until(SimTime(30))?;
    let mut s = open(&tmp.db())?;
    assert_eq!(
        s.checkout_order(actor(2), id)?.unwrap().state,
        State::Expired
    );
    let old = s.checkout_command(actor(2), &STOCK, command)?;
    assert_eq!(
        (old.reason, old.state, old.order_id),
        (Reason::Replayed, Some(State::Expired), Some(id))
    );
    let c = cancel(&s, 2, id);
    reject(&mut s, actor(2), STOCK, c, Reason::Closed)?;
    let new = confirm(&s, 3, "keep");
    let out = s.checkout_command(actor(3), &STOCK, new)?;
    assert!(out.accepted && out.order_id != Some(id));
    assert_eq!(s.world.checkout_reserved(SHOP, LAST, s.world.now), Some(1));
    assert_eq!(open(&tmp.db())?.world.digest(), s.world.digest());
    Ok(())
}
#[test]
fn failure_before_commit_and_corrupt_replay() -> Result<()> {
    let (tmp, mut s) = studio(141001)?;
    let req = confirm(&s, 2, "fault");
    let conn = Connection::open(tmp.db())?;
    conn.execute_batch("CREATE TRIGGER stop BEFORE INSERT ON events WHEN NEW.kind='checkout' BEGIN SELECT RAISE(ABORT,'injected'); END")?;
    let before = s.world.digest();
    assert!(s.checkout_command(actor(2), &STOCK, req.clone()).is_err());
    assert_eq!(before, s.world.digest());
    assert_eq!(before, open(&tmp.db())?.world.digest());
    conn.execute_batch("DROP TRIGGER stop")?;
    let id = s.checkout_command(actor(2), &STOCK, req)?.order_id.unwrap();
    drop(s);
    let raw: String =
        conn.query_row("SELECT payload FROM events WHERE seq=?", [id], |r| r.get(0))?;
    let value: serde_json::Value = serde_json::from_str(&raw)?;
    for (key, v) in [
        ("total_minor", json!(1)),
        ("deadline", json!(999)),
        ("buyer", json!(3)),
    ] {
        let mut bad = value.clone();
        bad["record"]["command"]["action"]["quote"][key] = v;
        conn.execute(
            "UPDATE events SET payload=? WHERE seq=?",
            rusqlite::params![bad.to_string(), id],
        )?;
        assert!(open(&tmp.db()).is_err());
        assert!(Sim::open(&tmp.db(), pack(), brain()).is_err());
    }
    conn.execute(
        "UPDATE events SET payload=?,subject=2 WHERE seq=?",
        rusqlite::params![raw, id],
    )?;
    assert!(open(&tmp.db()).is_err());
    conn.execute(
        "UPDATE events SET subject=NULL,kind='god' WHERE seq=?",
        [id],
    )?;
    assert!(open(&tmp.db()).is_err());
    Ok(())
}
#[test]
fn form_binding_cannot_be_reused_or_stolen() -> Result<()> {
    let (tmp, mut s) = studio(141002)?;
    let source = Supply {
        intent: Some(10),
        ..STOCK
    };
    let mut c = basket();
    c.submission_id = Some(10);
    assert_eq!(
        s.checkout_preview(actor(3), &source, &c)?,
        Err(Reason::Unavailable)
    );
    let q = s.checkout_preview(actor(2), &source, &c)?.unwrap();
    let req = Command::confirm("intent".into(), q);
    reject(&mut s, actor(2), STOCK, req.clone(), Reason::Unavailable)?;
    let id = s
        .checkout_command(actor(2), &source, req)?
        .order_id
        .unwrap();
    assert_eq!(
        s.world.checkout_holds_form(SHOP, 10, s.world.now),
        Some(true)
    );
    let mut s = open(&tmp.db())?;
    let stop = cancel(&s, 2, id);
    assert!(s.checkout_command(actor(2), &STOCK, stop)?.accepted);
    assert_eq!(
        s.checkout_preview(actor(2), &source, &c)?,
        Err(Reason::SourceUsed)
    );
    assert_eq!(
        s.world.checkout_holds_form(SHOP, 10, s.world.now),
        Some(false)
    );
    Ok(())
}

#[test]
fn concurrent_last_unit() -> Result<()> {
    let seed = trial_seed();
    let (tmp, s) = studio(seed)?;
    let rev = s.world.journal_revision;
    drop(s);
    let barrier = Arc::new(Barrier::new(2));
    let threads = [2, 3].map(|buyer| {
        let wait = barrier.clone();
        let file = tmp.db();
        std::thread::spawn(move || {
            let mut s = open(&file).unwrap();
            let r = confirm(&s, buyer, "race");
            wait.wait();
            let out = s.checkout_command(actor(buyer), &STOCK, r).unwrap();
            (out.reason, buyer)
        })
    });
    let results = threads.map(|th| th.join().unwrap());
    assert_eq!(
        results
            .iter()
            .filter(|(r, _)| *r == Reason::Applied)
            .count(),
        1
    );
    assert_eq!(
        results.iter().filter(|(r, _)| *r == Reason::Stale).count(),
        1
    );
    let s = open(&tmp.db())?;
    assert_eq!(s.world.journal_revision, rev + 1);
    assert_eq!(s.world.checkout_reserved(SHOP, LAST, s.world.now), Some(1));
    assert_eq!(
        s.checkout_preview(actor(3), &STOCK, &basket())?,
        Err(Reason::Stock)
    );
    println!(
        "RACE {}",
        json!({"seed":seed,"orders":1,"held":1,"loser":"stale","winner":results.iter().find(|x|x.0==Reason::Applied).unwrap().1})
    );
    Ok(())
}

#[test]
fn preview_is_not_a_transaction_and_cancel_is_owner_only() -> Result<()> {
    let (tmp, mut s) = studio(141003)?;
    let rev = s.world.journal_revision;
    let c = confirm(&s, 2, "same");
    let rival = confirm(&s, 3, "other");
    assert_eq!(s.world.journal_revision, rev);
    let id = s
        .checkout_command(actor(2), &STOCK, c.clone())?
        .order_id
        .unwrap();
    reject(&mut s, actor(3), STOCK, rival, Reason::Stale)?;
    let mut s = open(&tmp.db())?;
    let mut changed = c.clone();
    let restored = s.checkout_orders(actor(2), None)?;
    assert_eq!(restored.len(), 1);
    assert_eq!(restored[0].order_id, id);
    assert_eq!(restored[0].state, State::Reserved);
    assert!(s.checkout_orders(actor(2), Some(id))?.is_empty());
    changed.expected_revision += 1;
    reject(&mut s, actor(2), STOCK, changed, Reason::Conflict)?;
    for who in [
        actor(3),
        actor(1),
        Access::Observe,
        Access::Off,
        Access::God {
            world_id: "wrong",
            actor: 2,
        },
    ] {
        assert!(s.checkout_order(who, id)?.is_none());
        assert!(s.checkout_orders(who, None)?.is_empty());
    }
    let other = cancel(&s, 3, id);
    reject(&mut s, actor(3), STOCK, other, Reason::Unavailable)?;
    s.god(
        vec![2],
        vec![GodOp::SetCash { uah: 0. }],
        "контроль: после резерва",
    )?;
    let stop = cancel(&s, 2, id);
    let off = Supply {
        market: false,
        ..STOCK
    };
    let out = s.checkout_command(actor(2), &off, stop.clone())?;
    assert_eq!(
        (out.order_id, out.state),
        (Some(id), Some(State::Cancelled))
    );
    let again = s.checkout_command(actor(2), &off, stop)?;
    assert_eq!(
        (again.reason, again.event_refs),
        (Reason::Replayed, out.event_refs)
    );
    let retry = s.checkout_command(actor(2), &off, c)?;
    assert_eq!(
        (retry.reason, retry.state, retry.order_id),
        (Reason::Replayed, Some(State::Cancelled), Some(id))
    );
    assert_eq!(s.world.checkout_reserved(SHOP, LAST, s.world.now), Some(0));
    let new = confirm(&s, 3, "next");
    assert!(s.checkout_command(actor(3), &STOCK, new)?.accepted);
    Ok(())
}

fn trial_seed() -> u64 {
    std::env::var("CART_SEED")
        .ok()
        .map(|s| s.parse().unwrap())
        .unwrap_or(141001)
}

#[test]
#[ignore = "requires six original R6 worlds from baseline.py"]
fn baseline_files_load_as_copies() -> Result<()> {
    let root = std::env::var_os("CART_LEGACY").expect("set CART_LEGACY to six baseline files");
    for seed in [141001, 141002, 141003, 141501, 141502, 141503] {
        let path = Path::new(&root).join(format!("{seed}.db"));
        let tmp = Lab::new()?;
        std::fs::copy(&path, tmp.db())?;
        let mut s = open(&tmp.db())?;
        assert_eq!((s.world.seed, s.world.now.0), (seed, 10080));
        let before = s.world.digest();
        assert!(s.checkout_order(Access::Off, 1)?.is_none());
        assert_eq!(s.world.digest(), before);
        s.run_until(SimTime(11520))?;
        assert_eq!(open(&tmp.db())?.world.digest(), s.world.digest());
        println!("LEGACY {seed}");
    }
    Ok(())
}

fn balances(s: &Sim) -> [i64; 3] {
    [
        s.world.residents[&2].cash_minor,
        s.world.residents[&3].cash_minor,
        s.world.businesses[&1].cash_minor,
    ]
}
fn state(s: &Sim) -> (i64, u64) {
    (s.world.journal_revision, s.world.digest())
}
fn max_kib() -> Option<u64> {
    std::fs::read_to_string("/proc/self/status")
        .ok()?
        .lines()
        .find(|s| s.starts_with("VmHWM:"))?
        .split_whitespace()
        .nth(1)?
        .parse()
        .ok()
}

#[test]
fn matched_worlds() -> Result<()> {
    let seed = trial_seed();
    let mut normal = None;
    let mut before = None;
    let mut repeated = None;
    for mode in ["off", "view", "reserve", "restored", "cancel"] {
        let (tmp, mut s) = studio(seed)?;
        assert_eq!(*before.get_or_insert_with(|| state(&s)), state(&s));
        let rev = s.world.journal_revision;
        let money = balances(&s);
        let mut refs = vec![];
        let mut duplicate = 0;
        let mut order = None;
        let mut elapsed = None;
        if mode != "off" {
            let c = confirm(&s, 2, "one");
            let second = confirm(&s, 3, "two");
            assert_eq!(state(&s), before.unwrap());
            if mode != "view" {
                let start = Instant::now();
                let out = s.checkout_command(actor(2), &STOCK, c.clone())?;
                elapsed = Some(start.elapsed().as_micros());
                assert_eq!(
                    (
                        out.reason,
                        out.state,
                        out.total_minor,
                        out.amount_minor,
                        out.cost_minutes
                    ),
                    (Reason::Applied, Some(State::Reserved), Some(12345), 0, 0)
                );
                refs.extend(out.event_refs);
                let id = out.order_id.unwrap();
                assert_eq!(id, rev + 1);
                order = Some(id);
                if mode != "reserve" {
                    let snap = state(&s);
                    drop(s);
                    s = open(&tmp.db())?;
                    assert_eq!(state(&s), snap);
                }
                reject(&mut s, actor(3), STOCK, second, Reason::Stale)?;
                assert_eq!(
                    s.checkout_preview(actor(3), &STOCK, &basket())?,
                    Err(Reason::Stock)
                );
                for _ in 0..10 {
                    let receipt = s.checkout_command(actor(2), &STOCK, c.clone())?;
                    assert_eq!(
                        (receipt.reason, receipt.event_refs, receipt.order_id),
                        (Reason::Replayed, vec![id], Some(id))
                    );
                    duplicate += 1;
                }
                if mode == "cancel" {
                    let stop = cancel(&s, 2, id);
                    let out = s.checkout_command(actor(2), &STOCK, stop)?;
                    assert_eq!(out.state, Some(State::Cancelled));
                    refs.extend(out.event_refs);
                    assert_eq!(price(&s, 3, &basket()).total_minor, 12345);
                }
            }
        }
        assert_eq!(money, balances(&s));
        let held = s.world.checkout_reserved(SHOP, LAST, s.world.now).unwrap();
        assert_eq!(held, u16::from(mode == "reserve" || mode == "restored"));
        let start = Instant::now();
        s.run_until(SimTime(10080))?;
        let us = start.elapsed().as_micros();
        assert_eq!(s.world.checkout_reserved(SHOP, LAST, s.world.now), Some(0));
        let check = open(&tmp.db())?;
        assert_eq!(state(&s), state(&check));
        if mode == "reserve" {
            repeated = Some(state(&s))
        }
        if mode == "restored" {
            assert_eq!(repeated, Some(state(&s)))
        }
        let conn = Connection::open(tmp.db())?;
        let sql = "SELECT t,kind,subject,payload FROM events WHERE kind!='checkout' ORDER BY seq";
        let items = conn
            .prepare(sql)?
            .query_map([], |r| {
                Ok((
                    r.get::<_, i64>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, Option<u32>>(2)?,
                    r.get::<_, String>(3)?,
                ))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        assert_eq!(normal.get_or_insert_with(|| items.clone()), &items);
        let bytes:i64=conn.query_row("SELECT COALESCE(SUM(length(CAST(payload AS BLOB))),0) FROM events WHERE kind='checkout'",[],|r|r.get(0))?;
        println!(
            "TRACE {}",
            json!({"seed":seed,"world_id":SHOP,"mode":mode,"start_seq":rev,"events":refs,
            "order_id":order,"before":1,"after":1-held,"free_day7":1,"replays":duplicate,"unchanged_minor":money,"cost_minutes":0,
            "normal_events":items.len(),"digest":format!("{:016x}",s.world.digest()),"bytes":bytes,"confirm_us":elapsed,"run7_us":us,"peak_kib":max_kib()})
        );
    }
    Ok(())
}
#[test]
fn request_identity_is_not_lost_after_corruption() -> Result<()> {
    let (db, mut s) = studio(141003)?;
    let c = confirm(&s, 2, "immutable");
    let id = s
        .checkout_command(actor(2), &STOCK, c.clone())?
        .order_id
        .unwrap();
    let conn = Connection::open(db.db())?;
    conn.execute("UPDATE events SET payload=json_set(payload,'$.record.command.request_id','different') WHERE seq=?",[id])?;
    assert!(
        open(&db.db()).is_err(),
        "structurally valid key replacement was silently accepted"
    );
    assert!(s.checkout_command(actor(2), &STOCK, c).is_err());
    Ok(())
}

#[test]
fn contamination_does_not_give_authority_in_another_world() -> Result<()> {
    let (left, mut a) = studio(141001)?;
    let (_right, mut b) = studio(141001)?;
    let request = confirm(&a, 2, "A");
    let other = Access::God {
        world_id: "otherworld",
        actor: 2,
    };
    reject(&mut b, other, STOCK, request.clone(), Reason::Unavailable)?;
    let id = a
        .checkout_command(actor(2), &STOCK, request)?
        .order_id
        .unwrap();
    assert!(b.checkout_order(other, id)?.is_none());
    assert!(a.checkout_order(other, id)?.is_none());
    assert_eq!(
        a.world.checkout_reserved("otherworld", LAST, a.world.now),
        None
    );
    a.fork(&left.0.join("duplicate.db"), None)?;
    let forked = open(&left.0.join("duplicate.db"))?;
    assert!(forked.checkout_order(other, id)?.is_none());
    assert!(forked.checkout_preview(other, &STOCK, &basket())?.is_err());
    Ok(())
}

#[test]
fn cancellation_and_clock_changes_in_another_connection_require_refresh() -> Result<()> {
    let (db, mut a) = studio(141002)?;
    let mut b = open(&db.db())?;
    let command = confirm(&a, 2, "only");
    b.run_until(SimTime(1))?;
    assert!(a.checkout_preview(actor(2), &STOCK, &basket()).is_err());
    reject(&mut a, actor(2), STOCK, command, Reason::Stale)?;
    let command = confirm(&b, 2, "only");
    let id = b
        .checkout_command(actor(2), &STOCK, command)?
        .order_id
        .unwrap();
    let mut a = open(&db.db())?;
    let stop = cancel(&a, 2, id);
    assert!(b.checkout_command(actor(2), &STOCK, stop.clone())?.accepted);
    assert!(a.checkout_order(actor(2), id).is_err());
    reject(&mut a, actor(2), STOCK, stop, Reason::Stale)?;
    Ok(())
}

/// A failure *after* appending a checkout event must also remove the event,
/// including when a previous, already persisted order is being cancelled.
#[test]
fn interruption_between_event_and_seal_rolls_back_both_transitions() -> Result<()> {
    let (db, mut s) = studio(141501)?;
    let connection = Connection::open(db.db())?;
    let mut command = confirm(&s, 2, "interrupted");
    for step in 0..2 {
        connection.execute_batch("CREATE TRIGGER stop_seal BEFORE INSERT ON meta
                WHEN NEW.key='checkout.v1.seal' BEGIN SELECT RAISE(ABORT,'interrupted after event'); END")?;
        let before = state(&s);
        assert!(
            s.checkout_command(actor(2), &STOCK, command.clone())
                .is_err()
        );
        assert_eq!(state(&s), before);
        drop(s);
        s = open(&db.db())?;
        assert_eq!(state(&s), before);
        assert_eq!(
            s.world.checkout_reserved(SHOP, LAST, s.world.now),
            Some(step)
        );
        connection.execute_batch("DROP TRIGGER stop_seal")?;
        let out = s.checkout_command(actor(2), &STOCK, command)?;
        assert_eq!(out.reason, Reason::Applied);
        assert_eq!(out.event_refs, [before.0 + 1]);
        command = cancel(&s, 2, out.order_id.unwrap());
    }
    let history = open(&db.db())?.checkout_orders(actor(2), None)?;
    assert_eq!(history.len(), 1);
    assert_eq!(history[0].state, State::Cancelled);
    Ok(())
}
