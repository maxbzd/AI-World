// Real, pinned #140/#141/#142 modules in one temporary R6 build.
use super::*;
use aiworld_core::{checkout as c, payments as p, stores as m};

fn shop(s: &mut Sim, actor: u32, target: Option<i64>, action: m::Action) -> Result<m::Outcome> {
    s.stores_command(
        m::Access::God {
            actor,
            world_id: ID,
        },
        m::Request {
            actor,
            target,
            action,
            world_id: ID.into(),
            request_id: format!("lot-{}", s.world.journal_revision),
            expected_minute: s.world.now.0,
            expected_revision: s.world.journal_revision,
        },
    )
}
fn available(s: &Sim) -> Result<u16> {
    let c = s.stores_catalog(m::Access::Observe { world_id: ID })?;
    assert_eq!(c.offers.len(), 1);
    Ok(c.offers[0].available)
}

fn pay(s: &mut Sim, t: &p::Terms, op: p::Operation) -> Result<p::Reply> {
    let actor = if op == p::Operation::Pay { 2 } else { 1 };
    let host = p::Admission {
        active_world: ID,
        actor,
        terms: t,
        operation: op,
        allowed: true,
        available: true,
    };
    let cmd = p::Command {
        actor,
        world_id: ID.into(),
        request_id: format!("pay-{}", s.world.journal_revision),
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        kind: op,
        terms: t.clone(),
    };
    s.confirm_payment(&host, cmd)
}
fn run(s: &mut Sim, actor: u32, order: i64, action: Action) -> Result<Outcome> {
    let out = send(s, &c::DeliveryHost(4), cmd(s, actor, order, action))?;
    assert_eq!(out.reason, Reason::Applied, "{action:?} {}", s.world.now);
    assert_eq!(out.amount_minor, 0);
    Ok(out)
}

