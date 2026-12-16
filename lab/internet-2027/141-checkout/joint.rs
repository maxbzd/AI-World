//! Separate build only: real #140 editions, #104 order forms and #142 refusal.
use super::*;
use aiworld_core::{forms as f, payments as p, stores as m};
fn shop(sim: &mut Sim, id: u32, target: Option<i64>, action: m::Action) -> Result<m::Outcome> {
    sim.stores_command(
        m::Access::God {
            world_id: SHOP,
            actor: id,
        },
        m::Request {
            actor: id,
            world_id: SHOP.into(),
            request_id: format!("store-{}-{}", id, sim.world.journal_revision),
            expected_revision: sim.world.journal_revision,
            expected_minute: sim.world.now.0,
            action,
            target,
        },
    )
}
fn offers(sim: &Sim) -> Result<m::Catalog> {
    sim.stores_catalog(m::Access::Observe { world_id: SHOP })
}
fn publish(s: &mut Sim, name: &str, units: u16, price_minor: i64) -> Result<i64> {
    let catalog = s.stores_catalog(m::Access::God {
        world_id: SHOP,
        actor: 1,
    })?;
    let product_id = catalog
        .products
        .iter()
        .filter(|p| p.business_id == 1)
        .find(|p| !catalog.offers.iter().any(|o| o.product_id == p.product_id))
        .expect("two tangible products in the synthetic workshop")
        .product_id;
    let edition = m::Edition {
        business_id: 1,
        product_id,
        variant: name.into(),
        units,
        price_minor,
        handmade: true,
        bid_end: Some(90),
    };
    let out = shop(s, 1, None, m::Action::Publish { edition })?;
    assert_eq!(out.reason, m::Reason::Applied);
    Ok(out.lot_id.unwrap())
}
fn form(s: &mut Sim, actor: u32, intent: f::Intent) -> Result<f::Outcome> {
    s.forms_command(
        f::Access::Session {
            world_id: SHOP,
            actor: Some(actor),
        },
        f::Command {
            actor,
            world_id: SHOP.into(),
            request_id: format!("form-{}-{}", actor, s.world.journal_revision),
            expected_revision: s.world.journal_revision,
            expected_minute: s.world.now.0,
            intent,
        },
    )
}
fn terms(unit_minor: i64) -> f::Terms {
    f::Terms {
        title: "Подставка".into(),
        unit_minor,
        service: f::Service::Order {},
        source: None,
    }
}
fn submit(s: &mut Sim) -> Result<(f::Target, i64)> {
    let out = form(
        s,
        1,
        f::Intent::Publish {
            previous: None,
            terms: terms(12345),
        },
    )?;
    let page = s
        .forms_view(
            f::Access::Session {
                world_id: SHOP,
                actor: None,
            },
            f::Filter {
                page_id: Some(out.event_refs[0] as u64),
                ..Default::default()
            },
        )?
        .pages[0]
        .page
        .target
        .clone();
    let reply = form(
        s,
        2,
        f::Intent::Submit {
            target: page.clone(),
            answer: f::Answer::Order { quantity: 1 },
            total_minor: 12345,
        },
    )?;
    assert_eq!(reply.reason, f::Reason::Applied);
    Ok((page, reply.event_refs[0]))
}
fn buy() -> m::Action {
    m::Action::Buy {
        service_key: m::Channel::Amazon,
        price_minor: 12345,
    }
}
fn cart(lot: i64) -> Cart {
    let mut c = basket();
    c.items[0].lot_id = lot;
    c
}

