// Only compiled in a temporary, joined checkout. Real #93 state and SQLite
// commits, not mock receipts. Trusted catalog/availability remain fixture inputs.
#[test]
fn joint93_real_gift_then_order_then_reopen() {
    use crate::history::digital as d;
    let (dir, mut s) = new(142093);
    let access = d::Admission {
        active_world: WORLD,
        actor: 1,
        app_id: 1,
        version: 1,
        allowed: true,
        free_minutes: 60,
    };
    let digital = |s: &Sim, key: &str, kind, payload| {
        let snap = s.digital_snapshot(WORLD);
        d::Command {
            request_id: key.into(),
            world_id: WORLD.into(),
            actor: 1,
            expected_revision: snap.revision,
            expected_minute: snap.now_minute,
            kind,
            target: d::AppRef {
                world_id: WORLD.into(),
                kind: d::TargetKind::App,
                id: 1,
                version: 1,
            },
            payload,
        }
    };
    let install = digital(
        &s,
        "install",
        d::Kind::Install,
        d::Payload::Install { installed: true },
    );
    assert!(s.confirm_digital(&access, install).unwrap().accepted);
    let allow = digital(
        &s,
        "consent",
        d::Kind::Permission,
        d::Payload::Permission { allowed: true },
    );
    assert!(s.confirm_digital(&access, allow).unwrap().accepted);
    let stale = command(&s, Operation::Pay);
    let gift = digital(
        &s,
        "gift",
        d::Kind::Action,
        d::Payload::Action {
            action: d::Action::Transfer {
                to: 4,
                amount_minor: 100,
            },
        },
    );
    let other = s.world.residents[&4].cash_minor;
    let r = s.confirm_digital(&access, gift.clone()).unwrap();
    assert!(r.accepted);
    assert_refusal(&mut s, &stale, Reason::Stale);
    let next = s.world.now;
    s.run_until(SimTime(next.0 + 10)).unwrap();
    let mut collision = command(&s, Operation::Pay);
    collision.request_id = "gift".into();
    assert_refusal(&mut s, &collision, Reason::Conflict);
    let c = command(&s, Operation::Pay);
    let p = execute(&mut s, &c);
    assert!(p.accepted);
    let conflict = digital(
        &s,
        &c.request_id,
        d::Kind::Action,
        d::Payload::Action {
            action: d::Action::Transfer {
                to: 4,
                amount_minor: 12345,
            },
        },
    );
    assert_eq!(
        s.confirm_digital(&access, conflict).unwrap().reason,
        d::Reason::Conflict
    );
    assert_eq!(balances(&s), [87555, 5012000, 5000345, 0]);
    let snap = s.digital_snapshot(WORLD);
    assert_eq!(p.revision, snap.revision);
    let digest = s.world.digest();
    drop(s);
    s = open(&dir.db());
    for _ in 0..10 {
        assert_eq!(s.confirm_digital(&access, gift.clone()).unwrap(), r);
        assert_eq!(execute(&mut s, &c), p);
    }
    assert_eq!(balances(&s), [87555, 5012000, 5000345, 0]);
    assert_eq!(s.world.residents[&4].cash_minor, other + 100);
    assert_eq!(s.world.digest(), digest);
    let refund = run(
        &mut s,
        Operation::Refund {
            transaction_id: p.transaction_id.unwrap(),
            total_minor: 12345,
        },
    );
    assert_eq!(balances(&s), [99900, 5000000, 5000000, 0]);
    let revoke = digital(
        &s,
        "revoke",
        d::Kind::Permission,
        d::Payload::Permission { allowed: false },
    );
    assert!(s.confirm_digital(&access, revoke).unwrap().accepted);
    drop(s);
    s = open(&dir.db());
    assert_eq!(s.world.journal_revision, refund.revision + 1);
    assert!(!s.world.digital.installation(WORLD, 1, 1).unwrap().allowed);
    println!(
        "gift={:?} payment={:?} refund={:?} end_revision={}",
        r.event_refs, p.event_refs, refund.event_refs, s.world.journal_revision
    );
}
