//! Temporary joint driver. Compile only in the SHA-pinned core assembly.
use aiworld_core::{
    artists, consent167 as c, licensing170 as l,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    payments as p,
    sim::Sim,
    world::World,
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::path::Path;
const HOST: &str = "joint170";
fn sim(db: &Path) -> Result<Sim> {
    Sim::open_saved(
        db,
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}
fn run(db: &Path, actor: u32, input: Value) -> Result<Value> {
    l::local_with_source(
        db,
        Path::new("data/world/kyiv-2019"),
        actor,
        serde_json::from_value(input)?,
        true,
        |w: &World, author, user, src: &l::Source, _right| {
            let link = c::Link {
                world: src.world.clone(),
                id: src.id,
                version: src.version,
                stamp: src.stamp.clone(),
            };
            src.world == HOST
                && w.consent167
                    .resolve(&link, Some(user), w.now.0, c::Surface::Reuse)
                    .is_some_and(|p| p.author == author)
        },
    )
}
fn submit(db: &Path, actor: u32, key: &str, op: Value) -> Result<Value> {
    let d = run(db, actor, json!({"mode":"desk"}))?;
    run(
        db,
        actor,
        json!({"mode":"submit","request":{"world":d["world"],"key":key,"expected":d["revision"],"minute":d["minute"],"op":op}}),
    )
}
fn protect(s: &mut Sim, a: u32, change: c::Change) -> Result<c::Receipt> {
    let rev = s.world.consent167.revision();
    c::command(
        s,
        HOST,
        a,
        c::Command {
            world: HOST.into(),
            request_id: format!("joint-{rev}"),
            expected: rev,
            change,
        },
    )
}
fn pay(db: &Path, actor: u32, terms: &p::Terms, kind: p::Operation, key: &str) -> Result<p::Reply> {
    let mut s = sim(db)?;
    let admission = p::Admission {
        active_world: HOST,
        actor,
        terms,
        operation: kind,
        allowed: true,
        available: true,
    };
    let q = p::Command {
        world_id: HOST.into(),
        request_id: key.into(),
        actor,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        kind,
        terms: terms.clone(),
    };
    let r = s.confirm_payment(&admission, q)?;
    ensure!(r.accepted, "payment refused: {:?}", r.reason);
    Ok(r)
}
fn balances(db: &Path, a: u32, b: u32, t: u32, corp: u32) -> Result<[i64; 4]> {
    let w = sim(db)?.world;
    Ok([
        w.residents[&b].cash_minor,
        w.residents[&a].cash_minor,
        w.residents[&t].cash_minor,
        w.businesses[&corp].cash_minor,
    ])
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(args.len() == 3, "DB fixture-json");
    let db = Path::new(&args[1]);
    let f: Value = serde_json::from_str(&args[2])?;
    let n = |k: &str| f[k].as_u64().unwrap() as u32;
    let (a, b, t, pubco, other) = (
        n("author"),
        n("operator"),
        n("team"),
        n("publisher"),
        n("other_company"),
    );
    let artists = artists::Desk::new(db, true).read()?;
    let catalog = artists.catalog();
    ensure!(!catalog.is_empty(), "no genuine collective release");
    let project = catalog[0]["project"].as_i64().context("no #127 project")?;
    let released = catalog[0]["release"].as_i64().context("no release event")?;
    let mut s = sim(db)?;
    let link = protect(
        &mut s,
        a,
        c::Change::Publish {
            text: "Вымышленная иллюстрация порта".into(),
            policy: c::Policy {
                audience: c::Audience::Readers(vec![b]),
                expires: None,
                reuse: true,
            },
        },
    )?
    .link
    .context("no new protected edition")?;
    drop(s);
    let d = run(db, a, json!({"mode":"init"}))?;
    let now = d["minute"].as_i64().unwrap();
    let svc = json!({"operator":b,"key":"joint-edition"});
    let g = json!({"work":1,"service":svc,"rights":["show","adapt"],"start":now,"end":now+1440,"price_minor":12345,"author_bp":5000,"team":[{"resident":t,"bp":3333}],"publisher":{"account":{"company":pubco},"bp":1667},"source":link});
    // A released #127 arrangement is NOT a similarly numbered solo original and cannot be licensed by borrowing its numeric ID.
    let mut false_kind = g.clone();
    false_kind["work"] = json!(project);
    ensure!(
        submit(
            db,
            a,
            "no-laundering",
            json!({"op":"grant","terms":false_kind})
        )
        .is_err()
    );
    let grant = submit(db, a, "permit", json!({"op":"grant","terms":g}))?["receipt"]["seq"]
        .as_i64()
        .unwrap();
    let view = json!({"mode":"view","world":d["world"],"grant":grant,"service":svc,"right":"show"});
    ensure!(run(db, b, view.clone())?["allowed"] == true);
    let solo = l::local(
        db,
        Path::new("data/world/kyiv-2019"),
        b,
        serde_json::from_value(view.clone())?,
        true,
    )?;
    ensure!(
        solo == json!({"allowed":false}),
        "missing dependency must deny"
    );
    let before = balances(db, a, b, t, pubco)?;
    ensure!(before[0] > 12345);
    let terms = p::Terms {
        basis_ref: p::Basis {
            world_id: HOST.into(),
            kind: "order".into(),
            id: 77,
            version: 1,
        },
        payer: p::Account::Resident(b),
        recipient: p::Account::Business(pubco),
        service: other,
        currency: "UAH".into(),
        amount_minor: before[0] - 12344,
        fee_minor: 0,
    };
    let held = pay(db, b, &terms, p::Operation::Hold, "joint-hold")?
        .transaction_id
        .context("no hold")?;
    ensure!(balances(db, a, b, t, pubco)?[0] == 12344);
    let use1 =
        json!({"op":"use","grant":grant,"service":svc,"right":"show","usage":"one-real-show"});
    ensure!(submit(db, b, "hold-blocks", use1.clone()).is_err());
    pay(
        db,
        b,
        &terms,
        p::Operation::Cancel {
            transaction_id: held,
        },
        "joint-cancel",
    )?;
    ensure!(balances(db, a, b, t, pubco)? == before);
    let sale = submit(db, b, "debit", use1.clone())?["receipt"]["seq"]
        .as_i64()
        .unwrap();
    ensure!(submit(db, b, "new-transport-key", use1).is_err());
    let after = balances(db, a, b, t, pubco)?;
    let delta: Vec<i64> = after.iter().zip(before).map(|(x, y)| x - y).collect();
    ensure!(delta == [-12345, 6172, 4115, 2058]);
    let mut s = sim(db)?;
    protect(
        &mut s,
        a,
        c::Change::Withdraw {
            id: link.id,
            version: link.version,
            stamp: link.stamp.clone(),
        },
    )?;
    drop(s);
    ensure!(run(db, b, view)? == json!({"allowed":false}));
    ensure!(
        submit(
            db,
            b,
            "no-reuse",
            json!({"op":"use","grant":grant,"service":svc,"right":"adapt","usage":"next"})
        )
        .is_err()
    );
    submit(db, b, "refund", json!({"op":"refund","sale":sale}))?;
    ensure!(balances(db, a, b, t, pubco)? == before);
    let final_s = sim(db)?;
    let final_artists = artists::Desk::new(db, true).read()?;
    ensure!(catalog == final_artists.catalog());
    println!(
        "{}",
        json!({"artists_project":project,"artists_release":released,"active_catalog":catalog.len(),"separate_consent":link.id,"hold":held,"blocked_available":12344,"sale":sale,"delta":delta,"final_wallet_restored":true,"final_revision":final_s.world.journal_revision})
    );
    Ok(())
}