#[test]
fn order_to_payment_review_then_cancel() -> Result<()> {
    let seed = trial_seed();
    let (db, mut s) = studio(seed)?;
    let lot = publish(&mut s, "Малая", 1, 12345)?;
    let (target, submission_id) = submit(&mut s)?;
    let undo = f::Intent::Cancel {
        target: target.clone(),
        submission_id,
    };
    let supply = m::LocalPickup {
        binding: Some((target.clone(), lot)),
    };
    let mut c = cart(lot);
    c.submission_id = Some(submission_id);
    let before = balances(&s);
    let item_counts = |s: &Sim| {
        [
            s.world.residents[&2].items.len(),
            s.world.residents[&3].items.len(),
        ]
    };
    let initial_items = item_counts(&s);
    let q = s.checkout_preview(actor(2), &supply, &c)?.unwrap();
    let rival = s.checkout_preview(actor(3), &supply, &cart(lot))?.unwrap();
    assert_eq!(
        s.checkout_preview(actor(3), &supply, &c)?,
        Err(Reason::Unavailable)
    );
    let request = Command::confirm("from.form".into(), q);
    let out = s.checkout_command(actor(2), &supply, request.clone())?;
    let id = out.order_id.unwrap();
    assert_eq!(
        s.checkout_command(actor(3), &supply, Command::confirm("rival".into(), rival))?
            .reason,
        Reason::Stale
    );
    assert_eq!(
        s.checkout_preview(actor(3), &supply, &cart(lot))?,
        Err(Reason::Stock)
    );
    let digest = s.world.digest();
    drop(s);
    let mut s = open(&db.db())?;
    assert_eq!(s.world.digest(), digest);
    assert_eq!(
        s.checkout_command(actor(2), &supply, request)?.order_id,
        Some(id)
    );
    assert_eq!(offers(&s)?.offers[0].available, 0);
    for (who, a) in [
        (3, buy()),
        (1, m::Action::Withdraw),
        (
            3,
            m::Action::Bid {
                amount_minor: 13400,
            },
        ),
    ] {
        assert_eq!(shop(&mut s, who, Some(lot), a)?.reason, m::Reason::Reserved);
    }
    assert_eq!(form(&mut s, 2, undo.clone())?.reason, f::Reason::Busy);
    let order = s.checkout_order(actor(2), id)?.unwrap();
    assert_eq!(order.state, State::Reserved);
    let t = p::Terms {
        basis_ref: p::Basis {
            world_id: SHOP.into(),
            kind: "order".into(),
            id,
            version: 1,
        },
        payer: p::Account::Resident(order.terms.buyer),
        recipient: p::Account::Business(order.terms.seller),
        amount_minor: order.terms.total_minor,
        currency: order.terms.currency.clone(),
        service: 2,
        fee_minor: 345,
    };
    let pay = p::Command {
        world_id: SHOP.into(),
        actor: 2,
        request_id: "purchase".into(),
        terms: t.clone(),
        kind: p::Operation::Pay,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
    };
    let allow = p::Admission {
        active_world: SHOP,
        actor: 2,
        terms: &t,
        operation: p::Operation::Pay,
        allowed: order.state == State::Reserved,
        available: true,
    };
    assert!(matches!(
        s.preview_payment(&allow, &pay)?,
        p::Preview::Ready { .. }
    ));
    let stop = cancel(&s, 2, id);
    let aborted = s.checkout_command(actor(2), &supply, stop)?;
    assert_eq!(aborted.state, Some(State::Cancelled));
    assert_eq!(
        s.confirm_payment(&allow, pay.clone())?.reason,
        p::Reason::Stale
    );
    let allowed = s
        .checkout_order(actor(2), id)?
        .is_some_and(|o| o.state == State::Reserved);
    let retried = p::Command {
        expected_revision: s.world.journal_revision,
        ..pay
    };
    let denied = s.confirm_payment(&p::Admission { allowed, ..allow }, retried)?;
    assert_eq!(denied.reason, p::Reason::Denied);
    assert!(!denied.accepted && denied.event_refs.is_empty());
    assert_eq!(balances(&s), before);
    assert_eq!(offers(&s)?.offers[0].available, 1);
    assert_eq!(form(&mut s, 2, undo)?.reason, f::Reason::Applied);
    assert_eq!(
        s.checkout_preview(actor(2), &supply, &c)?,
        Err(Reason::Unavailable)
    );
    assert_eq!(item_counts(&s), initial_items);
    let direct = shop(&mut s, 3, Some(lot), buy())?;
    assert_eq!(direct.reason, m::Reason::Applied);
    let after = balances(&s);
    let final_items = item_counts(&s);
    assert_eq!(final_items, [initial_items[0], initial_items[1] + 1]);
    // Independent reconciliation from the private SQLite rows, not a second
    // invocation of the order projection or a check of aggregate cash alone.
    let raw = Connection::open(db.db())?;
    let payments: i64 = raw.query_row(
        "SELECT COUNT(*) FROM events WHERE kind='payment'",
        [],
        |r| r.get(0),
    )?;
    assert_eq!(payments, 0);
    let rows = raw
        .prepare("SELECT seq,payload FROM events WHERE kind='checkout' ORDER BY seq")?
        .query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?)))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    assert_eq!(rows.len(), 2);
    assert_eq!([rows[0].0, rows[1].0], [id, aborted.event_refs[0]]);
    let record: serde_json::Value = serde_json::from_str(&rows[0].1)?;
    let undo: serde_json::Value = serde_json::from_str(&rows[1].1)?;
    let q = &record["record"]["command"]["action"]["quote"];
    assert_eq!(q["submission_id"], submission_id);
    assert_eq!(q["buyer"], 2);
    assert_eq!(q["items"][0]["lot_id"], lot);
    let gross = q["items"]
        .as_array()
        .unwrap()
        .iter()
        .map(|i| i["quantity"].as_i64().unwrap() * i["price_minor"].as_i64().unwrap())
        .sum::<i64>();
    assert_eq!(gross, 12345);
    assert_eq!(q["total_minor"], gross);
    assert_eq!(undo["record"]["command"]["action"]["order_id"], id);
    assert_eq!(after, [before[0], before[1] - 12345, before[2] + 12345]);
    assert_eq!(offers(&s)?.offers[0].available, 0);
    assert_eq!(s.world.digest(), open(&db.db())?.world.digest());
    println!(
        "JOINT {}",
        json!({"seed":seed,"world_id":SHOP,"lot":lot,"published":target.published_seq,"submission":submission_id,
        "reserve":id,"restored":true,"direct_conflicts":3,"payment_preview":"ready","cancel":aborted.event_refs[0],"old_payment":"stale",
        "fresh_payment":"denied","payment_events":payments,"before_items":initial_items,"after_items":final_items,"separate_sale_140":direct.event_refs[0],"before":before,"after":after})
    );
    Ok(())
}

