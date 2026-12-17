// Real R6 scenario. Only setup uses a prescribed cast and a seeded restaurant.
use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Tier},
    pack::Pack,
    sim::Sim,
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
    time::Instant,
};

const HOST: &str = "food-159";
const LUNCH: i64 = 720;
struct CopyDir(PathBuf);
impl Drop for CopyDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
impl CopyDir {
    fn db(&self) -> PathBuf {
        self.0.join("world.sqlite")
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(file: &Path) -> Result<Sim> {
    Sim::open_saved(file, pack(), brain())
}
fn god(actor: u32) -> Access<'static> {
    Access::God {
        world_id: HOST,
        actor,
    }
}
fn menu(s: &Sim, id: u32) -> Value {
    s.food_menu(god(id)).unwrap()
}
fn cmd(s: &Sim, id: u32, action: Action) -> Request {
    let rev = s.world.food.revision;
    Request {
        actor: id,
        world_id: HOST.into(),
        expected_revision: rev,
        expected_seed: s.world.seed,
        expected_minute: s.world.now.0,
        request_id: format!("r{id}.{rev}"),
        action,
    }
}
fn submit(s: &mut Sim, id: u32, action: Action) -> Result<Outcome> {
    s.food_command(god(id), cmd(s, id, action))
}
fn apply(s: &mut Sim, id: u32, action: Action) -> Result<Receipt> {
    let res = submit(s, id, action)?;
    ensure!(
        res.accepted && res.reason == "applied",
        "{id} {action:?}: {res:?}"
    );
    Ok(res.receipt.unwrap())
}
fn deny(s: &mut Sim, id: u32, action: Action) -> Result<String> {
    let before = (s.world.digest(), s.world.food.revision, s.world.food.seal);
    let r = submit(s, id, action)?;
    ensure!(
        !r.accepted
            && r.event_refs.is_empty()
            && r.receipt.is_none()
            && (r.amount_minor, r.cost_minutes) == (0, 0),
        "unexpected acceptance {action:?}"
    );
    assert_eq!(
        before,
        (s.world.digest(), s.world.food.revision, s.world.food.seal)
    );
    Ok(r.reason)
}
fn advance(s: &mut Sim, dt: i64) -> Result<()> {
    s.run_until(s.world.now.plus_minutes(dt))?;
    Ok(())
}

fn sample(seed: u64) -> Result<(CopyDir, Sim)> {
    static N: AtomicUsize = AtomicUsize::new(0);
    let dir = CopyDir(std::env::temp_dir().join(format!(
        "food159-{}-{}",
        std::process::id(),
        N.fetch_add(1, Ordering::Relaxed)
    )));
    std::fs::create_dir(&dir.0)?;
    let mut s = Sim::create_studio(&dir.db(), pack(), seed, 16, brain())?;
    s.store.meta_set("studio", "pending")?;
    assert!(s.food_menu(god(1)).is_err());
    let cast = (1..=16)
        .map(|id| {
            let mut f = s.studio_random_founder(id);
            if [1, 3, 4, 6, 8, 10].contains(&id) {
                f.age = 25 + id;
                f.real = false;
                f.profession = None;
                f.occupation = None;
                f.wage = 0.;
                f.cash = 550000.;
                f.city = "kyiv".into();
                f.district = if id == 10 {
                    "shevchenkivskyi"
                } else {
                    "podilskyi"
                }
                .into();
                f.body.mood = 50.;
                f.body.energy = 50.;
            }
            f
        })
        .collect();
    let scenario = serde_json::from_value(json!({"firms":[
        {"owner":1,"name":"Вымышленная столовая","kind":"food_venue","capital":300000}
    ]}))?;
    s.start_scenario(cast, &format!("{:016x}", s.world.digest()), scenario)?;
    let a = s.act_now(
        1,
        "Открыть меню",
        vec![Primitive::AddProduct {
            business: 1,
            name: "Обеденная тарелка".into(),
            category: "fast_food_combo".into(),
            price_uah: 123.44,
            quality: 0.5,
        }],
        s.world.now,
    )?;
    ensure!(a[0].ok, "{:?}", a[0]);
    assert_eq!(s.world.businesses[&1].products[5].price_minor, 12344);
    s.run_until(SimTime(LUNCH))?;
    assert!(menu(&s, 3)["menu"].as_array().unwrap().is_empty());
    Ok((dir, s))
}
fn stock(s: &mut Sim, n: u8) -> Result<i64> {
    Ok(apply(
        s,
        1,
        Action::Stock {
            business: 1,
            product: 6,
            price_minor: 12345,
            portions: n,
        },
    )?
    .lot)
}
fn reserve(s: &mut Sim, buyer: u32, lot: i64, platform: Platform, method: Method) -> Result<i64> {
    let total_minor = if method == Method::Pickup {
        12345
    } else if buyer == 10 {
        17345
    } else {
        13845
    };
    Ok(apply(
        s,
        buyer,
        Action::Order {
            lot,
            platform,
            method,
            total_minor,
        },
    )?
    .order_id
    .unwrap())
}
fn pay(s: &Sim, order: i64) -> Action {
    let o = &s.world.food.orders[&order];
    let l = &s.world.food.lots[&o.lot];
    Action::Pay {
        order,
        total_minor: l.price_minor + o.fee(l),
        ready_minute: s.world.food.ready(l, s.world.now),
    }
}
fn cash(s: &Sim, id: u32) -> i64 {
    s.world.residents[&id].cash_minor
}
fn sale(s: &Sim) -> [i64; 2] {
    let b = &s.world.businesses[&1];
    [b.cash_minor, b.sales_month]
}
fn normal(s: &mut Sim, id: u32) -> Result<i64> {
    let before = cash(s, id);
    let a = s.act_now(
        id,
        "Один обед",
        vec![Primitive::Buy {
            category: "fast_food_meal".into(),
            tier: Tier::Standard,
            seller: Some(1),
        }],
        s.world.now,
    )?;
    ensure!(a[0].ok, "{}", a[0].note);
    Ok(before - cash(s, id))
}

#[test]
fn payment_retry_after_reopen_and_courier_cost() -> Result<()> {
    let (dir, mut s) = sample(159001)?;
    let lot = stock(&mut s, 1)?;
    let order = reserve(&mut s, 3, lot, Platform::Wolt, Method::Delivery)?;
    let denied = deny(&mut s, 4, Action::Volunteer { order })?;
    assert_eq!(
        denied,
        deny(&mut s, 4, Action::Volunteer { order: 99_999 })?
    );
    advance(&mut s, 2)?;
    apply(&mut s, 3, Action::Invite { order, courier: 4 })?;
    assert_eq!(menu(&s, 4)["invitations"][0]["order_id"], order);
    assert_eq!(menu(&s, 6)["invitations"], json!([]));
    apply(&mut s, 4, Action::Volunteer { order })?;
    advance(&mut s, 1)?;
    let before = cash(&s, 3);
    let driver = cash(&s, 4);
    let sales = sale(&s);
    let q = cmd(&s, 3, pay(&s, order));
    let p = s.food_command(god(3), q.clone())?;
    assert_eq!(p.amount_minor, 13845);
    assert_eq!(p.cost_minutes, 35);
    assert_eq!(p.receipt.as_ref().unwrap().courier_minutes, 55);
    assert_eq!((before - cash(&s, 3), cash(&s, 4) - driver), (13845, 1500));
    assert_eq!(sale(&s), [sales[0] + 12345, sales[1] + 12345]);
    assert!(
        s.act_now(4, "Не должен занять рейс", vec![], s.world.now)
            .is_err()
    );
    deny(&mut s, 3, Action::Eat { order })?;
    drop(s);
    let mut s = open(&dir.db())?;
    for _ in 0..20 {
        let retry = s.food_command(god(3), q.clone())?;
        assert_eq!(retry.reason, "replayed");
        assert_eq!(retry.event_refs, p.event_refs);
        assert_eq!((retry.cost_minutes, retry.amount_minor), (0, 0));
    }
    let mut wrong = q.clone();
    wrong.action = Action::Cancel { order };
    assert!(!s.food_command(god(3), wrong)?.accepted);
    deny(&mut s, 3, q.action)?;
    deny(&mut s, 3, Action::Cancel { order })?;
    advance(&mut s, 35)?;
    assert_eq!(menu(&s, 3)["hunger"], 100);
    let eat = cmd(&s, 3, Action::Eat { order });
    let done = s.food_command(god(3), eat.clone())?;
    assert_eq!(done.receipt.unwrap().cold, Some(false));
    assert_eq!(done.amount_minor, 0);
    assert_eq!(menu(&s, 3)["hunger"], 0);
    assert_eq!(menu(&s, 3)["energy"], 55.);
    assert_eq!(menu(&s, 3)["mood"], 54.);
    assert_eq!(s.world.residents[&3].items.len(), 0);
    drop(s);
    let mut s = open(&dir.db())?;
    assert_eq!(s.food_command(god(3), eat)?.reason, "replayed");
    deny(&mut s, 3, Action::Eat { order })?;
    assert_eq!((before - cash(&s, 3), cash(&s, 4) - driver), (13845, 1500));
    assert_eq!(sale(&s), [sales[0] + 12345, sales[1] + 12345]);
    Ok(())
}

#[test]
fn lunch_peak_shared_kitchen_stock_wait_and_cold() -> Result<()> {
    let (_d, mut s) = sample(159002)?;
    let l = stock(&mut s, 3)?;
    let a = reserve(&mut s, 3, l, Platform::Glovo, Method::Pickup)?;
    let b = reserve(&mut s, 6, l, Platform::Glovo, Method::Pickup)?;
    let c = reserve(&mut s, 8, l, Platform::Wolt, Method::Pickup)?;
    let r = deny(
        &mut s,
        10,
        Action::Order {
            lot: l,
            platform: Platform::Glovo,
            method: Method::Pickup,
            total_minor: 12345,
        },
    )?;
    assert!(r.contains("закончились"));
    advance(&mut s, 2)?;
    let first = pay(&s, a);
    let stale = pay(&s, b);
    let hot = apply(&mut s, 3, first)?;
    deny(&mut s, 6, stale)?;
    let second = pay(&s, b);
    let late = apply(&mut s, 6, second)?;
    assert_eq!(menu(&s, 3)["orders"][0]["state"], "kitchen");
    assert_eq!(menu(&s, 6)["orders"][0]["state"], "queued");
    assert_eq!(late.kitchen_start_minute, hot.ready_minute);
    assert_eq!(
        (hot.ready_minute, late.ready_minute),
        (Some(742), Some(762))
    );
    let third = pay(&s, c);
    assert!(deny(&mut s, 8, third)?.contains("Очередь"));
    apply(&mut s, 8, Action::Cancel { order: c })?;
    assert_eq!(menu(&s, 8)["menu"][0]["stock"], 1);
    advance(&mut s, 75)?;
    assert_eq!(apply(&mut s, 3, Action::Eat { order: a })?.cold, Some(true));
    assert_eq!(
        apply(&mut s, 6, Action::Eat { order: b })?.cold,
        Some(false)
    );
    assert_eq!(menu(&s, 3)["mood"], 48.);
    assert_eq!(menu(&s, 3)["energy"], 53.);
    assert_eq!(sale(&s)[1], 24690);
    Ok(())
}

#[test]
fn timeout_cancellation_no_courier_and_self_pickup() -> Result<()> {
    let (_d, mut s) = sample(159002)?;
    let l = stock(&mut s, 1)?;
    let o = reserve(&mut s, 3, l, Platform::Glovo, Method::Delivery)?;
    advance(&mut s, 2)?;
    let missing = pay(&s, o);
    assert!(deny(&mut s, 3, missing)?.contains("Нет курьера"));
    assert_eq!(sale(&s)[1], 0);
    deny(&mut s, 3, Action::Volunteer { order: o })?;
    deny(&mut s, 1, Action::Volunteer { order: o })?;
    deny(&mut s, 10, Action::Volunteer { order: o })?;
    apply(&mut s, 3, Action::Pickup { order: o })?;
    advance(&mut s, 1)?;
    deny(&mut s, 3, missing)?;
    let pickup = pay(&s, o);
    let p = apply(&mut s, 3, pickup)?;
    assert_eq!(
        (p.cost_minutes, p.charged_minor, p.courier_minor),
        (55, 12345, 0)
    );
    advance(&mut s, 55)?;
    apply(&mut s, 3, Action::Eat { order: o })?;
    assert_eq!(sale(&s)[1], 12345);
    Ok(())
}

#[test]
fn stock_expiry_closing_spoilage_and_change_of_address() -> Result<()> {
    let (_d, mut s) = sample(159001)?;
    let l = stock(&mut s, 1)?;
    let o = reserve(&mut s, 3, l, Platform::Wolt, Method::Pickup)?;
    advance(&mut s, 15)?;
    deny(&mut s, 3, Action::Cancel { order: o })?;
    let old = pay(&s, o);
    deny(&mut s, 3, old)?;
    let o = reserve(&mut s, 6, l, Platform::Glovo, Method::Pickup)?;
    advance(&mut s, 2)?;
    let p = pay(&s, o);
    apply(&mut s, 6, p)?;
    advance(&mut s, 55)?;
    s.god(
        vec![6],
        vec![GodOp::MoveCity {
            city: "kyiv".into(),
            district: "shevchenkivskyi".into(),
        }],
        "Смена адреса",
    )?;
    assert!(deny(&mut s, 6, Action::Eat { order: o })?.contains("Адрес"));
    s.god(
        vec![6],
        vec![GodOp::MoveCity {
            city: "kyiv".into(),
            district: "podilskyi".into(),
        }],
        "Возврат",
    )?;
    advance(&mut s, 151)?;
    deny(&mut s, 6, Action::Eat { order: o })?;
    assert_eq!(menu(&s, 6)["orders"][0]["state"], "spoiled");
    s.run_until(SimTime(1260))?;
    assert_eq!(menu(&s, 6)["menu"], json!([]));
    deny(
        &mut s,
        1,
        Action::Stock {
            business: 1,
            product: 6,
            price_minor: 12345,
            portions: 2,
        },
    )?;
    deny(
        &mut s,
        8,
        Action::Order {
            lot: l,
            platform: Platform::Wolt,
            method: Method::Pickup,
            total_minor: 12345,
        },
    )?;
    Ok(())
}

#[test]
fn no_leak_no_wrong_world_no_stale_payment() -> Result<()> {
    let (_d, mut s) = sample(159001)?;
    let l = stock(&mut s, 1)?;
    let o = reserve(&mut s, 3, l, Platform::Wolt, Method::Pickup)?;
    let before = cmd(&s, 3, pay(&s, o));
    assert!(s.food_menu(Access::Off).is_err() && s.food_menu(Access::Observe).is_err());
    let foreign = Access::God {
        world_id: "other",
        actor: 3,
    };
    assert!(s.food_menu(foreign).is_err());
    for access in [Access::Off, Access::Observe, god(6), foreign] {
        assert!(!s.food_command(access, before.clone())?.accepted);
    }
    assert_eq!(menu(&s, 6)["orders"], json!([]));
    assert_eq!(menu(&s, 6)["stockable"], json!([]));
    deny(&mut s, 6, Action::Cancel { order: o })?;
    advance(&mut s, 2)?;
    assert!(!s.food_command(god(3), before)?.accepted);
    s.god(vec![3], vec![GodOp::SetCash { uah: 1. }], "Нет денег")?;
    let poor = pay(&s, o);
    assert!(deny(&mut s, 3, poor)?.contains("Недостаточно"));
    assert_eq!(sale(&s)[1], 0);
    Ok(())
}

#[test]
fn stale_session_and_atomic_failure_on_seal() -> Result<()> {
    let (d, mut s) = sample(159002)?;
    let l = stock(&mut s, 1)?;
    let mut other = open(&d.db())?;
    let a = reserve(&mut s, 3, l, Platform::Glovo, Method::Pickup)?;
    let q = cmd(
        &other,
        6,
        Action::Order {
            lot: l,
            platform: Platform::Wolt,
            method: Method::Pickup,
            total_minor: 12345,
        },
    );
    assert!(!other.food_command(god(6), q)?.accepted);
    assert!(other.food_menu(god(6)).is_err());
    drop(other);
    advance(&mut s, 2)?;
    let q = cmd(&s, 3, pay(&s, a));
    let sql = Connection::open(d.db())?;
    sql.execute_batch(
        "CREATE TRIGGER trip BEFORE UPDATE ON meta WHEN NEW.key='food.v1.seal'
        BEGIN SELECT RAISE(ABORT,'test disk failure'); END;",
    )?;
    assert!(s.food_command(god(3), q.clone()).is_err());
    assert_eq!(sale(&s)[1], 0);
    let mut reopened = open(&d.db())?;
    assert_eq!(s.world.food.revision, reopened.world.food.revision);
    assert_eq!(sale(&reopened)[1], 0);
    sql.execute_batch("DROP TRIGGER trip")?;
    // Simulate an adapter dropping either half without surfacing a write error.
    for trigger in [
        "CREATE TRIGGER lost AFTER INSERT ON events WHEN NEW.kind='food_v1'
         BEGIN DELETE FROM events WHERE seq=NEW.seq; END",
        "CREATE TRIGGER lost BEFORE UPDATE ON meta WHEN NEW.key='food.v1.seal'
         BEGIN SELECT RAISE(IGNORE); END",
    ] {
        sql.execute_batch(trigger)?;
        assert!(reopened.food_command(god(3), q.clone()).is_err());
        let restored = open(&d.db())?;
        assert_eq!(reopened.world.digest(), restored.world.digest());
        assert_eq!(sale(&restored)[1], 0);
        sql.execute_batch("DROP TRIGGER lost")?;
    }
    assert!(reopened.food_command(god(3), q)?.accepted);
    assert_eq!(sale(&reopened)[1], 12345);
    Ok(())
}

#[test]
fn reject_tampered_price_actor_time_and_seal() -> Result<()> {
    let (d, mut s) = sample(159001)?;
    let l = stock(&mut s, 1)?;
    let o = reserve(&mut s, 3, l, Platform::Wolt, Method::Pickup)?;
    advance(&mut s, 2)?;
    let a = pay(&s, o);
    apply(&mut s, 3, a)?;
    let seq = s.world.food.revision;
    drop(s);
    let db = Connection::open(d.db())?;
    let raw: String = db.query_row("select payload from events where seq=?1", [seq], |r| {
        r.get(0)
    })?;
    for (field, value) in [
        ("receipt.charged_minor", 0),
        ("request.actor", 4),
        ("request.expected_minute", 0),
        ("receipt.ready_minute", 720),
        ("payload_version", 0),
    ] {
        let changed = db.execute(
            "update events set payload=json_set(?1,?2,?3) where seq=?4",
            (&raw, format!("$.record.{field}"), value, seq),
        )?;
        assert_eq!(changed, 1);
        assert!(open(&d.db()).is_err(), "{field}");
        assert!(Sim::open(&d.db(), pack(), brain()).is_err());
    }
    db.execute("update events set payload=?1 where seq=?2", (&raw, seq))?;
    assert!(open(&d.db()).is_ok());
    db.execute("delete from meta where key='food.v1.seal'", [])?;
    assert!(open(&d.db()).is_err());
    Ok(())
}

fn meetings(s: &Sim) -> Result<usize> {
    Ok(s.store
        .load_events()?
        .iter()
        .map(|(_, e)| match e {
            Event::ActionResolved { actions, .. } => actions
                .iter()
                .filter(|a| a.ok && matches!(a.primitive, Primitive::Meet { .. }))
                .count(),
            _ => 0,
        })
        .sum())
}
fn end_week(s: &mut Sim) -> Result<(usize, usize, u128)> {
    let timer = Instant::now();
    s.run_until(SimTime(7 * 1440))?;
    let elapsed = timer.elapsed().as_micros();
    Ok((s.store.load_events()?.len(), meetings(s)?, elapsed))
}

fn route(path: &Path, split: bool) -> Result<(Sim, Value)> {
    let mut s = open(path)?;
    let start = menu(&s, 3);
    let balances = (cash(&s, 3), cash(&s, 6), sale(&s));
    let l = stock(&mut s, 2)?;
    let a = reserve(&mut s, 3, l, Platform::Glovo, Method::Pickup)?;
    let b = reserve(&mut s, 6, l, Platform::Glovo, Method::Pickup)?;
    assert_eq!(menu(&s, 3)["menu"][0]["stock"], 0);
    advance(&mut s, 2)?;
    let cmd_a = cmd(&s, 3, pay(&s, a));
    let paid = s.food_command(god(3), cmd_a.clone())?;
    ensure!(paid.accepted, "{:?}", paid);
    if split {
        drop(s);
        s = open(path)?;
    }
    let replay = s.food_command(god(3), cmd_a)?;
    assert_eq!(replay.reason, "replayed");
    let next = pay(&s, b);
    let second = apply(&mut s, 6, next)?;
    if split {
        drop(s);
        s = open(path)?;
    }
    advance(&mut s, 75)?;
    let before = menu(&s, 3);
    let eat = apply(&mut s, 3, Action::Eat { order: a })?;
    let other = apply(&mut s, 6, Action::Eat { order: b })?;
    let end = menu(&s, 3);
    let deltas = [
        balances.0 - cash(&s, 3),
        balances.1 - cash(&s, 6),
        sale(&s)[0] - balances.2[0],
        sale(&s)[1] - balances.2[1],
    ];
    assert_eq!(deltas, [12345, 12345, 24690, 24690]);
    assert_eq!((eat.cold, other.cold), (Some(true), Some(false)));
    assert_eq!(
        (before["hunger"].as_i64(), end["hunger"].as_i64()),
        (Some(100), Some(0))
    );
    let event_refs = s
        .world
        .food
        .receipts
        .values()
        .map(|r| r.request.expected_revision + 1)
        .collect::<std::collections::BTreeSet<_>>();
    assert_eq!(event_refs.len(), 7);
    let minutes: i64 = s
        .world
        .food
        .receipts
        .values()
        .map(|r| r.receipt.cost_minutes)
        .sum();
    assert_eq!(minutes, 169);
    let summary = json!({"seq":event_refs,"lot":l,"orders":[a,b],"payments":[paid.event_refs[0],second.payment_ref.unwrap()],
        "ready":[paid.receipt.as_ref().unwrap().ready_minute,second.ready_minute],
        "arrival":[paid.receipt.as_ref().unwrap().arrival_minute,second.arrival_minute],
        "nominal_person_minutes":minutes,"paid_and_sales":deltas,
        "hunger":[start["hunger"],before["hunger"],end["hunger"]],
        "energy":[before["energy"],end["energy"]],"mood":[before["mood"],end["mood"]],
        "replay_extra":replay.amount_minor,"cold":[eat.cold,other.cold]});
    Ok((s, summary))
}

#[test]
fn registered_controls_and_replayed_lunch() -> Result<()> {
    let range = std::env::var("FOOD159_SEEDS").unwrap_or_else(|_| "159001,159002".into());
    for token in range.split(',') {
        let seed = token.parse::<u64>()?;
        let (d, mut control) = sample(seed)?;
        let paths = ["a", "b", "order", "restart"].map(|n| d.0.join(n));
        for p in &paths {
            control.fork(p, None)?;
        }
        // A: stock Buy has no receipt key. A lost answer is two intentions.
        let mut a = open(&paths[0])?;
        let duplicate = [normal(&mut a, 3)?, normal(&mut a, 3)?];
        assert_eq!(duplicate[0], duplicate[1]);
        assert_eq!(sale(&a)[1], duplicate.iter().sum::<i64>());
        // B: even without a retry, two customers get both effects immediately.
        let mut b = open(&paths[1])?;
        let simultaneous = [normal(&mut b, 3)?, normal(&mut b, 6)?];
        assert_eq!(b.world.now, SimTime(LUNCH));
        assert_eq!(sale(&b)[1], simultaneous.iter().sum::<i64>());
        assert_eq!(sale(&control)[1], 0);
        let (mut on, trace) = route(&paths[2], false)?;
        let (mut recovered, rtrace) = route(&paths[3], true)?;
        assert_eq!(trace, rtrace);
        let base = end_week(&mut control)?;
        let change = end_week(&mut on)?;
        let again = end_week(&mut recovered)?;
        assert_eq!((change.0, change.1), (again.0, again.1));
        assert_eq!(on.store.load_events()?, recovered.store.load_events()?);
        assert_eq!(on.world.digest(), open(&paths[2])?.world.digest());
        println!(
            "FOOD159 {}",
            json!({"seed":seed,"host":HOST,"normal_retry":duplicate,
            "normal_simultaneous":simultaneous,"trace":trace,"control":base,"order":change,
            "restored":again,"digest":format!("{:016x}",on.world.digest())})
        );
    }
    Ok(())
}

#[test]
fn export_fictional_cli_example() -> Result<()> {
    let (_d, s) = sample(159001)?;
    if let Some(path) = std::env::var_os("FOOD159_EXAMPLE") {
        let path = Path::new(&path);
        ensure!(!path.exists(), "Укажите новый файл");
        s.fork(path, None)?;
        assert_eq!(menu(&s, 1), menu(&open(path)?, 1));
    }
    Ok(())
}

#[test]
fn copied_headers_reseed_and_wrong_menu_price() -> Result<()> {
    let (d, mut original) = sample(159001)?;
    let (_d2, mut other) = sample(159002)?;
    let offer = Action::Stock {
        business: 1,
        product: 6,
        portions: 1,
        price_minor: 12345,
    };
    let q = cmd(&original, 1, offer);
    assert!(!other.food_command(god(1), q)?.accepted);
    deny(
        &mut original,
        1,
        Action::Stock {
            business: 1,
            product: 6,
            portions: 1,
            price_minor: 12344,
        },
    )?;
    assert_eq!(menu(&original, 3)["menu"], json!([]));
    apply(&mut original, 1, offer)?;
    let path = d.0.join("other-seed");
    original.fork(&path, Some(159099))?;
    let fork = open(&path)?;
    assert!(fork.food_menu(god(3)).is_err());
    assert!(original.food_menu(god(3)).is_ok());
    Ok(())
}

#[test]
fn trying_to_meet_diner_during_trip_does_not_use_the_same_time() -> Result<()> {
    let (_d, mut s) = sample(159001)?;
    let l = stock(&mut s, 1)?;
    let o = reserve(&mut s, 3, l, Platform::Glovo, Method::Pickup)?;
    advance(&mut s, 2)?;
    let p = pay(&s, o);
    apply(&mut s, 3, p)?;
    let a = s.act_now(
        8,
        "Встреча",
        vec![Primitive::Meet {
            who: 3,
            place: "парк".into(),
        }],
        s.world.now,
    )?;
    ensure!(
        !a[0].ok && a[0].effects.is_empty(),
        "Нельзя одновременно поехать за обедом и встретиться"
    );
    Ok(())
}

#[test]
fn month_end_named_sales_are_not_credited_twice() -> Result<()> {
    let (d, mut s) = sample(159001)?;
    let l = stock(&mut s, 1)?;
    let o = reserve(&mut s, 3, l, Platform::Glovo, Method::Pickup)?;
    advance(&mut s, 2)?;
    let p = pay(&s, o);
    apply(&mut s, 3, p)?;
    advance(&mut s, 55)?;
    apply(&mut s, 3, Action::Eat { order: o })?;
    s.run_until(SimTime::from_ymd(2019, 2, 1))?;
    let mut w = World::default();
    let mut matched = 0;
    for (t, ev) in s.store.load_events()? {
        if let Event::BusinessMonthly {
            id: 1,
            profit_minor,
            dividends,
            ..
        } = &ev
        {
            let before = &w.businesses[&1];
            assert!(before.sales_month >= 12345);
            let expected = before.cash_minor + profit_minor
                - dividends.iter().map(|(_, x)| *x).sum::<i64>()
                - before.sales_month;
            w.apply(t, &ev);
            assert_eq!(w.businesses[&1].cash_minor, expected);
            assert_eq!(w.businesses[&1].sales_month, 0);
            matched += 1;
        } else {
            w.apply(t, &ev);
        }
    }
    assert_eq!(matched, 1);
    assert_eq!(s.world.digest(), open(&d.db())?.world.digest());
    Ok(())
}

// Competing readers load the same SQLite snapshot, then start commands
// together. Only a committed guard under the write lock may decide the winner.
fn race(path: &Path, requests: [Request; 2]) -> Result<Vec<Outcome>> {
    let ready = std::sync::Barrier::new(2);
    std::thread::scope(|scope| {
        let jobs = requests.map(|request| {
            let barrier = &ready;
            scope.spawn(move || {
                let mut instance = open(path);
                barrier.wait();
                instance
                    .as_mut()
                    .map_err(|e| anyhow::anyhow!("{e}"))?
                    .food_command(god(request.actor), request)
            })
        });
        jobs.into_iter().map(|job| job.join().unwrap()).collect()
    })
}

#[test]
fn last_plate_and_duplicate_payment_from_two_sqlite_sessions() -> Result<()> {
    let (d, mut s) = sample(159002)?;
    let lot = stock(&mut s, 1)?;
    let action = Action::Order {
        lot,
        platform: Platform::Glovo,
        method: Method::Pickup,
        total_minor: 12345,
    };
    let orders = race(&d.db(), [cmd(&s, 3, action), cmd(&s, 6, action)])?;
    assert_eq!(orders.iter().filter(|r| r.accepted).count(), 1);
    let order = orders.iter().find(|r| r.accepted).unwrap().event_refs[0];
    assert_eq!(order, lot + 1);
    drop(s);
    let mut s = open(&d.db())?;
    let buyer = s.world.food.orders[&order].buyer;
    assert_eq!(menu(&s, buyer)["menu"][0]["stock"], 0);
    advance(&mut s, 2)?;
    let before = cash(&s, buyer);
    let q = cmd(&s, buyer, pay(&s, order));
    let payments = race(&d.db(), [q.clone(), q.clone()])?;
    assert_eq!(payments.iter().map(|r| r.amount_minor).sum::<i64>(), 12345);
    assert_eq!(payments.iter().filter(|r| r.accepted).count(), 1);
    drop(s);
    let mut s = open(&d.db())?;
    assert_eq!(s.food_command(god(buyer), q)?.reason, "replayed");
    assert_eq!(before - cash(&s, buyer), 12345);
    assert_eq!(sale(&s)[1], 12345);
    Ok(())
}
