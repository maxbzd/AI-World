//! Standalone joint run, only in the temporary copy from joint.py.
use aiworld_core::{
    attention::{Command, Intent},
    hosting::{Action, Principal, Reason, Request, State, Tariff},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, Tier},
    pack::Pack,
    registry::{self as reg, ObjectRef},
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use rusqlite::Connection;
use serde_json::json;
use std::path::Path;
const ID: &str = "joint106";
const BASIC: Action = Action::Rent {
    tariff: Tariff::Start,
    quoted_minor: 1200,
};
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn ask(s: &Sim, site: &ObjectRef, actor: Option<u32>, action: Action) -> Request {
    Request {
        world_id: ID.into(),
        actor,
        site_id: site.id,
        version: site.version.unwrap(),
        action,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        request_id: format!("106:{}", s.world.journal_revision),
    }
}
fn register(s: &mut Sim, action: reg::Action, target: Option<ObjectRef>) -> Result<ObjectRef> {
    let r = reg::Request {
        actor: 1,
        world_id: ID.into(),
        target,
        action,
        request_id: format!("reg106:{}", s.world.journal_revision),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
    };
    let x = s.registry_command(
        reg::Access::Enabled {
            world_id: ID,
            actor: Some(1),
        },
        r,
    )?;
    ensure!(x.accepted, "registry: {x:?}");
    Ok(x.result.unwrap())
}
fn reopen(s: Sim, path: &Path) -> Result<Sim> {
    let digest = s.world.digest();
    drop(s);
    let s = Sim::open_saved(path, pack()?, brain())?;
    ensure!(digest == s.world.digest() && s.world.attention.revision() == s.world.journal_revision);
    Ok(s)
}
fn trial(path: &Path, seed: u64) -> Result<()> {
    let mut s = Sim::create(path, pack()?, seed, 24, brain())?;
    s.god(
        vec![1, 2],
        vec![
            GodOp::SetAge { years: 30 },
            GodOp::SetCash { uah: 200000.0 },
            GodOp::SetJob {
                profession: Some("engineer".into()),
                wage_uah: 25000.0,
            },
        ],
        "№106: подготовка",
    )?;
    let mut setup = 0;
    for actor in [1, 2] {
        for (cat, tier) in [
            ("smartphone", Tier::Budget),
            ("mobile_plan_month", Tier::Standard),
        ] {
            let t = s.world.now;
            let a = s.act_now(
                actor,
                cat,
                vec![Primitive::Buy {
                    category: cat.into(),
                    tier,
                    seller: None,
                }],
                t,
            )?;
            ensure!(a.len() == 1 && a[0].ok, "{cat}: {a:?}");
            setup -= a[0].cash_delta_for(actor);
            s.run_until(t.plus_minutes(a[0].minutes))?;
        }
        let opt = Intent {
            world_id: ID.into(),
            actor,
            expected_revision: s.world.journal_revision,
            request_id: format!("consent:{actor}"),
            expected_minute: s.world.now.0,
            command: Command::Preference {
                willing: true,
                daily_minutes: 15,
            },
        };
        ensure!(s.attend(ID, opt)?.accepted);
    }
    let site = register(
        &mut s,
        reg::Action::CreateSite {
            name: "Кружок".into(),
            app: None,
            business_id: None,
            visibility: reg::Visibility::PublicWithOwner,
        },
        None,
    )?;
    let first = SimTime(460 + 1440 * ((s.world.now.0 + 979) / 1440));
    s.run_until(first)?;
    let owner = Principal::Resident(1);
    let reader = Principal::Resident(2);
    let before = s.world.residents[&1].cash_minor;
    let rent = ask(&s, &site, Some(1), BASIC);
    let paid = s.joint106(ID, owner, &site, rent.clone())?.unwrap();
    ensure!(
        paid.amount_minor == 1200 && paid.cost_minutes == 1 && paid.event_refs.len() == 2,
        "{paid:?}"
    );
    let queued = s
        .joint106(
            ID,
            reader,
            &site,
            ask(&s, &site, Some(2), Action::StartOrder),
        )?
        .unwrap();
    ensure!(queued.cost_minutes == 1);
    let order_id = queued.delivery.unwrap().order_id;
    let surge = s
        .joint106(
            ID,
            Principal::Meter,
            &site,
            ask(&s, &site, None, Action::Demand { requests: 10000 }),
        )?
        .unwrap();
    ensure!(surge.served == 7 && surge.cost_minutes == 0);
    let attempt = Action::Deliver { order_id };
    let full = s
        .joint106(ID, reader, &site, ask(&s, &site, Some(2), attempt))?
        .unwrap();
    ensure!(full.reason == Reason::Overloaded);
    let digest = s.world.digest();
    let occupied = s
        .joint106(
            ID,
            owner,
            &site,
            ask(&s, &site, Some(1), Action::Upgrade { quoted_minor: 2400 }),
        )?
        .unwrap();
    ensure!(
        occupied.reason == Reason::Busy
            && digest == s.world.digest()
            && s.world.residents[&1].cash_minor == before - 1200
    );
    s.run_until(first.plus_minutes(2))?;
    {
        let db = Connection::open(path)?;
        db.execute_batch("CREATE TRIGGER stop BEFORE INSERT ON events WHEN NEW.kind='attention' BEGIN SELECT RAISE(ABORT,'synthetic failure of second row'); END;")?;
        let upgrade = ask(&s, &site, Some(1), Action::Upgrade { quoted_minor: 2397 });
        let pre = s.world.digest();
        ensure!(s.joint106(ID, owner, &site, upgrade).is_err() && s.world.digest() == pre);
        db.execute_batch("DROP TRIGGER stop")?;
    }
    s = reopen(s, path)?;
    let updated = register(
        &mut s,
        reg::Action::Rename {
            name: "Кружок 2".into(),
        },
        Some(site.clone()),
    )?;
    ensure!(s.joint106(ID, owner, &site, rent)?.is_none());
    s.run_until(first.plus_days(1))?;
    let expiry = s
        .joint106(ID, reader, &updated, ask(&s, &updated, Some(2), attempt))?
        .unwrap();
    ensure!(expiry.reason == Reason::Expired);
    s = reopen(s, path)?;
    let old = s.world.residents[&1].cash_minor;
    let renew = ask(&s, &updated, Some(1), BASIC);
    let next = s.joint106(ID, owner, &updated, renew.clone())?.unwrap();
    ensure!(
        next.amount_minor == 1200 && next.cost_minutes == 1,
        "{next:?}"
    );
    s = reopen(s, path)?;
    let receipt = s.joint106(ID, owner, &updated, renew)?.unwrap();
    ensure!(
        receipt.reason == Reason::Replayed
            && receipt.cost_minutes == 0
            && receipt.amount_minor == 0
            && s.world.residents[&1].cash_minor == old - 1200
            && s.world.attention.reserved_today(1, s.world.now) == 1
    );
    let release = s
        .joint106(ID, reader, &updated, ask(&s, &updated, Some(2), attempt))?
        .unwrap();
    ensure!(
        release.delivery.unwrap().state == State::Delivered
            && release.delivery.unwrap().source_version == 1
    );
    s = reopen(s, path)?;
    let closed = register(&mut s, reg::Action::Close, Some(updated.clone()))?;
    ensure!(
        s.joint106(
            ID,
            reader,
            &closed,
            ask(&s, &closed, Some(2), Action::StartOrder)
        )?
        .is_none()
    );
    let s = reopen(s, path)?;
    let events = s.store.load_events()?;
    let n = events.iter().filter(|(_, e)| e.kind() == "hosting").count();
    let slots = events
        .iter()
        .filter(|(_, e)| e.kind() == "attention")
        .count();
    ensure!(n == 5 && slots == 6);
    println!(
        "{}",
        json!({"seed":seed,"world_id":ID,"site_id":site.id,"setup_minor":setup,"start":first.0,
      "lease":paid,"queued":queued,"surge":surge,"busy":occupied,"expired":expiry,"renew":next,
      "replayed":receipt,"delivered":release,"attention_events":slots,"hosting_events":n,
      "revision":s.world.journal_revision,"digest":format!("{:016x}",s.world.digest())})
    );
    Ok(())
}
fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let out = args.next().expect("new output directory");
    std::fs::create_dir(&out)?;
    let mut n = 0;
    for s in args {
        let seed: u64 = s.parse()?;
        trial(&Path::new(&out).join(format!("{seed}.db")), seed)?;
        n += 1;
    }
    ensure!(n > 0);
    Ok(())
}