#[test]
fn wrong_mapping_new_form_price_and_two_lots() -> Result<()> {
    let (db, mut s) = studio(trial_seed())?;
    let a = publish(&mut s, "Светлая", 1, 12345)?;
    let b = publish(&mut s, "Тёмная", 3, 12345)?;
    let (page, sub) = submit(&mut s)?;
    let supply = m::LocalPickup {
        binding: Some((page.clone(), a)),
    };
    let mut linked = cart(b);
    linked.submission_id = Some(sub);
    assert_eq!(
        s.checkout_preview(actor(2), &supply, &linked)?,
        Err(Reason::Unavailable)
    );
    linked.items[0].lot_id = a;
    let old = s.checkout_preview(actor(2), &supply, &linked)?.unwrap();
    assert!(
        form(
            &mut s,
            1,
            f::Intent::Publish {
                previous: Some(page),
                terms: terms(12346)
            }
        )?
        .accepted
    );
    assert_eq!(
        s.checkout_command(actor(2), &supply, Command::confirm("old".into(), old))?
            .reason,
        Reason::Stale
    );
    assert_eq!(
        s.checkout_preview(actor(2), &supply, &linked)?,
        Err(Reason::Unavailable)
    );
    let mut both = cart(a);
    both.set(b, 2).unwrap();
    let quote = s.checkout_preview(actor(2), &supply, &both)?.unwrap();
    assert_eq!(quote.total_minor, 37035);
    assert_ne!(quote.items[0].product_id, quote.items[1].product_id);
    assert!(
        shop(
            &mut s,
            3,
            Some(b),
            m::Action::Bid {
                amount_minor: 13000
            }
        )?
        .accepted
    );
    assert_eq!(
        s.checkout_command(actor(2), &supply, Command::confirm("stale".into(), quote))?
            .reason,
        Reason::Stale
    );
    let q = s.checkout_preview(actor(2), &supply, &both)?.unwrap();
    let id = s
        .checkout_command(actor(2), &supply, Command::confirm("pair".into(), q))?
        .order_id
        .unwrap();
    assert_eq!(
        offers(&s)?
            .offers
            .iter()
            .map(|o| o.available)
            .collect::<Vec<_>>(),
        [0, 0]
    );
    assert_eq!(shop(&mut s, 3, Some(b), buy())?.reason, m::Reason::Reserved);
    s.run_until(SimTime(30))?;
    let s = open(&db.db())?;
    assert_eq!(
        s.checkout_order(actor(2), id)?.unwrap().state,
        State::Expired
    );
    assert_eq!(
        offers(&s)?
            .offers
            .iter()
            .map(|o| o.available)
            .collect::<Vec<_>>(),
        [1, 2]
    );
    Ok(())
}

#[test]
fn withdrawn_stock_cannot_follow_a_new_price() -> Result<()> {
    let (_db, mut s) = studio(trial_seed())?;
    let old = publish(&mut s, "Первый тираж", 1, 12345)?;
    let local = m::LocalPickup { binding: None };
    let mut c = cart(old);
    c.method = Method::LocalDelivery;
    assert_eq!(
        s.checkout_preview(actor(2), &local, &c)?,
        Err(Reason::Unavailable)
    );
    c.method = Method::Pickup;
    let q = s.checkout_preview(actor(2), &local, &c)?.unwrap();
    assert!(shop(&mut s, 1, Some(old), m::Action::Withdraw)?.accepted);
    let next = publish(&mut s, "Новый тираж", 1, 12346)?;
    assert!(next != old);
    assert_eq!(
        s.checkout_command(actor(2), &local, Command::confirm("original".into(), q))?
            .reason,
        Reason::Stale
    );
    assert_eq!(
        s.checkout_preview(actor(2), &local, &c)?,
        Err(Reason::Unavailable)
    );
    let mut fresh = s.checkout_preview(actor(2), &local, &cart(next))?.unwrap();
    assert_eq!(fresh.total_minor, 12346);
    fresh.items[0].price_minor = 12345;
    fresh.total_minor = 12345;
    fresh.goods_minor = 12345;
    assert_eq!(
        s.checkout_command(actor(2), &local, Command::confirm("wrong".into(), fresh))?
            .reason,
        Reason::PriceChanged
    );
    assert_eq!(offers(&s)?.offers[0].available, 1);
    Ok(())
}
