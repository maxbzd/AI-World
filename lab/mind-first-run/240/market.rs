// Included only in the disposable #145 joint test module; no second ledger.
#[test]
fn market240() -> Result<()> {
    use r::{Action as Support, Claim, Reason as SR, Reply as Answer};
    let (dir, mut s) = make(seed())?;
    let id = world145();
    let before = balances(&s);
    let access = |actor| c::Access::God {
        world_id: id,
        actor,
    };
    let product = s
        .stores_catalog(m::Access::God {
            world_id: id,
            actor: 1,
        })?
        .products
        .into_iter()
        .find(|x| x.business_id == 1)
        .unwrap();
    let lot = shop(
        &mut s,
        1,
        None,
        m::Action::Publish {
            edition: m::Edition {
                business_id: 1,
                product_id: product.product_id,
                price_minor: 12345,
                variant: "240".into(),
                units: 1,
                handmade: true,
                bid_end: None,
            },
        },
    )?
    .lot_id
    .unwrap();
    let cart = c::Cart {
        service_key: "amazon".into(),
        seller: 1,
        items: vec![c::Choice {
            lot_id: lot,
            quantity: 1,
        }],
        method: c::Method::Pickup,
        submission_id: None,
    };
    let reserve = |s: &Sim, who, key: &str| -> Result<c::Command> {
        Ok(c::Command::confirm(
            key.into(),
            s.checkout_preview(access(who), &m::Counter, &cart)?
                .unwrap(),
        ))
    };
    let mut other = open(&dir.db())?;
    let first = reserve(&s, 3, "request-for-rival")?;
    let stale = reserve(&other, 2, "stale-buyer")?;
    let held = s
        .checkout_command(access(3), &m::Counter, first.clone())?
        .order_id
        .unwrap();
    assert_eq!(
        other
            .checkout_command(access(2), &m::Counter, stale)?
            .reason,
        c::Reason::Stale
    );
    drop(other);
    assert_eq!(available(&s)?, 0);
    assert!(s.checkout_preview(access(2), &m::Counter, &cart)?.is_err());
    assert_eq!(
        s.checkout_command(access(3), &m::Counter, first)?.reason,
        c::Reason::Replayed
    );
    let cancel = c::Command {
        actor: 3,
        world_id: id.into(),
        request_id: "cancel-rival".into(),
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        action: c::Action::Cancel { order_id: held },
    };
    assert_eq!(
        s.checkout_command(access(3), &m::Counter, cancel.clone())?
            .reason,
        c::Reason::Applied
    );
    assert_eq!(
        s.checkout_command(access(3), &m::Counter, cancel)?.reason,
        c::Reason::Replayed
    );
    assert_eq!(available(&s)?, 1);
    assert_eq!(balances(&s), before);
    let reserve2 = reserve(&s, 2, "order-240")?;
    let order = s
        .checkout_command(access(2), &m::Counter, reserve2)?
        .order_id
        .unwrap();
    let quote = s.checkout_order(access(2), order)?.unwrap().terms;
    assert_eq!(
        (quote.goods_minor, quote.delivery_minor, quote.total_minor),
        (12345, 0, 12345)
    );
    let t = p::Terms {
        basis_ref: p::Basis {
            world_id: id.into(),
            kind: "order".into(),
            id: order,
            version: 1,
        },
        payer: p::Account::Resident(2),
        recipient: p::Account::Business(1),
        service: 2,
        currency: "UAH".into(),
        amount_minor: quote.total_minor,
        fee_minor: 345,
    };
    let host = |actor, op, allowed| p::Admission {
        active_world: id,
        actor,
        terms: &t,
        operation: op,
        allowed,
        available: true,
    };
    let cmd = |s: &Sim, actor, key: &str, kind| p::Command {
        actor,
        world_id: id.into(),
        request_id: key.into(),
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        kind,
        terms: t.clone(),
    };
    let purchase = cmd(&s, 2, "payment-240", p::Operation::Pay);
    let pay_host = host(2, p::Operation::Pay, true);
    assert_eq!(
        s.confirm_payment(&host(2, p::Operation::Pay, false), purchase.clone())?
            .reason,
        p::Reason::Denied
    );
    let mut wrong = purchase.clone();
    wrong.terms.fee_minor = 346;
    assert_eq!(
        s.confirm_payment(&pay_host, wrong)?.reason,
        p::Reason::Denied
    );
    let rev = s.world.journal_revision;
    // Force the seal write to fail AFTER appending the payment but BEFORE commit.
    let cx = Connection::open(dir.db())?;
    cx.execute_batch("CREATE TRIGGER stop240 BEFORE INSERT ON meta WHEN NEW.key='payments.v1.seal' BEGIN SELECT RAISE(ABORT,'synthetic-stop240'); END;")?;
    let err = s
        .confirm_payment(&pay_host, purchase.clone())
        .unwrap_err()
        .to_string();
    assert!(err.contains("synthetic-stop240"), "{err}");
    cx.execute_batch("DROP TRIGGER stop240;")?;
    drop(s);
    s = open(&dir.db())?;
    assert_eq!(
        (balances(&s), s.world.journal_revision, available(&s)?),
        (before, rev, 0)
    );
    assert_eq!(
        s.checkout_order(access(2), order)?.unwrap().state,
        c::State::Reserved
    );
    let tx = s
        .confirm_payment(&pay_host, purchase.clone())?
        .transaction_id
        .unwrap();
    drop(s);
    s = open(&dir.db())?;
    assert_eq!(s.confirm_payment(&pay_host, purchase)?.event_refs, vec![tx]);
    let paid = balances(&s);
    assert_eq!(
        paid,
        [before[0] - 12345, before[1] + 12000, before[2] + 345]
    );
    let refund = p::Operation::Refund {
        transaction_id: tx,
        total_minor: 12345,
    };
    assert!(!pay(&mut s, &t, refund)?.accepted);
    run(&mut s, 2, order, Action::Pack)?;
    run(&mut s, 2, order, Action::Cancel)?;
    issue(&mut s, order, 2, Support::File(Claim::Missing), SR::Applied)?;
    issue(
        &mut s,
        order,
        1,
        Support::Answer(Answer::AcknowledgeCancellation),
        SR::Applied,
    )?;
    let refundcmd = cmd(&s, 1, "refund-240", refund);
    let rf = s
        .confirm_payment(&host(1, refund, true), refundcmd.clone())?
        .event_refs[0];
    drop(s);
    s = open(&dir.db())?;
    let revision = s.world.journal_revision;
    let retry = s
        .confirm_payment(&host(1, refund, true), refundcmd)?
        .event_refs[0];
    assert_eq!(rf, retry);
    assert!(!pay(&mut s, &t, refund)?.accepted);
    assert_eq!(s.world.journal_revision, revision);
    issue(&mut s, order, 5, Support::Reconcile, SR::Applied)?;
    drop(s);
    let s = open(&dir.db())?;
    assert_eq!(
        s.checkout_order(access(2), order)?.unwrap().state,
        c::State::Refunded
    );
    let after = balances(&s);
    assert_eq!(after, before);
    let reserved = s.world.checkout_reserved(id, lot, s.world.now).unwrap();
    assert_eq!(reserved, 0);
    assert_eq!(available(&s)?, 1);
    let mut stmt = cx.prepare("SELECT seq FROM events WHERE kind='payment' ORDER BY seq")?;
    let rows: Vec<i64> = stmt
        .query_map([], |r| r.get(0))?
        .collect::<rusqlite::Result<_>>()?;
    assert_eq!(rows, vec![tx, rf]);
    println!(
        "MARKET240 {}",
        json!({"seed":seed(),"lot":lot,"cancelled_unpaid":held,"order":order,"payment":tx,"refund":rf,"replayed_refund":retry,"payment_rows":rows,"before":before,"paid":paid,"after":after,"final_stock":available(&s)?,"reserved":reserved,"precommit_rollback":true,"stale_buyer_rejected":true})
    );
    Ok(())
}