fn path(mode: &str) -> Result<()> {
    let (dir, mut s) = make(seed())?;
    let before = balances(&s);
    let n = s.world.residents[&2].items.len();
    let catalog = s.stores_catalog(m::Access::God {
        actor: 1,
        world_id: ID,
    })?;
    let item = catalog
        .products
        .iter()
        .find(|p| p.business_id == 1)
        .expect("R6 physical product");
    let category = s.world.businesses[&1]
        .products
        .iter()
        .find(|i| i.id == item.product_id)
        .unwrap()
        .category
        .clone();
    let lot = shop(
        &mut s,
        1,
        None,
        m::Action::Publish {
            edition: m::Edition {
                business_id: 1,
                product_id: item.product_id,
                price_minor: 12345,
                variant: "Синяя".into(),
                units: 1,
                handmade: true,
                bid_end: None,
            },
        },
    )?
    .lot_id
    .expect("edition");
    assert_eq!(available(&s)?, 1);
    let pickup = mode == "pickup";
    let method = if pickup {
        c::Method::Pickup
    } else {
        c::Method::LocalDelivery
    };
    let cart = c::Cart {
        service_key: "amazon".into(),
        seller: 1,
        items: vec![c::Choice {
            lot_id: lot,
            quantity: 1,
        }],
        method,
        submission_id: None,
    };
    let user = c::Access::God {
        actor: 2,
        world_id: ID,
    };
    let q = s.checkout_preview(user, &m::Counter, &cart)?.unwrap();
    let gross = if pickup { 12345 } else { 17345 };
    assert_eq!((q.goods_minor, q.total_minor), (12345, gross));
    let out = s.checkout_command(user, &m::Counter, c::Command::confirm("reserve".into(), q))?;
    let order = out.order_id.unwrap();
    assert_eq!(available(&s)?, 0);
    assert_eq!(
        shop(
            &mut s,
            3,
            Some(lot),
            m::Action::Buy {
                service_key: m::Channel::Amazon,
                price_minor: 12345
            }
        )?
        .reason,
        m::Reason::Reserved
    );
    let unpaid = cmd(&s, 2, order, Action::Pack);
    assert_eq!(
        send(&mut s, &c::DeliveryHost(4), unpaid)?.reason,
        Reason::Unavailable
    );
    let terms = p::Terms {
        basis_ref: p::Basis {
            world_id: ID.into(),
            kind: "order".into(),
            id: order,
            version: 1,
        },
        payer: p::Account::Resident(2),
        recipient: p::Account::Business(1),
        currency: "UAH".into(),
        service: 2,
        amount_minor: gross,
        fee_minor: 345,
    };
    let bad = p::Terms {
        amount_minor: gross - 1,
        ..terms.clone()
    };
    assert!(!pay(&mut s, &bad, p::Operation::Pay)?.accepted);
    let payment = pay(&mut s, &terms, p::Operation::Pay)?;
    assert!(payment.accepted);
    let tx = payment.transaction_id.unwrap();
    let paid = [before[0] - gross, before[1] + gross - 345, before[2] + 345];
    assert_eq!(balances(&s), paid);
    assert_eq!(s.world.residents[&2].items.len(), n);
    assert_eq!(available(&s)?, 0);
    assert!(!pay(&mut s, &terms, p::Operation::Pay)?.accepted);
    let refund = p::Operation::Refund {
        transaction_id: tx,
        total_minor: gross,
    };
    assert!(!pay(&mut s, &terms, refund)?.accepted);
    let mut s = open(&dir.db())?;
    let paid_order = s.checkout_order(user, order)?.unwrap();
    assert_eq!(paid_order.state, c::State::Paid);
    assert_eq!(paid_order.payment_ref, Some(tx));
    let packaging = run(&mut s, 2, order, Action::Pack)?;
    let mut minutes = 0;
    let mut handed = None;
    if mode == "cancel" {
        run(&mut s, 2, order, Action::Cancel)?;
        assert_eq!(available(&s)?, 0);
        let out = pay(&mut s, &terms, refund)?;
        assert_eq!(out.status, Some(p::Status::Refunded));
        assert!(!pay(&mut s, &terms, refund)?.accepted);
        assert_eq!(available(&s)?, 1);
        assert_eq!(balances(&s), before);
    } else {
        let actor = if pickup { 2 } else { 4 };
        advance(&mut s, FIRST + 7)?;
        minutes += run(&mut s, actor, order, Action::Depart)?.cost_minutes;
        let trip = s.delivery_trip(as_actor(actor))?.unwrap();
        if mode == "address" {
            s.god(
                vec![2],
                vec![GodOp::MoveCity {
                    city: "kyiv".into(),
                    district: "podilskyi".into(),
                }],
                "Новый район",
            )?;
        }
        advance(&mut s, trip.eta)?;
        let retry = matches!(mode, "refuse" | "address");
        if retry {
            if mode == "address" {
                let cmd = cmd(&s, 2, order, Action::Receive);
                assert_eq!(
                    send(&mut s, &c::DeliveryHost(4), cmd)?.reason,
                    Reason::Address
                );
                run(&mut s, 4, order, Action::NoAccess)?;
                s.god(
                    vec![2],
                    vec![GodOp::MoveCity {
                        city: "kyiv".into(),
                        district: "shevchenkivskyi".into(),
                    }],
                    "Обратно",
                )?;
            } else {
                run(&mut s, 2, order, Action::Refuse)?;
            }
            assert_eq!(s.world.residents[&2].items.len(), n);
            assert_eq!(balances(&s), paid);
            s = open(&dir.db())?;
            advance(&mut s, trip.end)?;
            run(&mut s, 2, order, Action::Retry)?;
            minutes += run(&mut s, 4, order, Action::Depart)?.cost_minutes;
            advance(&mut s, trip.end + 50)?;
        }
        let receipt = cmd(&s, 2, order, Action::Receive);
        let out = send(&mut s, &c::DeliveryHost(4), receipt.clone())?;
        assert_eq!(out.reason, Reason::Applied);
        handed = Some(out.event_refs[0]);
        s = open(&dir.db())?;
        assert_eq!(
            send(&mut s, &c::DeliveryHost(4), receipt)?.reason,
            Reason::Replayed
        );
        assert_eq!(s.world.residents[&2].items.len(), n + 1);
        assert_eq!(
            s.world.residents[&2].items.last().unwrap().category,
            category
        );
        assert!(!pay(&mut s, &terms, refund)?.accepted);
        let back = s.delivery_trip(as_actor(actor))?.unwrap().end;
        advance(&mut s, back)?;
        assert!(s.delivery_trip(as_actor(actor))?.is_none());
        assert_eq!(balances(&s), paid);
        assert_eq!(available(&s)?, 0);
    }
    let again = open(&dir.db())?;
    assert_eq!(s.world.digest(), again.world.digest());
    assert_eq!(balances(&s), balances(&again));
    let v = again.delivery_order(as_actor(2), order)?.unwrap();
    assert_eq!(v.late, matches!(mode, "refuse" | "address"));
    assert_eq!(v.received_units, if mode == "cancel" { 0 } else { 1 });
    assert_eq!(
        s.world.residents[&2].items.len(),
        n + usize::from(v.received_units)
    );
    let db = Connection::open(dir.db())?;
    let mut stmt=db.prepare("SELECT seq,t,kind,payload FROM events WHERE kind IN ('stores','checkout','payment','delivery') ORDER BY seq")?;
    let mut rows = stmt.query([])?;
    let mut trace = vec![];
    let mut movement = [0i64; 3];
    let mut payments = 0;
    let mut gains = 0;
    while let Some(row) = rows.next()? {
        let seq: i64 = row.get(0)?;
        let t: i64 = row.get(1)?;
        let kind: String = row.get(2)?;
        let p: serde_json::Value = serde_json::from_str(&row.get::<_, String>(3)?)?;
        let r = &p["record"];
        assert_eq!(p["type"], kind);
        let action = match kind.as_str() {
            "payment" => {
                payments += 1;
                for (i, field) in ["payer", "recipient", "service"].iter().enumerate() {
                    movement[i] += r["movement"][field].as_i64().unwrap();
                }
                r["status"].as_str().unwrap()
            }
            "delivery" => {
                assert_eq!(r["source_refs"][0], order);
                assert_eq!(r["source_refs"][1], tx);
                let a = r["command"]["action"].as_str().unwrap();
                if a == "receive" {
                    gains += 1
                }
                a
            }
            _ => &kind,
        };
        trace.push(json!([seq, t, action]));
    }
    assert_eq!(payments, 1 + i32::from(mode == "cancel"));
    assert_eq!(gains, v.received_units);
    let after = balances(&s);
    for i in 0..3 {
        assert_eq!(movement[i], after[i] - before[i]);
    }
    assert_eq!(movement.iter().sum::<i64>(), 0);
    println!(
        "JOINT {}",
        json!({"seed":seed(),"mode":mode,"world_id":ID,"lot":lot,"order":order,
        "payment":tx,"packing":packaging.event_refs[0],"category":category,"handover":handed,
        "before":before,"after":after,"available":available(&s)?,"received":gains,
        "trip_minutes":minutes,"late":v.late,"trace":trace})
    );
    Ok(())
}

#[test]
fn five_paths() -> Result<()> {
    for mode in ["pickup", "door", "cancel", "refuse", "address"] {
        path(mode)?
    }
    Ok(())
}
