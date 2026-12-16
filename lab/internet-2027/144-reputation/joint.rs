// Only linked in the temporary 140–145 checkout. Leave sibling PRs intact.
use aiworld_core::reputation as rep;
struct Inventory;
impl rep::Orders for Inventory {
    fn received(&self, w: &World, world_id: &str, n: i64, at: SimTime) -> Option<rep::Delivery> {
        if w.now != at {
            return None;
        }
        let facts = r::Source::facts(&SupportHost, w, world_id, n)?;
        let o = facts.order;
        if o.cancelled
            || o.world_id != world_id
            || o.order_id != n
            || o.currency != "UAH"
            || o.amount_minor <= 0
            || o.buyer == o.owner
            || w.businesses.get(&o.seller)?.owner != o.owner
        {
            return None;
        }
        let refund = match facts.refund {
            Some(f)
                if f.transaction_id == o.transaction_id
                    && (1..=o.amount_minor).contains(&f.total_minor) =>
            {
                Some(rep::Refund {
                    payment_seq: f.refund_seq,
                    full: f.total_minor == o.amount_minor,
                })
            }
            Some(_) => return None,
            None => None,
        };
        Some(rep::Delivery {
            buyer: o.buyer,
            seller: o.seller,
            product: o.product_id,
            payment_seq: o.transaction_id,
            received_seq: o.delivery_seq,
            received_minute: o.end_minute,
            refund,
        })
    }
}
fn visitor() -> rep::Access<'static> {
    rep::Access::Observe {
        world_id: world145(),
    }
}
fn push144(s: &mut Sim, actor: u32, action: rep::Action, want: rep::Reason) -> Result<i64> {
    let access = rep::Access::God {
        world_id: world145(),
        actor,
    };
    let rev = s.world.journal_revision;
    let c = rep::Command {
        actor,
        action,
        world_id: world145().into(),
        request_id: format!("feedback-{actor}-{rev}"),
        expected_revision: rev,
        expected_minute: s.world.now.0,
    };
    let cash = balances(s);
    let digest = s.world.digest();
    let out = s.review_command(access, Some(&Inventory), c.clone())?;
    assert_eq!(out.reason, want, "{action:?}");
    assert_eq!((out.amount_minor, out.cost_minutes), (0, 0));
    if want == rep::Reason::Applied {
        assert_eq!(out.event_refs, vec![rev + 1]);
        assert!(out.accepted);
        let again = s.review_command(access, Some(&Inventory), c)?;
        assert_eq!(
            (again.reason, again.event_refs),
            (rep::Reason::Replayed, out.event_refs)
        );
    } else {
        assert!(!out.accepted && out.event_refs.is_empty());
        assert_eq!((digest, rev), (s.world.digest(), s.world.journal_revision));
    }
    assert_eq!(cash, balances(s));
    Ok(s.world.journal_revision)
}
fn post144(s: &mut Sim, n: i64, actor: u32, want: rep::Reason) -> Result<i64> {
    push144(
        s,
        actor,
        rep::Action::Publish {
            purchase: rep::Purchase::Order { order_id: n },
            feedback: rep::Feedback {
                seller_stars: 2,
                product_stars: 1,
                topic: rep::Topic::Damaged,
            },
        },
        want,
    )
}
fn conclude144(
    s: &mut Sim,
    path: &Path,
    order: i64,
    id: i64,
    cancelled: bool,
    target: i64,
    mode: &str,
) -> Result<()> {
    let seller = |s: &Sim| {
        s.review_summary(visitor(), Some(&Inventory), 1, None)
            .map(Option::unwrap)
    };
    let before = seller(s)?;
    let money = balances(s);
    if cancelled {
        post144(s, order, 2, rep::Reason::Unavailable)?;
        assert_eq!(before.observations, 0);
    } else {
        post144(s, order, 2, rep::Reason::Duplicate)?;
        assert_eq!(before.observations, 1);
        assert_eq!(before.score.mean_stars, Some(2.));
        assert_eq!(
            before.cards[0].credit,
            if target > 0 {
                rep::Credit::Partial
            } else {
                rep::Credit::None
            }
        );
        assert_eq!(
            s.review_summary(visitor(), None, 1, None)?
                .unwrap()
                .observations,
            0
        );
        let answered = push144(
            s,
            1,
            rep::Action::Answer {
                review: id,
                version: id,
                reply: rep::Reply::OfferedHelp,
            },
            rep::Reason::Applied,
        )?;
        push144(
            s,
            2,
            rep::Action::Correct {
                review: id,
                version: answered,
                feedback: rep::Feedback {
                    seller_stars: 4,
                    product_stars: 2,
                    topic: rep::Topic::Service,
                },
            },
            rep::Reason::Applied,
        )?;
        let new = seller(s)?;
        assert_eq!(new.score.mean_stars, Some(4.));
        assert_eq!(new.observations, 1);
        assert!(new.cards[0].answer.is_none() && new.cards[0].answered_earlier);
        assert_eq!(new.cards[0].credit, before.cards[0].credit);
    }
    let other = open(path)?;
    let after = seller(&other)?;
    assert_eq!(seller(s)?, after);
    assert_eq!(balances(&other), money);
    let cx = Connection::open(path)?;
    let mut q =
        cx.prepare("select seq, t, payload from events where kind='reputation' order by seq")?;
    let mut rows = q.query([])?;
    let mut refs = vec![];
    while let Some(row) = rows.next()? {
        let payload: String = row.get(2)?;
        assert!(!payload.contains("address") && !payload.contains("district"));
        let event: serde_json::Value = serde_json::from_str(&payload)?;
        let r = &event["record"];
        assert_eq!(r["source_refs"][0], order);
        refs.push(json!([
            row.get::<_, i64>(0)?,
            row.get::<_, i64>(1)?,
            r["source_refs"]
        ]));
    }
    assert_eq!(refs.len(), if cancelled { 0 } else { 3 });
    println!(
        "REVIEW144 {}",
        json!({"mode":mode,"seed":seed(),"links":refs,"observations":after.observations,
        "credit":after.cards.first().map(|c|&c.credit),"before":before.score.mean_stars,"after":after.score.mean_stars,
        "cash_after_review":money,"digest":format!("{:016x}",s.world.digest())})
    );
    Ok(())
}

// Negative control for an accidental cross-join inside an adapter: valid seqs,
// legitimate buyer of *another* sale. The underlying receipt must still win.
fn misbound(s: &mut Sim, order: i64) -> Result<()> {
    struct Wrong;
    impl rep::Orders for Wrong {
        fn received(&self, w: &World, world_id: &str, n: i64, t: SimTime) -> Option<rep::Delivery> {
            let mut item = rep::Orders::received(&Inventory, w, world_id, n, t)?;
            item.buyer = 3;
            Some(item)
        }
    }
    let world_id = world145();
    assert!(rep::Orders::received(&Wrong, &s.world, world_id, order, s.world.now).is_some());
    let rev = s.world.journal_revision;
    let c = rep::Command {
        actor: 3,
        world_id: world_id.into(),
        request_id: "wrong".into(),
        expected_revision: rev,
        expected_minute: s.world.now.0,
        action: rep::Action::Publish {
            purchase: rep::Purchase::Order { order_id: order },
            feedback: rep::Feedback {
                seller_stars: 5,
                product_stars: 5,
                topic: rep::Topic::Service,
            },
        },
    };
    let response = s.review_command(rep::Access::God { world_id, actor: 3 }, Some(&Wrong), c)?;
    assert_eq!(response.reason, rep::Reason::Unavailable);
    assert_eq!(rev, s.world.journal_revision);
    Ok(())
}
