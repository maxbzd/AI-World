use super::*;
use aiworld_core::studio::Founder;
use rusqlite::Connection;
use std::{
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};

struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Self {
        static ID: AtomicU64 = AtomicU64::new(0);
        let d = std::env::temp_dir().join(format!(
            "hosting-106-{}-{}",
            std::process::id(),
            ID.fetch_add(1, Ordering::SeqCst)
        ));
        std::fs::create_dir(&d).unwrap();
        Self(d)
    }
    fn file(&self) -> PathBuf {
        self.0.join("new.db")
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn memory() -> Sim {
    create(Path::new(":memory:"), 106002).unwrap()
}
fn rent(s: &mut Sim) {
    assert!(send(s, A, Some(OWNER), BASIC).unwrap().accepted);
}
fn start(s: &mut Sim) -> i64 {
    send(s, A, Some(BUYER), Action::StartOrder)
        .unwrap()
        .delivery
        .unwrap()
        .order_id
}

#[test]
fn off_wrong_actor_meter_and_observer_are_not_authority() -> Result<()> {
    let mut s = memory();
    let r = ask(&s, A, Some(OWNER), BASIC);
    let g = auth(&s, A, r.actor);
    let before = (s.world.digest(), s.world.journal_revision);
    let variants = [
        Grant {
            world_id: "copy",
            ..g
        },
        Grant { version: 2, ..g },
        Grant { site_id: B, ..g },
        Grant {
            principal: Principal::Resident(BUYER),
            ..g
        },
        Grant {
            principal: Principal::Observer,
            ..g
        },
        Grant {
            principal: Principal::Meter,
            ..g
        },
        Grant {
            owner_id: BUYER,
            ..g
        },
    ];
    for v in variants {
        assert!(!s.host_site(Access::Authorized(v), r.clone())?.accepted);
    }
    assert_eq!(s.host_site(Access::Disabled, r)?.reason, Reason::Disabled);
    assert!(s.hosting_view(Access::Disabled, None)?.is_none());
    assert_eq!(before, (s.world.digest(), s.world.journal_revision));
    Ok(())
}

#[test]
fn exact_cash_quote_and_duplicate_across_a_lost_response() -> Result<()> {
    let tmp = Scratch::new();
    let file = tmp.file();
    let mut s = create(&file, 106003)?;
    s.god(vec![1], vec![GodOp::SetCash { uah: 11.99 }], "short")?;
    assert_eq!(
        send(&mut s, A, Some(1), BASIC)?.reason,
        Reason::InsufficientFunds
    );
    s.god(vec![1], vec![GodOp::SetCash { uah: 12.0 }], "exact")?;
    assert_eq!(
        send(
            &mut s,
            A,
            Some(1),
            Action::Rent {
                tariff: Tariff::Start,
                quoted_minor: 1199
            }
        )?
        .reason,
        Reason::QuoteChanged
    );
    let r = ask(&s, A, Some(1), BASIC);
    let paid = perform(&mut s, r.clone())?;
    assert_eq!(paid.amount_minor, 1200);
    let mut s = checked_restart(s, &file)?;
    let echo = perform(&mut s, r.clone())?;
    assert_eq!(echo.reason, Reason::Replayed);
    assert_eq!(echo.event_refs, paid.event_refs);
    assert_eq!(s.world.residents[&1].cash_minor, 0);
    let changed = Request {
        action: Action::Upgrade { quoted_minor: 2400 },
        ..r
    };
    assert_eq!(perform(&mut s, changed)?.reason, Reason::Conflict);
    Ok(())
}

#[test]
fn window_boundary_does_not_double_capacity_or_overflow() -> Result<()> {
    let mut s = memory();
    rent(&mut s);
    s.run_until(SimTime(9))?;
    let traffic = Action::Demand { requests: u32::MAX };
    let r = ask(&s, A, None, traffic);
    let burst = perform(&mut s, r.clone())?;
    assert_eq!((burst.reason, burst.served), (Reason::Partial, 8));
    s.run_until(SimTime(10))?;
    assert_eq!(perform(&mut s, r)?.served, 0);
    assert_eq!(send(&mut s, A, None, traffic)?.reason, Reason::Overloaded);
    assert_eq!(
        view(&s, A, OWNER, None)?.availability,
        Availability::Full { retry_at: 19 }
    );
    s.run_until(SimTime(19))?;
    assert_eq!(send(&mut s, A, None, traffic)?.served, 8);
    Ok(())
}

#[test]
fn upgrade_rounds_up_and_downgrade_keeps_the_live_window() -> Result<()> {
    let mut s = memory();
    rent(&mut s);
    s.run_until(SimTime(1439))?;
    let x = view(&s, A, OWNER, None)?.owner_panel.unwrap();
    assert_eq!(x.upgrade_minor, Some(2));
    assert_eq!(
        send(&mut s, A, Some(1), Action::Upgrade { quoted_minor: 2 })?.amount_minor,
        2
    );
    assert_eq!(
        send(&mut s, A, None, Action::Demand { requests: 31 })?.served,
        31
    );
    s.run_until(SimTime(1440))?;
    assert_eq!(
        view(&s, A, OWNER, None)?.availability,
        Availability::Expired
    );
    rent(&mut s);
    assert_eq!(
        view(&s, A, OWNER, None)?.availability,
        Availability::Full { retry_at: 1449 }
    );
    assert_eq!(
        send(&mut s, A, None, Action::Demand { requests: 2 })?.reason,
        Reason::Overloaded
    );
    s.run_until(SimTime(1449))?;
    assert_eq!(
        send(&mut s, A, None, Action::Demand { requests: 31 })?.served,
        8
    );
    Ok(())
}

#[test]
fn order_does_not_follow_a_new_owner_or_a_different_site() -> Result<()> {
    let mut s = memory();
    rent(&mut s);
    let order_id = start(&mut s);
    let n = Some(order_id);
    assert!(view(&s, A, 3, n)?.order.is_none());
    assert!(view(&s, A, OWNER, n)?.order.is_none());
    assert!(view(&s, A, BUYER, n)?.owner_panel.is_none());
    assert!(view(&s, B, BUYER, n)?.order.is_none());
    assert!(!send(&mut s, A, Some(3), Action::Deliver { order_id })?.accepted);
    let mut g = auth(&s, A, Some(BUYER));
    g.owner_id = 3;
    g.version = 2;
    let mut r = ask(&s, A, Some(BUYER), Action::Deliver { order_id });
    r.version = 2;
    assert!(!s.host_site(Access::Authorized(g), r.clone())?.accepted);
    assert!(
        s.hosting_view(Access::Authorized(g), n)?
            .unwrap()
            .order
            .is_none()
    );
    g.owner_id = OWNER;
    let sent = s.host_site(Access::Authorized(g), r)?;
    assert_eq!(sent.delivery.unwrap().source_version, 1);
    assert_eq!(sent.delivery.unwrap().state, State::Delivered);
    Ok(())
}

#[test]
fn cancel_after_expiry_is_terminal() -> Result<()> {
    let mut s = memory();
    rent(&mut s);
    let order_id = start(&mut s);
    s.run_until(SimTime(1440))?;
    assert_eq!(
        send(&mut s, A, Some(2), Action::Cancel { order_id })?
            .delivery
            .unwrap()
            .state,
        State::Cancelled
    );
    rent(&mut s);
    assert_eq!(
        send(&mut s, A, Some(2), Action::Deliver { order_id })?.reason,
        Reason::Conflict
    );
    Ok(())
}

#[test]
fn stale_writer_and_clock_cannot_charge() -> Result<()> {
    let tmp = Scratch::new();
    let file = tmp.file();
    let mut s = create(&file, 106002)?;
    let mut stale = reopen(&file)?;
    let r = ask(&s, A, Some(1), BASIC);
    s.run_until(SimTime(1))?;
    assert_eq!(perform(&mut stale, r.clone())?.reason, Reason::Stale);
    assert_eq!(perform(&mut s, r)?.reason, Reason::Stale);
    rent(&mut s);
    assert_eq!(send(&mut stale, B, Some(1), BASIC)?.reason, Reason::Stale);
    assert!(
        stale
            .hosting_view(Access::Authorized(auth(&stale, A, Some(1))), None)?
            .is_none()
    );
    Ok(())
}

#[test]
fn failure_rolls_back_without_stealing_an_active_transaction() -> Result<()> {
    let tmp = Scratch::new();
    let file = tmp.file();
    let mut s = create(&file, 106003)?;
    let before = (s.world.digest(), s.world.journal_revision);
    s.store.begin()?;
    assert!(send(&mut s, A, Some(1), BASIC).is_err());
    s.store.rollback()?;
    let db = Connection::open(&file)?;
    db.execute_batch("CREATE TRIGGER stop BEFORE INSERT ON events WHEN NEW.kind='hosting' BEGIN SELECT RAISE(ABORT,'synthetic outage'); END;")?;
    assert!(send(&mut s, A, Some(1), BASIC).is_err());
    assert_eq!(before, (s.world.digest(), s.world.journal_revision));
    db.execute_batch("DROP TRIGGER stop")?;
    let mut s = checked_restart(s, &file)?;
    rent(&mut s);
    Ok(())
}

#[test]
fn both_loaders_reject_tampered_effect_index_and_version() -> Result<()> {
    for change in [
        "payload=json_set(payload,'$.record.effect.amount_minor',1201)",
        "payload=json_set(payload,'$.record.payload_version',2)",
        "payload=json_set(payload,'$.record.request.expected_revision',9223372036854775807)",
        "subject=1",
        "kind='other'",
    ] {
        let tmp = Scratch::new();
        let file = tmp.file();
        let mut s = create(&file, 106001)?;
        rent(&mut s);
        drop(s);
        assert_eq!(
            Connection::open(&file)?.execute(
                &format!("UPDATE events SET {change} WHERE kind='hosting'"),
                []
            )?,
            1
        );
        assert!(reopen(&file).is_err(), "{change}");
        assert!(Sim::open(&file, pack()?, brain()).is_err(), "{change}");
    }
    Ok(())
}

#[test]
fn studio_rewrite_then_first_lease_and_reload() -> Result<()> {
    let tmp = Scratch::new();
    let file = tmp.file();
    let mut s = Sim::create_studio(&file, pack()?, 106009, 6, brain())?;
    s.store.meta_set("studio", "pending")?;
    assert_eq!(send(&mut s, A, Some(1), BASIC)?.reason, Reason::Unavailable);
    s.cast_batch(
        aiworld_core::casting::CastBrief::Realistic,
        None,
        true,
        |_, _, _| {},
    )?;
    let people = s
        .world
        .residents
        .values()
        .map(|r| Founder::from_resident(r, s.world.now))
        .collect();
    s.start_cast(people, &format!("{:016x}", s.world.digest()))?;
    assert_eq!(
        s.world.journal_revision,
        s.store.load_events()?.len() as i64
    );
    s.god(
        vec![1],
        vec![GodOp::SetAge { years: 25 }, GodOp::SetCash { uah: 500.0 }],
        "control",
    )?;
    rent(&mut s);
    let _ = checked_restart(s, &file)?;
    Ok(())
}

#[test]
fn queue_can_be_rediscovered_after_restart_without_order_number() -> Result<()> {
    let temp = Scratch::new();
    let file = temp.file();
    let mut s = create(&file, 106301)?;
    assert!(
        send(
            &mut s,
            A,
            Some(1),
            Action::Rent {
                tariff: Tariff::Plus,
                quoted_minor: 3600
            }
        )?
        .accepted
    );
    let ids: Vec<_> = (0..20).map(|_| start(&mut s)).collect();
    let mut s = checked_restart(s, &file)?;
    let queue = |s: &Sim, id, after| {
        s.hosting_inbox(Access::Authorized(auth(s, A, Some(id))), after)
            .unwrap()
            .unwrap()
    };
    assert_eq!(queue(&s, BUYER, 0).len(), 16);
    let remaining = queue(&s, BUYER, ids[15]);
    assert_eq!(
        remaining.iter().map(|x| x.order_id).collect::<Vec<_>>(),
        ids[16..]
    );
    assert!(queue(&s, OWNER, 0).is_empty());
    assert!(queue(&s, 3, 0).is_empty());
    assert!(send(&mut s, A, Some(2), Action::Deliver { order_id: ids[0] })?.accepted);
    assert!(send(&mut s, A, Some(2), Action::Cancel { order_id: ids[1] })?.accepted);
    let s = checked_restart(s, &file)?;
    assert_eq!(queue(&s, BUYER, 0)[0].order_id, ids[2]);
    assert_eq!(queue(&s, OWNER, 0)[0].order_id, ids[0]);
    assert_eq!(queue(&s, OWNER, 0).len(), 1);
    Ok(())
}

#[test]
fn backdating_both_columns_does_not_allow_load_before_lease() -> Result<()> {
    let temp = Scratch::new();
    let file = temp.file();
    let mut s = create(&file, 106302)?;
    s.run_until(SimTime(100))?;
    rent(&mut s);
    s.run_until(SimTime(101))?;
    assert_eq!(
        send(&mut s, A, None, Action::Demand { requests: 2 })?.served,
        2
    );
    drop(s);
    assert_eq!(
        Connection::open(&file)?.execute(
            "UPDATE events SET t=99,payload=json_set(payload,'$.record.request.expected_minute',99)
        WHERE kind='hosting' AND t=101",
            []
        )?,
        1
    );
    assert!(reopen(&file).is_err());
    assert!(Sim::open(&file, pack()?, brain()).is_err());
    Ok(())
}

#[test]
fn two_buyers_only_one_unit_and_new_revision_required() -> Result<()> {
    let mut s = memory();
    rent(&mut s);
    assert_eq!(
        send(&mut s, A, None, Action::Demand { requests: 7 })?.served,
        7
    );
    // Distinguish an accidental request-key collision from a genuine race.
    let collision = ask(&s, A, Some(3), Action::StartOrder);
    let other = Request {
        request_id: "buyer-3-race".into(),
        ..collision.clone()
    };
    let id = start(&mut s);
    assert_eq!(perform(&mut s, collision)?.reason, Reason::Conflict);
    assert_eq!(perform(&mut s, other)?.reason, Reason::Stale);
    assert_eq!(
        send(&mut s, A, Some(3), Action::StartOrder)?.reason,
        Reason::Overloaded
    );
    assert_eq!(
        view(&s, A, BUYER, Some(id))?.order.unwrap().state,
        State::Pending
    );
    s.run_until(SimTime(10))?;
    assert!(send(&mut s, A, Some(3), Action::StartOrder)?.accepted);
    Ok(())
}

#[test]
fn unreseeded_fork_inherits_history_but_not_authority() -> Result<()> {
    let temp = Scratch::new();
    let mut s = create(&temp.file(), 106405)?;
    let r = ask(&s, A, Some(OWNER), BASIC);
    let branch = temp.0.join("copy.db");
    s.fork(&branch, None)?;
    let mut copy = reopen(&branch)?;
    let gate = Grant {
        world_id: "copy106",
        ..auth(&copy, A, Some(OWNER))
    };
    assert_eq!(s.world.digest(), copy.world.digest());
    assert_eq!(
        copy.host_site(Access::Authorized(gate), r.clone())?.reason,
        Reason::Unavailable
    );
    let before = s.world.digest();
    let local = Request {
        world_id: "copy106".into(),
        ..r.clone()
    };
    assert_eq!(
        copy.host_site(Access::Authorized(gate), local.clone())?
            .amount_minor,
        1200
    );
    assert_eq!(s.world.digest(), before);
    assert_eq!(perform(&mut s, r)?.amount_minor, 1200);
    let mut copy = checked_restart(copy, &branch)?;
    let gate = Grant {
        revision: copy.world.journal_revision,
        ..gate
    };
    assert_eq!(
        copy.host_site(Access::Authorized(gate), local)?.reason,
        Reason::Replayed
    );
    assert_eq!(
        copy.world.residents[&OWNER].cash_minor,
        s.world.residents[&OWNER].cash_minor
    );
    Ok(())
}

#[test]
fn aggregate_batches_match_a_per_unit_oracle_at_irregular_intervals() -> Result<()> {
    for tariff in [Tariff::Start, Tariff::Plus] {
        let mut s = memory();
        assert!(
            send(
                &mut s,
                A,
                Some(OWNER),
                Action::Rent {
                    tariff,
                    quoted_minor: tariff.price_minor()
                }
            )?
            .accepted
        );
        let mut accepted = Vec::<i64>::new();
        let mut random = aiworld_core::rng::Rng::keyed(106401, &[88]);
        for i in 0..180 {
            let now = s.world.now.plus_minutes(random.range(0, 4));
            s.run_until(now)?;
            accepted.retain(|&at| now.0 - at < 10);
            let n = random.range(1, 11) as u32;
            let granted = n.min(tariff.capacity() - accepted.len() as u32);
            let mut request = ask(&s, A, None, Action::Demand { requests: n });
            request.request_id = format!("burst:{i}");
            let x = s.host_site(Access::Authorized(auth(&s, A, None)), request)?;
            assert_eq!((x.served, x.accepted), (granted, granted != 0));
            accepted.extend(std::iter::repeat_n(now.0, granted as usize));
            let live = view(&s, A, OWNER, None)?;
            assert_eq!(
                live.owner_panel.unwrap().served_in_window,
                accepted.len() as u32
            );
            assert_eq!(
                live.availability == Availability::Online,
                accepted.len() < tariff.capacity() as usize
            );
        }
    }
    Ok(())
}
