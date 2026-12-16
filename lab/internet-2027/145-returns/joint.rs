// Appended inside #143's joint test module, reusing only its Studio, store,
// checkout, payment and delivery entry points. No fake receipt or inventory.
use aiworld_core::returns as r;

fn auth145(actor: u32) -> r::Access<'static> {
    r::Access::God {
        world_id: ID,
        actor,
    }
}
fn issue(s: &mut Sim, n: i64, actor: u32, action: r::Action, want: r::Reason) -> Result<()> {
    let before = (s.world.digest(), s.world.journal_revision, balances(s));
    let command = r::Command {
        actor,
        world_id: ID.into(),
        order_id: n,
        action,
        expected_revision: before.1,
        expected_minute: s.world.now.0,
        request_id: format!("r-{}", before.1),
    };
    let result = s.returns_command(auth145(actor), &SupportHost, command.clone())?;
    assert_eq!(result.reason, want, "{action:?}");
    assert_eq!(result.accepted, want == r::Reason::Applied);
    assert_eq!((result.amount_minor, result.cost_minutes), (0, 0));
    assert_eq!(before.2, balances(s));
    if result.accepted {
        assert_eq!(result.event_refs, vec![before.1 + 1]);
        let replay = s.returns_command(auth145(actor), &SupportHost, command)?;
        assert_eq!(replay.reason, r::Reason::Replayed);
        assert_eq!(replay.event_refs, result.event_refs);
        assert_eq!(s.world.journal_revision, before.1 + 1);
    } else {
        assert_eq!(
            (s.world.digest(), s.world.journal_revision),
            (before.0, before.1)
        );
    }
    Ok(())
}

