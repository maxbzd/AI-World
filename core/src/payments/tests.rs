use super::commit::Boundary;
use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

const WORLD: &str = "kyiv-142";

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        static SEQ: AtomicU64 = AtomicU64::new(1);
        let dir = std::env::temp_dir().join(format!(
            "pay142-{}-{}",
            std::process::id(),
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        Self(dir)
    }
    fn db(&self) -> PathBuf {
        self.0.join("world.sqlite")
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(p: &Path) -> Sim {
    Sim::open_saved(p, pack(), brain()).unwrap()
}

fn new(seed: u64) -> (Temp, Sim) {
    let d = Temp::new();
    let mut s = Sim::create(&d.db(), pack(), seed, 12, brain()).unwrap();
    s.god(
        vec![1],
        vec![GodOp::SetCash { uah: 1000.0 }],
        "synthetic buyer",
    )
    .unwrap();
    s.god(
        vec![2, 3],
        vec![GodOp::SetCash { uah: 100_000.0 }],
        "synthetic owners",
    )
    .unwrap();
    for i in [2, 3] {
        let start = Primitive::StartBusiness {
            name: format!("Workshop {i}"),
            archetype: "consulting".into(),
            pitch: "fictional company".into(),
            capital_uah: 50_000.0,
        };
        assert!(s.act_now(i, "Open shop", vec![start], s.world.now).unwrap()[0].ok);
    }
    (d, s)
}

fn command(s: &Sim, kind: Operation) -> Command {
    let revision = s.world.journal_revision;
    Command {
        world_id: WORLD.into(),
        request_id: format!("pay:{revision}"),
        actor: if matches!(kind, Operation::Refund { .. }) {
            2
        } else {
            1
        },
        expected_revision: revision,
        expected_minute: s.world.now.0,
        kind,
        terms: Terms {
            payer: Account::Resident(1),
            recipient: Account::Business(1),
            service: 2,
            basis_ref: Basis {
                kind: "order".into(),
                world_id: WORLD.into(),
                id: 71,
                version: 1,
            },
            currency: "UAH".into(),
            amount_minor: 12345,
            fee_minor: 345,
        },
    }
}

fn host(c: &Command) -> Admission<'_> {
    Admission {
        active_world: WORLD,
        actor: c.actor,
        terms: &c.terms,
        operation: c.kind,
        allowed: true,
        available: true,
    }
}
fn execute(s: &mut Sim, c: &Command) -> Reply {
    s.confirm_payment(&host(c), c.clone()).unwrap()
}
fn run(s: &mut Sim, op: Operation) -> Reply {
    let c = command(s, op);
    let r = execute(s, &c);
    assert!(r.accepted, "{r:?}");
    let m = r.movement;
    assert_eq!(m.payer + m.recipient + m.service + m.held_minor, 0);
    assert_eq!(r.event_refs, [s.world.journal_revision]);
    r
}
fn statement(s: &Sim, actor: u32, account: Account) -> Statement {
    s.payment_statement(
        &Viewer {
            active_world: WORLD,
            actor,
            allowed: true,
        },
        account,
        None,
        100,
    )
    .unwrap()
    .unwrap()
}
fn balances(s: &Sim) -> [i64; 4] {
    [
        s.world.residents[&1].cash_minor,
        s.world.businesses[&1].cash_minor,
        s.world.businesses[&2].cash_minor,
        statement(s, 1, Account::Resident(1)).held_minor,
    ]
}
fn assert_refusal(s: &mut Sim, c: &Command, why: Reason) {
    let before = (s.world.digest(), s.world.journal_revision);
    let r = execute(s, c);
    assert_eq!(r.reason, why);
    assert!(!r.accepted && r.event_refs.is_empty() && r.movement == Movement::default());
    assert_eq!(before, (s.world.digest(), s.world.journal_revision));
}
#[test]
fn direct_retries_race_and_wrong_key() {
    let (dir, mut s) = new(142001);
    let mut other = open(&dir.db());
    let c = command(&s, Operation::Pay);
    let receipt = execute(&mut s, &c);
    assert!(receipt.accepted);
    assert_refusal(&mut other, &c, Reason::Stale);
    for _ in 0..10 {
        drop(s);
        s = open(&dir.db());
        assert_eq!(execute(&mut s, &c), receipt);
    }
    assert_eq!(balances(&s), [87655, 5012000, 5000345, 0]);
    let mut changed = c.clone();
    changed.terms.amount_minor += 1;
    assert_refusal(&mut s, &changed, Reason::Conflict);
    let mut changed = command(&s, Operation::Pay);
    changed.terms.basis_ref.version += 1;
    assert_refusal(&mut s, &changed, Reason::Conflict);
    assert_eq!(s.world.journal_revision, c.expected_revision + 1);
}

#[test]
fn hold_capture_refund_and_participant_statements() {
    let (d, mut s) = new(142002);
    let initial = balances(&s);
    let id = run(&mut s, Operation::Hold).transaction_id.unwrap();
    assert_eq!(balances(&s), [87655, 5000000, 5000000, 12345]);
    assert!(statement(&s, 2, Account::Business(1)).entries.is_empty());
    drop(s);
    s = open(&d.db());
    let capture = Operation::Capture { transaction_id: id };
    assert_eq!(run(&mut s, capture).movement.payer, 0);
    let again = command(&s, capture);
    assert_refusal(&mut s, &again, Reason::InvalidState);
    let refund = |total_minor| Operation::Refund {
        transaction_id: id,
        total_minor,
    };
    for target in [1, 2, 35, 36, 1017, 12344, 12345] {
        let r = run(&mut s, refund(target));
        assert_eq!(
            r.status,
            Some(if target == 12345 {
                Status::Refunded
            } else {
                Status::PartiallyRefunded
            })
        );
        let fee = target * 345 / 12345;
        assert_eq!(
            balances(&s),
            [87655 + target, 5012000 - target + fee, 5000345 - fee, 0]
        );
        let again = command(&s, refund(target));
        assert_refusal(&mut s, &again, Reason::InvalidState);
    }
    drop(s);
    s = open(&d.db());
    assert_eq!(balances(&s), initial);
    let account = Account::Resident(1);
    let full = statement(&s, 1, account);
    assert_eq!(full.entries.len(), 9);
    assert_eq!(full.entries.iter().map(|e| e.cash_delta).sum::<i64>(), 0);
    let view = Viewer {
        actor: 1,
        allowed: true,
        active_world: WORLD,
    };
    let first = s
        .payment_statement(&view, account, None, 2)
        .unwrap()
        .unwrap();
    let next = s
        .payment_statement(&view, account, first.next_before, 10)
        .unwrap()
        .unwrap();
    assert_eq!(
        first
            .entries
            .into_iter()
            .chain(next.entries)
            .collect::<Vec<_>>(),
        full.entries
    );
    assert!(
        s.payment_statement(&view, Account::Business(1), None, 1)
            .unwrap()
            .is_none()
    );
    assert!(
        s.payment_statement(
            &Viewer {
                allowed: false,
                ..view
            },
            account,
            None,
            1
        )
        .unwrap()
        .is_none()
    );
    let statement = serde_json::to_string(&full).unwrap();
    assert!(!statement.contains("request_id") && !statement.contains("recipient"));
}

#[test]
fn cancellation_works_after_seller_closes() {
    let (d, mut s) = new(142003);
    let id = run(&mut s, Operation::Hold).transaction_id.unwrap();
    let event = Event::BusinessClosed {
        id: 1,
        reason: "test".into(),
    };
    s.store.append(s.world.now, &event).unwrap();
    drop(s);
    s = open(&d.db());
    let capture = command(&s, Operation::Capture { transaction_id: id });
    assert_refusal(&mut s, &capture, Reason::Unavailable);
    run(&mut s, Operation::Cancel { transaction_id: id });
    assert_eq!(s.world.residents[&1].cash_minor, 100000);
    assert_eq!(statement(&s, 1, Account::Resident(1)).held_minor, 0);
    let again = command(&s, Operation::Cancel { transaction_id: id });
    assert_refusal(&mut s, &again, Reason::InvalidState);
}

#[test]
fn missing_unit_revocation_busy_tampering_and_wrong_world() {
    let (_d, mut s) = new(142004);
    let c = command(&s, Operation::Pay);
    let mut bad = c.clone();
    bad.terms.amount_minor = 100001;
    assert_refusal(&mut s, &bad, Reason::InsufficientFunds);
    let mut bad = c.clone();
    bad.actor = 2;
    assert_refusal(&mut s, &bad, Reason::Denied);
    let mut bad = c.clone();
    bad.expected_minute += 1;
    assert_refusal(&mut s, &bad, Reason::Stale);
    let mut bad = c.clone();
    bad.world_id = "other".into();
    assert_refusal(&mut s, &bad, Reason::WrongScope);
    let mut bad = c.clone();
    bad.terms.currency = "EUR".into();
    assert_refusal(&mut s, &bad, Reason::Invalid);
    let mut bad = c.clone();
    bad.terms.service = 1;
    assert_refusal(&mut s, &bad, Reason::Invalid);
    let mut bad = c.clone();
    bad.terms.amount_minor = 1;
    assert_eq!(
        s.confirm_payment(&host(&c), bad).unwrap().reason,
        Reason::Denied
    );
    for amount in [0, -1, 345, i64::MAX, i64::MIN] {
        let mut bad = c.clone();
        bad.terms.amount_minor = amount;
        assert_refusal(&mut s, &bad, Reason::Invalid);
    }
    let mut h = host(&c);
    h.available = false;
    assert_eq!(
        s.confirm_payment(&h, c.clone()).unwrap().reason,
        Reason::Busy
    );
    h.allowed = false;
    assert_eq!(
        s.confirm_payment(&h, c.clone()).unwrap().reason,
        Reason::Denied
    );
    assert_eq!(balances(&s), [100000, 5000000, 5000000, 0]);
}

#[test]
fn insufficient_service_or_seller_funds_cannot_partially_refund() {
    let (_d, mut s) = new(142005);
    let transaction_id = run(&mut s, Operation::Pay).transaction_id.unwrap();
    let c = command(
        &s,
        Operation::Refund {
            transaction_id,
            total_minor: 12345,
        },
    );
    // Counterexamples only: simulate tills spent between settlement and refund.
    for (id, amount) in [(1, 11999), (2, 344)] {
        let original = std::mem::replace(
            &mut s.world.businesses.get_mut(&id).unwrap().cash_minor,
            amount,
        );
        assert_refusal(&mut s, &c, Reason::InsufficientFunds);
        s.world.businesses.get_mut(&id).unwrap().cash_minor = original;
    }
    s.world.residents.get_mut(&1).unwrap().cash_minor = i64::MAX;
    assert_refusal(&mut s, &c, Reason::Overflow);
}

#[test]
fn reject_tampered_money_key_time_or_missing_marker() {
    for sql in [
        "UPDATE events SET payload=replace(payload,'\"recipient\":12000','\"recipient\":11999') WHERE kind='payment'",
        "UPDATE events SET payload=replace(payload,'pay:', 'new:') WHERE kind='payment'",
        "UPDATE events SET t=t+1 WHERE kind='payment'",
        "UPDATE events SET subject=2 WHERE kind='payment'",
        "DELETE FROM meta WHERE key='payments.v1.seal'",
    ] {
        let (d, mut s) = new(142006);
        run(&mut s, Operation::Pay);
        assert_eq!(s.store.payment_db().execute(sql, []).unwrap(), 1);
        drop(s);
        assert!(Sim::open_saved(&d.db(), pack(), brain()).is_err(), "{sql}");
        assert!(Sim::open(&d.db(), pack(), brain()).is_err(), "{sql}");
    }
}

#[test]
fn sqlite_failure_rolls_back_both_row_and_world() {
    let (d, mut s) = new(142007);
    let before = s.world.digest();
    let c = command(&s, Operation::Pay);
    s.store.payment_db().execute_batch("CREATE TEMP TRIGGER stop142 BEFORE INSERT ON meta WHEN NEW.key='payments.v1.seal' BEGIN SELECT RAISE(ABORT,'stop'); END;").unwrap();
    assert!(s.confirm_payment(&host(&c), c.clone()).is_err());
    assert_eq!(s.world.digest(), before);
    drop(s);
    s = open(&d.db());
    assert_eq!(s.world.digest(), before);
    assert!(execute(&mut s, &c).accepted);
}

#[test]
fn process_loss_before_and_after_commit() {
    // Child exits inside the write path, not via an unwinding mock transaction.
    if let Ok(db) = std::env::var("PAY142_CHILD_DB") {
        let c: Command = serde_json::from_str(&std::env::var("PAY142_COMMAND").unwrap()).unwrap();
        let after = std::env::var("PAY142_BOUNDARY").unwrap() == "after";
        open(Path::new(&db))
            .payment_at(&host(&c), c.clone(), |stage| {
                if (stage == Boundary::AfterCommit) == after {
                    std::process::exit(42)
                }
            })
            .unwrap();
        panic!("boundary was not reached")
    }
    for seed in [142008, 142009] {
        for side in ["before", "after"] {
            let (d, mut s) = new(seed);
            let initial = balances(&s);
            let id = s.world.journal_revision + 1;
            for op in [
                Operation::Hold,
                Operation::Capture { transaction_id: id },
                Operation::Refund {
                    transaction_id: id,
                    total_minor: 6000,
                },
                Operation::Refund {
                    transaction_id: id,
                    total_minor: 12345,
                },
            ] {
                let c = command(&s, op);
                drop(s);
                let r = std::process::Command::new(std::env::current_exe().unwrap())
                    .args([
                        "--exact",
                        "payments::tests::process_loss_before_and_after_commit",
                    ])
                    .env("PAY142_CHILD_DB", d.db())
                    .env("PAY142_COMMAND", serde_json::to_string(&c).unwrap())
                    .env("PAY142_BOUNDARY", side)
                    .output()
                    .unwrap();
                assert_eq!(r.status.code(), Some(42), "{r:?}");
                s = open(&d.db());
                assert_eq!(
                    s.world.journal_revision,
                    c.expected_revision + i64::from(side == "after")
                );
                let reply = execute(&mut s, &c);
                assert!(reply.accepted);
                assert_eq!(execute(&mut s, &c), reply);
                assert_eq!(s.world.journal_revision, c.expected_revision + 1);
            }
            assert_eq!(balances(&s), initial);
        }
    }
}

#[test]
fn copied_world_must_not_hide_an_inherited_hold_or_confirm_the_old_checkout() {
    let (_d, mut s) = new(142010);
    let id = run(&mut s, Operation::Hold).transaction_id.unwrap();
    let copy = Temp::new();
    s.fork(&copy.db(), Some(142011)).unwrap();
    let mut fork = open(&copy.db());
    let actor = 1;
    let guard = Viewer {
        active_world: "fork",
        actor,
        allowed: true,
    };
    assert!(
        fork.payment_statement(&guard, Account::Resident(1), None, 5)
            .is_err()
    );
    let mut c = command(&fork, Operation::Capture { transaction_id: id });
    c.world_id = "fork".into();
    c.terms.basis_ref.world_id = "fork".into();
    let mut h = host(&c);
    h.active_world = "fork";
    assert_eq!(
        fork.confirm_payment(&h, c.clone()).unwrap().reason,
        Reason::WrongScope
    );
    run(&mut s, Operation::Cancel { transaction_id: id });
    let clean = Temp::new();
    s.fork(&clean.db(), None).unwrap();
    let fork = open(&clean.db());
    let wallet = fork
        .payment_statement(&guard, Account::Resident(1), None, 5)
        .unwrap()
        .unwrap();
    assert_eq!(wallet.spendable_minor, 100000);
    assert!(wallet.entries.is_empty());
}

#[test]
fn voluntary_gift_after_a_hold_sees_only_available_cash() {
    let (_d, mut s) = new(142012);
    let id = run(&mut s, Operation::Hold).transaction_id.unwrap();
    let gift = |n| Primitive::Transfer {
        to: 4,
        amount_minor: n,
    };
    assert!(
        !s.act_now(1, "one unit short", vec![gift(87656)], s.world.now)
            .unwrap()[0]
            .ok
    );
    assert!(
        s.act_now(1, "spend available cash", vec![gift(87655)], s.world.now)
            .unwrap()[0]
            .ok
    );
    run(&mut s, Operation::Capture { transaction_id: id });
    assert_eq!(balances(&s), [0, 5012000, 5000345, 0]);
}

#[test]
fn viewing_the_quote_is_not_a_payment_and_stale_approval_fails() {
    let (_d, mut s) = new(142013);
    let c = command(&s, Operation::Pay);
    let before = s.world.digest();
    for _ in 0..10 {
        let Preview::Ready {
            terms,
            if_confirmed,
            ..
        } = s.preview_payment(&host(&c), &c).unwrap()
        else {
            panic!("missing quote")
        };
        assert_eq!(terms, c.terms);
        assert_eq!(
            if_confirmed,
            Movement {
                payer: -12345,
                recipient: 12000,
                service: 345,
                held_minor: 0
            }
        );
    }
    assert_eq!(s.world.digest(), before);
    assert_eq!(s.world.journal_revision, c.expected_revision);
    s.run_until(SimTime(s.world.now.0 + 1)).unwrap();
    assert_refusal(&mut s, &c, Reason::Stale);
}

#[test]
fn a_changed_live_record_is_never_reported_as_a_successful_retry() {
    let (_d, mut s) = new(142014);
    let c = command(&s, Operation::Pay);
    assert!(execute(&mut s, &c).accepted);
    let wallet = statement(&s, 1, Account::Resident(1));
    assert_eq!(wallet.entries[0].fee_minor, Some(345));
    assert_eq!(
        statement(&s, 3, Account::Business(2)).entries[0].price_minor,
        None
    );
    s.store.payment_db().execute("UPDATE events SET payload=replace(payload,'\"recipient\":12000','\"recipient\":11999') WHERE kind='payment'",[]).unwrap();
    assert!(s.confirm_payment(&host(&c), c.clone()).is_err());
    assert!(
        s.payment_statement(
            &Viewer {
                active_world: WORLD,
                actor: 1,
                allowed: true
            },
            Account::Resident(1),
            None,
            5
        )
        .is_err()
    );
}
