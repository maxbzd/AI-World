//! Reproducible host path, not part of standard AI World. Only synthetic
//! worlds or a disposable copy of the seven-day control from baseline.rs.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    payments::{
        Account, Admission, Basis, Command, Operation, Preview, Reason, Reply, Terms, Viewer,
    },
    sim::Sim,
};
use serde_json::json;
use std::{path::Path, time::Instant};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn open(path: &Path) -> Sim {
    Sim::open_saved(path, pack(), brain()).unwrap()
}
fn confirm(s: &mut Sim, c: &Command) -> Reply {
    let access = Admission {
        active_world: "demo142",
        actor: c.actor,
        terms: &c.terms,
        operation: c.kind,
        allowed: true,
        available: true,
    };
    s.confirm_payment(&access, c.clone()).unwrap()
}
fn balances(s: &Sim, payer: u32, seller: u32, service: u32) -> [i64; 4] {
    let view = Viewer {
        active_world: "demo142",
        actor: payer,
        allowed: true,
    };
    let wallet = s
        .payment_statement(&view, Account::Resident(payer), None, 100)
        .unwrap()
        .unwrap();
    [
        wallet.spendable_minor,
        s.world.businesses[&seller].cash_minor,
        s.world.businesses[&service].cash_minor,
        wallet.held_minor,
    ]
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    assert!(
        (4..=5).contains(&args.len()),
        "NEW_DB SEED off|pay|capture|cancel [OLD_SYNTHETIC_DB]"
    );
    let path = Path::new(&args[1]);
    let seed: u64 = args[2].parse().unwrap();
    let mode = args[3].as_str();
    assert!(matches!(mode, "off" | "pay" | "capture" | "cancel"));
    assert!(!path.exists(), "Use a new, unused file");
    if let Some(old) = args.get(4) {
        let s = open(Path::new(old));
        assert_eq!(s.world.seed, seed);
        assert_eq!(s.world.now, s.world.start.plus_days(7));
        s.fork(path, None).unwrap();
    } else {
        let mut s = Sim::create(path, pack(), seed, 24, brain()).unwrap();
        s.run_until(s.world.start.plus_days(7)).unwrap();
    }
    let mut s = open(path);
    let start = s.world.start;
    if mode == "off" {
        let timer = Instant::now();
        s.run_until(start.plus_days(37)).unwrap();
        println!(
            "{}",
            json!({"mode":mode,"seed":seed,"digest":format!("{:016x}",s.world.digest()),"events":s.world.journal_revision,"run_us":timer.elapsed().as_micros()})
        );
        return;
    }
    // Fund only the two synthetic founders for the demonstration. Exclude
    // this setup and both start-up costs from the payment measurements.
    let payer = s
        .world
        .residents
        .values()
        .filter(|r| r.alive && r.id != 2)
        .max_by_key(|r| r.cash_minor)
        .unwrap()
        .id;
    let owners = s
        .world
        .alive_ids()
        .into_iter()
        .filter(|id| *id != payer && !s.world.businesses.values().any(|b| b.owner == *id))
        .take(2)
        .collect::<Vec<_>>();
    assert_eq!(owners.len(), 2);
    s.god(
        owners.clone(),
        vec![GodOp::SetCash { uah: 100_000.0 }],
        "synthetic benchmark: two founders",
    )
    .unwrap();
    let mut firms = vec![];
    for (owner, name) in owners.iter().zip(["Workshop", "Settlement"]) {
        firms.push(s.world.next_business_id());
        let start = Primitive::StartBusiness {
            name: name.into(),
            archetype: "consulting".into(),
            pitch: "fictional workshop".into(),
            capital_uah: 50_000.0,
        };
        assert!(
            s.act_now(*owner, "Synthetic opening", vec![start], s.world.now)
                .unwrap()[0]
                .ok
        );
    }
    let (seller, service) = (firms[0], firms[1]);
    let terms = Terms {
        payer: Account::Resident(payer),
        recipient: Account::Business(seller),
        service,
        currency: "UAH".into(),
        amount_minor: 12345,
        fee_minor: 345,
        basis_ref: Basis {
            world_id: "demo142".into(),
            kind: "order".into(),
            id: 1,
            version: 1,
        },
    };
    let balance = |s: &Sim| balances(s, payer, seller, service);
    let before = balance(&s);
    let command = |s: &Sim, kind: Operation, key: &str| Command {
        world_id: "demo142".into(),
        request_id: key.into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        actor: if matches!(kind, Operation::Refund { .. }) {
            owners[0]
        } else {
            payer
        },
        kind,
        terms: terms.clone(),
    };
    let mut excessive = command(&s, Operation::Pay, "not-enough");
    excessive.terms.amount_minor = before[0] + 1;
    assert_eq!(
        confirm(&mut s, &excessive).reason,
        Reason::InsufficientFunds
    );
    let first = command(
        &s,
        if mode == "pay" {
            Operation::Pay
        } else {
            Operation::Hold
        },
        "checkout",
    );
    let quote = Admission {
        active_world: "demo142",
        actor: payer,
        terms: &terms,
        operation: first.kind,
        allowed: true,
        available: true,
    };
    let preview = s.preview_payment(&quote, &first).unwrap();
    assert!(matches!(preview, Preview::Ready { .. }));
    assert_eq!(balance(&s), before);
    let clock = Instant::now();
    let reply = confirm(&mut s, &first);
    let commit_us = clock.elapsed().as_micros();
    assert!(reply.accepted);
    let transaction_id = reply.transaction_id.unwrap();
    let mut trace = vec![json!({"reply":reply,"after":balance(&s)})];
    for _ in 0..10 {
        drop(s);
        s = open(path);
        assert_eq!(confirm(&mut s, &first), reply);
        assert_eq!(s.world.journal_revision, transaction_id);
    }
    if mode != "pay" {
        let action = if mode == "cancel" {
            Operation::Cancel { transaction_id }
        } else {
            Operation::Capture { transaction_id }
        };
        let cmd = command(&s, action, "held");
        let r = confirm(&mut s, &cmd);
        assert!(r.accepted);
        trace.push(json!({"reply":r,"after":balance(&s)}));
    }
    if mode != "cancel" {
        assert_eq!(
            balance(&s),
            [before[0] - 12345, before[1] + 12000, before[2] + 345, 0]
        );
        for target in [6000, 12345] {
            let cmd = command(
                &s,
                Operation::Refund {
                    transaction_id,
                    total_minor: target,
                },
                &format!("refund:{target}"),
            );
            let r = confirm(&mut s, &cmd);
            assert!(r.accepted);
            trace.push(json!({"reply":r,"after":balance(&s)}));
            drop(s);
            s = open(path);
            assert_eq!(confirm(&mut s, &cmd), r);
            assert_eq!(
                balance(&s),
                [
                    before[0] - 12345 + target,
                    before[1] + 12000 - target + target * 345 / 12345,
                    before[2] + 345 - target * 345 / 12345,
                    0
                ]
            );
        }
    }
    assert_eq!(balance(&s), before);
    assert_eq!(confirm(&mut s, &first), reply);
    let timer = Instant::now();
    s.run_until(start.plus_days(37)).unwrap();
    let run_us = timer.elapsed().as_micros();
    let digest = s.world.digest();
    drop(s);
    s = open(path);
    assert_eq!(digest, s.world.digest());
    assert_eq!(confirm(&mut s, &first), reply);
    println!(
        "{}",
        json!({"mode":mode,"seed":seed,"world_id":"demo142","payer":payer,"seller":seller,"service":service,"before":before,"trace":trace,"commit_us":commit_us,"run_us":run_us,"events":s.world.journal_revision,"digest":format!("{digest:016x}")})
    );
}