#[test]
fn support145() -> Result<()> {
    use r::Action::*;
    use r::{Claim, Reason as R, Reply};
    let mode = std::env::var("CASE145")?;
    let starts = Instant::now();
    let (dir, mut s) = make(seed())?;
    let before = balances(&s);
    let n = s.world.residents[&2].items.len();
    let units = if matches!(mode.as_str(), "exchange" | "reserved") {
        2
    } else {
        1
    };
    let product = s
        .stores_catalog(m::Access::God {
            actor: 1,
            world_id: ID,
        })?
        .products
        .into_iter()
        .find(|p| p.business_id == 1)
        .expect("physical item");
    let lot = shop(
        &mut s,
        1,
        None,
        m::Action::Publish {
            edition: m::Edition {
                business_id: 1,
                product_id: product.product_id,
                price_minor: 12345,
                variant: "Синяя".into(),
                units,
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
        method: c::Method::LocalDelivery,
        submission_id: None,
    };
    let user = c::Access::God {
        actor: 2,
        world_id: ID,
    };
    let quote = s.checkout_preview(user, &m::Counter, &cart)?.unwrap();
    let gross = quote.total_minor;
    assert_eq!(gross, 17345);
    let order = s
        .checkout_command(
            user,
            &m::Counter,
            c::Command::confirm("reserve".into(), quote),
        )?
        .order_id
        .unwrap();
    let terms = p::Terms {
        basis_ref: p::Basis {
            world_id: ID.into(),
            kind: "order".into(),
            id: order,
            version: 1,
        },
        payer: p::Account::Resident(2),
        recipient: p::Account::Business(1),
        service: 2,
        currency: "UAH".into(),
        amount_minor: gross,
        fee_minor: 345,
    };
    let tx = pay(&mut s, &terms, p::Operation::Pay)?
        .transaction_id
        .unwrap();
    let refund = |n| p::Operation::Refund {
        transaction_id: tx,
        total_minor: n,
    };
    let paid = balances(&s);
    assert_eq!(
        paid,
        [before[0] - gross, before[1] + 17000, before[2] + 345]
    );
    run(&mut s, 2, order, Action::Pack)?;
    issue(&mut s, order, 2, File(Claim::Missing), R::Unavailable)?;
    let cancelled = mode == "cancel";
    if cancelled {
        run(&mut s, 2, order, Action::Cancel)?;
    } else {
        advance(&mut s, FIRST + if mode == "appeal" { 47 } else { 7 })?;
        run(&mut s, 4, order, Action::Depart)?;
        let trip = s.delivery_trip(as_actor(4))?.unwrap();
        advance(&mut s, trip.eta)?;
        run(&mut s, 2, order, Action::Receive)?;
        advance(&mut s, trip.end)?;
    }
    let facts = s.delivery_order(as_actor(2), order)?.unwrap();
    assert_eq!(facts.late, mode == "appeal");
    assert_eq!(available(&s)?, units - 1);
    assert_eq!(
        s.world.residents[&2].items.len(),
        n + usize::from(!cancelled)
    );
    assert!(!pay(&mut s, &terms, refund(gross))?.accepted);
    let mut s = open(&dir.db())?;
    let mut wait = 0;
    let claim = if matches!(mode.as_str(), "partial" | "exchange" | "reserved") {
        Claim::Defect
    } else {
        Claim::Missing
    };
    let begin = Instant::now();
    let ok = |s: &mut Sim, id, a| issue(s, order, id, a, R::Applied);
    ok(&mut s, 2, File(claim))?;
    assert!(s.returns_view(auth145(3), order)?.is_none());
    assert!(s.returns_view(r::Access::Observe, order)?.is_none());
    assert!(
        s.returns_view(
            r::Access::God {
                actor: 2,
                world_id: "copy"
            },
            order
        )?
        .is_none()
    );
    let mut target = 0;
    match mode.as_str() {
        "cancel" => {
            ok(&mut s, 1, Answer(Reply::AcknowledgeCancellation))?;
            target = gross;
        }
        "partial" => {
            target = 3457;
            ok(&mut s, 1, Answer(Reply::Partial(target)))?;
            assert!(!pay(&mut s, &terms, refund(target))?.accepted);
            ok(&mut s, 2, Accept)?;
        }
        "exchange" | "reserved" => {
            ok(&mut s, 1, Answer(Reply::Replace))?;
            let stamp = s.world.residents[&2].items[n].bought_at;
            assert_eq!(available(&s)?, 1);
            if mode == "reserved" {
                let rival = c::Access::God {
                    world_id: ID,
                    actor: 3,
                };
                let quote = s.checkout_preview(rival, &m::Counter, &cart)?.unwrap();
                let reservation = s.checkout_command(
                    rival,
                    &m::Counter,
                    c::Command::confirm("competing".into(), quote),
                )?;
                assert!(reservation.accepted);
                issue(&mut s, order, 2, Accept, R::OutOfStock)?;
                ok(&mut s, 2, Withdraw)?;
                assert_eq!(s.world.residents[&2].items[n].bought_at, stamp);
            } else {
                ok(&mut s, 2, Accept)?;
                s = open(&dir.db())?;
                assert!(s.world.residents[&2].items[n].bought_at > stamp);
                issue(&mut s, order, 2, Accept, R::WrongStage)?;
                issue(&mut s, order, 2, File(Claim::Missing), R::WrongStage)?;
            }
        }
        "withdraw" => {
            ok(&mut s, 2, Withdraw)?;
        }
        "timeout" | "denial" | "appeal" => {
            if mode == "timeout" {
                let deadline = s.world.now.0 + r::RESPONSE_MINUTES;
                advance(&mut s, deadline - 1)?;
                issue(&mut s, order, 2, Escalate, R::TooSoon)?;
                advance(&mut s, deadline)?;
                wait = r::RESPONSE_MINUTES;
                s = open(&dir.db())?;
                assert!(s.returns_view(auth145(2), order)?.unwrap().overdue);
            } else {
                ok(&mut s, 1, Answer(Reply::Decline))?;
            }
            ok(&mut s, 2, Escalate)?;
            issue(&mut s, order, 1, Decide, R::WrongStage)?;
            ok(&mut s, 5, Decide)?;
            assert_eq!(
                s.returns_view(auth145(2), order)?
                    .unwrap()
                    .history
                    .last()
                    .unwrap()
                    .stage,
                r::Stage::Denied
            );
            ok(&mut s, 2, Appeal(Claim::Late))?;
            ok(&mut s, 5, Reconsider)?;
            if mode == "appeal" {
                target = 5000
            }
        }
        _ => anyhow::bail!("unknown path"),
    }
    assert_eq!(balances(&s), paid);
    let mut refund_seq = None;
    if target > 0 {
        issue(&mut s, order, 2, Reconcile, R::Unconfirmed)?;
        assert!(!pay(&mut s, &terms, refund(target - 1))?.accepted);
        let original = s.world.journal_revision;
        let at = s.world.now.0;
        let out = pay(&mut s, &terms, refund(target))?;
        assert!(out.accepted);
        refund_seq = Some(out.event_refs[0]);
        // Simulate loss of the payment reply before support confirmation.
        s = open(&dir.db())?;
        let after = balances(&s);
        assert_eq!(
            s.returns_view(auth145(2), order)?
                .unwrap()
                .history
                .last()
                .unwrap()
                .stage,
            r::Stage::Due(target)
        );
        let host = p::Admission {
            active_world: ID,
            actor: 1,
            terms: &terms,
            operation: refund(target),
            allowed: true,
            available: true,
        };
        let cmd = p::Command {
            actor: 1,
            world_id: ID.into(),
            request_id: format!("pay-{original}"),
            expected_minute: at,
            expected_revision: original,
            kind: refund(target),
            terms: terms.clone(),
        };
        for _ in 0..10 {
            assert_eq!(
                s.confirm_payment(&host, cmd.clone())?.event_refs,
                out.event_refs
            );
            assert!(!pay(&mut s, &terms, refund(target))?.accepted);
        }
        assert_eq!(balances(&s), after);
        assert_eq!(s.world.journal_revision, original + 1);
        ok(&mut s, 5, Reconcile)?;
        issue(&mut s, order, 2, Reconcile, R::WrongStage)?;
    }
    let workflow_us = begin.elapsed().as_micros();
    assert!(!pay(&mut s, &terms, refund(gross))?.accepted);
    let reload = open(&dir.db())?;
    assert_eq!(s.world.digest(), reload.world.digest());
    let view = reload.returns_view(auth145(2), order)?.unwrap();
    assert_eq!(s.returns_view(auth145(1), order)?, Some(view.clone()));
    let status = view.history.last().unwrap().stage;
    assert_eq!(
        status,
        match mode.as_str() {
            "exchange" => r::Stage::Replaced,
            "reserved" | "withdraw" => r::Stage::Withdrawn,
            "timeout" | "denial" => r::Stage::FinalDenial,
            _ => r::Stage::Paid(r::Receipt {
                transaction_id: tx,
                refund_seq: refund_seq.unwrap(),
                total_minor: target
            }),
        }
    );
    let after = balances(&reload);
    let fee = target * 345 / gross;
    assert_eq!(
        after,
        [paid[0] + target, paid[1] - target + fee, paid[2] - fee]
    );
    let current = reload.checkout_order(user, order)?.expect("paid order");
    assert_eq!(
        current.state,
        if cancelled {
            c::State::Refunded
        } else {
            c::State::Paid
        }
    );
    assert_eq!(current.payment_ref, Some(tx));
    let reserved = reload
        .world
        .checkout_reserved(ID, lot, reload.world.now)
        .unwrap();
    let catalog = reload.stores_catalog(m::Access::Observe { world_id: ID })?;
    let remaining = catalog
        .offers
        .iter()
        .find(|o| o.lot_id == lot)
        .unwrap()
        .remaining;
    let quarantine = view
        .history
        .iter()
        .filter(|step| step.stage == r::Stage::Replaced)
        .count();
    let left = available(&reload)?;
    assert_eq!(left + reserved, remaining);
    assert_eq!(
        usize::from(units),
        usize::from(remaining) + quarantine + usize::from(!cancelled)
    );
    assert_eq!(left, u16::from(cancelled));
    assert_eq!(
        reload.world.residents[&2].items.len(),
        n + usize::from(!cancelled)
    );
    let db = Connection::open(dir.db())?;
    let mut stmt=db.prepare("SELECT seq,t,kind,payload FROM events WHERE kind IN ('stores','checkout','payment','delivery','returns') ORDER BY seq")?;
    let mut rows = stmt.query([])?;
    let mut trace = Vec::new();
    while let Some(row) = rows.next()? {
        let seq: i64 = row.get(0)?;
        let minute: i64 = row.get(1)?;
        let kind: String = row.get(2)?;
        let event: serde_json::Value = serde_json::from_str(&row.get::<_, String>(3)?)?;
        let record = &event["record"];
        let fact = match kind.as_str() {
            "payment" => {
                json!({"status":record["status"],"movement":record["movement"],"transaction":record["transaction_id"]})
            }
            "delivery" => {
                json!({"action":record["command"]["action"],"source_refs":record["source_refs"]})
            }
            "returns" => json!({"stage":record["stage"],"source_refs":record["source_refs"]}),
            _ => json!({}),
        };
        trace.push(json!([seq, minute, kind, fact]));
    }
    let elapsed = starts.elapsed().as_micros();
    let rss = std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|text| {
            text.lines().find_map(|s| {
                s.strip_prefix("VmHWM:")?
                    .split_whitespace()
                    .next()?
                    .parse::<usize>()
                    .ok()
            })
        });
    println!(
        "CASE145 {}",
        json!({"seed":seed(),"mode":mode,"world_id":ID,
        "order":order,"payment":tx,"lot":lot,"placed":units,"reserved":reserved,"remaining":remaining,
        "quarantined":quarantine,"received":reload.world.residents[&2].items.len()-n,
        "available":left,"delivery_seq":facts.last_seq,"late":facts.late,"before":before,"paid":paid,"after":after,
        "wait_minutes":wait,"history":view.history,"trace":trace,"refund_seq":refund_seq,
        "workflow_us":workflow_us,"elapsed_us":elapsed,"rss_kib":rss})
    );
    Ok(())
}
