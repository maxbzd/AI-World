// One deterministic, paused game; real CLI for ordinary transfers, actual store + judge for the rest.
use super::{Temp, brain, pack, prepared, wallets};
use aiworld_core::{
    events::Event,
    model::{Delta, GodOp, Primitive},
    sim::{
        Sim,
        god_confirmation::{Command, Confirmation, Outcome},
        transfer::TransferReceipt,
    },
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::{
    path::Path,
    process::{Command as Cli, Stdio},
};

fn open(db: &Path) -> Sim {
    Sim::open_saved(db, pack(), brain()).unwrap()
}
fn raw(db: &Path) -> Vec<(i64, i64, String, Option<u32>, String, Option<String>)> {
    let c = Connection::open(db).unwrap();
    let mut q = c
        .prepare("SELECT seq,t,kind,subject,payload,ordinary_intent FROM events ORDER BY seq")
        .unwrap();
    q.query_map([], |r| {
        Ok((
            r.get(0)?,
            r.get(1)?,
            r.get(2)?,
            r.get(3)?,
            r.get(4)?,
            r.get(5)?,
        ))
    })
    .unwrap()
    .collect::<rusqlite::Result<_>>()
    .unwrap()
}
fn transfer(db: &Path, scope: &str, key: &str, amount: &str) -> Cli {
    let mut cmd = Cli::new(env!("CARGO_BIN_EXE_aiworld"));
    cmd.arg("transfer")
        .arg("--db")
        .arg(db)
        .arg("--pack")
        .arg(Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
        .args([
            "--scope",
            scope,
            "--intent",
            key,
            "--from",
            "2",
            "--to",
            "1",
            "--amount-minor",
            amount,
        ]);
    cmd
}
fn failed(cmd: &mut Cli, why: &str) {
    let o = cmd.output().unwrap();
    assert!(
        !o.status.success()
            && o.stdout.is_empty()
            && String::from_utf8_lossy(&o.stderr).contains(why),
        "{o:?}"
    );
}
fn state(s: &Sim) -> Value {
    let b = s
        .world
        .businesses
        .get(&1)
        .map(|b| json!([b.owner, b.stakes, b.float_pct, b.open, b.cash_minor]));
    json!({"digest":format!("{:016x}",s.world.digest()),"balances":wallets(s),"alive":s.world.residents[&2].alive,"rights":b})
}
#[test]
fn one_world_committed_or_uncommitted_before_death_and_world_switch() {
    let temp = Temp::new();
    let a = temp.0.join("a.db");
    let b = temp.0.join("b.db");
    let mut s = prepared(&a); // original #218 game purchase + failed non-owner close
    let journal = s.store.load_events().unwrap();
    let buys: Vec<_> = journal
        .iter()
        .filter_map(|(_, event)| {
            if let Event::ActionResolved { id, actions, .. } = event {
                let r = &actions[0];
                if let Primitive::Buy { .. } = r.primitive {
                    Some((*id, r))
                } else {
                    None
                }
            } else {
                None
            }
        })
        .collect();
    assert_eq!(buys.len(), 2);
    for (who, r) in &buys {
        assert!(r.ok);
        let cash: Vec<_> = r
            .effects
            .iter()
            .filter_map(|(i, d)| match d {
                Delta::Cash { amount } => Some((*i, *amount)),
                _ => None,
            })
            .collect();
        let sold: Vec<_> = r
            .effects
            .iter()
            .filter_map(|(_, d)| match d {
                Delta::Sale {
                    business,
                    amount_minor,
                } => Some((*business, *amount_minor)),
                _ => None,
            })
            .collect();
        assert_eq!(cash, [(*who, -12345)]);
        assert_eq!(sold, [(1, 12345)]);
    }
    let pre = wallets(&s);
    let pool = s.world.businesses[&1].cash_minor;
    for expected in [true, false] {
        let op = s
            .act_now(
                1,
                "closure",
                vec![Primitive::CloseBusiness { business: 1 }],
                s.world.now,
            )
            .unwrap();
        assert_eq!(op[0].ok, expected);
    }
    let closed = wallets(&s);
    let payouts = [closed[0] - pre[0], closed[1] - pre[1]];
    assert_eq!(payouts, [1668518, 556172]);
    assert_eq!(payouts.iter().sum::<i64>(), pool);
    assert_eq!(s.world.businesses[&1].cash_minor, 0);
    let (scope, revision) = s.god_revision().unwrap();
    let minute = s.world.now.0;
    let digest = format!("{:016x}", s.world.digest());
    let key = || Confirmation {
        id: "61616161616161616161616161616161".into(),
        scope: scope.clone(),
        revision,
        minute,
        digest: digest.clone(),
    };
    let god = || Command {
        targets: Some(vec![1]),
        ops: vec![GodOp::AddCash { uah: 12.34 }],
        note: "joint fixture".into(),
        wire: 243,
    };
    let before_god = s.world.residents[&1].cash_minor;
    let Outcome::Done(g1) = s.confirm_god(key(), god()).unwrap() else {
        panic!("god confirmation failed")
    };
    let Outcome::Done(g2) = s.confirm_god(key(), god()).unwrap() else {
        panic!("god retry failed")
    };
    assert!(!g1.replayed && g2.replayed && g1.seq == g2.seq);
    assert_eq!(s.world.residents[&1].cash_minor, before_god + 1234);
    drop(s);
    let sc = Sim::transfer_scope(&a, pack(), brain()).unwrap();
    let before_raw = raw(&a);
    let before = wallets(&open(&a));
    // The game process COMMITs, exits, and no client reads stdout.
    let result = transfer(&a, &sc, "lost", "12345")
        .stdout(Stdio::null())
        .status()
        .unwrap();
    assert!(result.success());
    let after_raw = raw(&a);
    assert_eq!(after_raw.len(), before_raw.len() + 1);
    let row = after_raw.last().unwrap();
    let seq = row.0;
    let ev: Value = serde_json::from_str(&row.4).unwrap();
    assert_eq!(row.2, "action_resolved");
    assert_eq!(row.3, Some(2));
    assert!(row.5.as_ref().unwrap().ends_with(":lost"));
    let op = &ev["actions"][0];
    let cash: Vec<_> = op["effects"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|v| v[1]["type"] == "cash")
        .map(|v| (v[0].as_i64().unwrap(), v[1]["amount"].as_i64().unwrap()))
        .collect();
    assert_eq!(cash, [(2, -12345), (1, 12345)]);
    let credited = wallets(&open(&a));
    assert_eq!(credited, [before[0] + 12345, before[1] - 12345]);
    let c = Connection::open(&a).unwrap();
    c.execute_batch("CREATE TRIGGER reject_uncommitted BEFORE UPDATE OF ordinary_intent ON events BEGIN SELECT RAISE(ABORT,'joint243 precommit'); END").unwrap();
    failed(
        &mut transfer(&a, &sc, "never-committed", "12345"),
        "joint243 precommit",
    );
    c.execute_batch("DROP TRIGGER reject_uncommitted").unwrap();
    drop(c);
    assert_eq!(raw(&a), after_raw);
    assert_eq!(wallets(&open(&a)), credited);
    let mut s = open(&a);
    // The real God-mode death command on this synthetic cast; no direct edits to death or balances.
    s.god(vec![2], vec![GodOp::Kill], "joint synthetic death")
        .unwrap();
    assert!(!s.world.residents[&2].alive);
    let death = s.god_revision().unwrap().1;
    drop(s);
    let after_death = state(&open(&a));
    assert_eq!(after_death["alive"], false);
    let a_final = raw(&a);
    assert_eq!(a_final.len(), after_raw.len() + 1);
    let s = Sim::create(&b, pack(), 21821, 4, brain()).unwrap();
    drop(s);
    let other = Sim::transfer_scope(&b, pack(), brain()).unwrap();
    assert_ne!(other, sc);
    let b_state = state(&open(&b));
    let b_rows = raw(&b);
    failed(&mut transfer(&b, &sc, "lost", "12345"), "another world");
    let mut s = open(&b);
    assert!(matches!(
        s.confirm_god(key(), god()).unwrap(),
        Outcome::Stale
    ));
    drop(s);
    assert_eq!(raw(&b), b_rows);
    assert_eq!(state(&open(&b)), b_state);

    let r = transfer(&a, &sc, "lost", "12345").output().unwrap();
    assert!(r.status.success(), "{r:?}");
    let receipt: TransferReceipt = serde_json::from_slice(&r.stdout).unwrap();
    assert_eq!(receipt.event_seq, seq);
    // Compare the actual serialized receipt, not an f32 widened to f64 by to_value.
    assert_eq!(
        serde_json::from_slice::<Value>(&r.stdout).unwrap()["result"],
        *op
    );
    assert_eq!(
        (
            &receipt.command.scope,
            &receipt.command.intent,
            receipt.command.from,
            receipt.command.to,
            receipt.command.amount_minor
        ),
        (&sc, &"lost".into(), 2, 1, 12345)
    );
    failed(&mut transfer(&a, &sc, "lost", "12346"), "intent conflict");
    failed(
        &mut transfer(&a, &sc, "never-committed", "12345"),
        "sender not living",
    );
    let mut s = open(&a);
    let Outcome::Done(g3) = s.confirm_god(key(), god()).unwrap() else {
        panic!("historical god confirmation lost")
    };
    assert!(g3.replayed && g3.seq == g1.seq);
    let err = s
        .act_now(
            2,
            "new attempt",
            vec![Primitive::Transfer {
                to: 1,
                amount_minor: 4,
            }],
            s.world.now,
        )
        .unwrap_err();
    assert!(err.to_string().contains("dead"));
    drop(s);
    assert_eq!(raw(&a), a_final);
    assert_eq!(state(&open(&a)), after_death);
    println!(
        "JOINT243 {}",
        json!({"sale_minor":[-12345,12345],"sales":buys.len(),"close_pool":pool,"payouts":payouts,"god_seq":g1.seq,"ordinary_seq":seq,"death_seq":death,"before_transfer":before,"after_transfer":credited,"post_death":after_death,"rows_before_ordinary":before_raw.len(),"rows_after_ordinary":after_raw.len(),"rows_after_death_and_retries":a_final.len(),"foreign_rows":b_rows.len(),"refund":"not in direct-sale contract"})
    );
}
