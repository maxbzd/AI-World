// Designated synthetic path, never an automatic resident policy.
use aiworld_core::{
    hosting::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{path::Path, time::Instant};

#[cfg(test)]
#[path = "tests.rs"]
mod tests;

const WORLD: &str = "hosting106";
const A: u64 = 910;
const B: u64 = 911;
const OWNER: u32 = 1;
const BUYER: u32 = 2;
const BASIC: Action = Action::Rent {
    tariff: Tariff::Start,
    quoted_minor: 1200,
};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn reopen(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, brain())
}
fn create(path: &Path, seed: u64) -> Result<Sim> {
    let mut s = Sim::create(path, pack()?, seed, 24, brain())?;
    s.god(
        vec![1, 2, 3],
        vec![GodOp::SetAge { years: 32 }, GodOp::SetCash { uah: 20000.0 }],
        "№106: контроль возраста и кошелька",
    )?;
    Ok(s)
}
fn auth(s: &Sim, site: u64, actor: Option<u32>) -> Grant<'static> {
    Grant {
        world_id: WORLD,
        principal: actor.map_or(Principal::Meter, Principal::Resident),
        revision: s.world.journal_revision,
        minute: s.world.now.0,
        site_id: site,
        owner_id: OWNER,
        version: 1,
    }
}
fn ask(s: &Sim, site: u64, actor: Option<u32>, action: Action) -> Request {
    Request {
        world_id: WORLD.into(),
        request_id: format!("site:{site}:{}", s.world.journal_revision),
        actor,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        site_id: site,
        version: 1,
        action,
    }
}
fn perform(s: &mut Sim, r: Request) -> Result<Outcome> {
    let g = auth(s, r.site_id, r.actor);
    let cash = s.world.residents[&OWNER].cash_minor;
    let before = s.world.digest();
    let out = s.host_site(Access::Authorized(g), r)?;
    ensure!(s.world.residents[&OWNER].cash_minor == cash - out.amount_minor);
    if !out.accepted || out.reason == Reason::Replayed {
        ensure!(before == s.world.digest() && out.amount_minor == 0 && out.served == 0);
    }
    Ok(out)
}
fn send(s: &mut Sim, site: u64, actor: Option<u32>, action: Action) -> Result<Outcome> {
    let r = ask(s, site, actor, action);
    perform(s, r)
}
fn view(s: &Sim, site: u64, actor: u32, order: Option<i64>) -> Result<View> {
    Ok(
        s.hosting_view(Access::Authorized(auth(s, site, Some(actor))), order)?
            .unwrap(),
    )
}

fn checked_restart(s: Sim, path: &Path) -> Result<Sim> {
    let before = (s.world.digest(), s.world.journal_revision, s.world.now);
    drop(s);
    let s = reopen(path)?;
    ensure!(before == (s.world.digest(), s.world.journal_revision, s.world.now));
    Ok(s)
}

// Start and Boost share the same moments, background load and order.
fn trial(path: &Path, seed: u64, boost: bool, trace: bool) -> Result<(u64, u32, i64)> {
    let mut s = create(path, seed)?;
    let timer = Instant::now();
    s.run_until(SimTime(480))?;
    let initial = s.world.residents[&OWNER].cash_minor;
    let rent = ask(&s, A, Some(OWNER), BASIC);
    let paid = perform(&mut s, rent.clone())?;
    ensure!(paid.amount_minor == 1200);
    ensure!(send(&mut s, B, Some(OWNER), BASIC)?.accepted);
    let queued = send(&mut s, A, Some(BUYER), Action::StartOrder)?;
    let order_id = queued.delivery.unwrap().order_id;
    let burst = send(&mut s, A, None, Action::Demand { requests: 1000 })?;
    ensure!(burst.reason == Reason::Partial && burst.served == 7);
    let outage = send(&mut s, A, Some(BUYER), Action::Deliver { order_id })?;
    ensure!(outage.reason == Reason::Overloaded);
    let other = send(&mut s, B, None, Action::Demand { requests: 1 })?;
    ensure!(other.served == 1);
    let mut charges = 2400;
    let mut served = burst.served;
    if boost {
        let upgraded = send(
            &mut s,
            A,
            Some(OWNER),
            Action::Upgrade { quoted_minor: 2400 },
        )?;
        ensure!(upgraded.amount_minor == 2400);
        charges += upgraded.amount_minor;
    }
    let more = send(&mut s, A, None, Action::Demand { requests: 50 })?;
    ensure!(more.served == if boost { 24 } else { 0 });
    served += more.served;
    ensure!(initial - s.world.residents[&OWNER].cash_minor == charges);
    s.run_until(SimTime(490))?;
    let recovered = send(&mut s, A, None, Action::Demand { requests: 10 })?;
    ensure!(recovered.served == if boost { 10 } else { 8 });
    served += recovered.served;
    s.run_until(SimTime(1920))?;
    let expired = send(&mut s, A, Some(BUYER), Action::Deliver { order_id })?;
    ensure!(expired.reason == Reason::Expired);
    s = checked_restart(s, path)?;
    ensure!(view(&s, A, BUYER, Some(order_id))?.order == queued.delivery);
    let pending = s
        .hosting_inbox(Access::Authorized(auth(&s, A, Some(BUYER))), 0)?
        .unwrap();
    ensure!(pending.as_slice() == [queued.delivery.unwrap()]);
    let first_retry = perform(&mut s, rent)?;
    ensure!(first_retry.reason == Reason::Replayed && first_retry.event_refs == paid.event_refs);
    ensure!(view(&s, A, OWNER, None)?.availability == Availability::Expired);
    let renew = ask(&s, A, Some(OWNER), BASIC);
    let renewed = perform(&mut s, renew.clone())?;
    ensure!(renewed.amount_minor == 1200);
    charges += renewed.amount_minor;
    s = checked_restart(s, path)?;
    let retry = perform(&mut s, renew)?;
    ensure!(retry.reason == Reason::Replayed && retry.event_refs == renewed.event_refs);
    s.run_until(SimTime(1925))?;
    let delivery = ask(&s, A, Some(BUYER), Action::Deliver { order_id });
    let sent = perform(&mut s, delivery.clone())?;
    ensure!(sent.delivery.unwrap().state == State::Delivered && sent.amount_minor == 0);
    s = checked_restart(s, path)?;
    ensure!(perform(&mut s, delivery)?.reason == Reason::Replayed);
    ensure!(send(&mut s, A, Some(BUYER), Action::Deliver { order_id })?.reason == Reason::Conflict);
    ensure!(view(&s, A, OWNER, Some(order_id))?.order == sent.delivery);
    s.run_until(SimTime(4320))?;
    s = checked_restart(s, path)?;
    ensure!(view(&s, A, BUYER, Some(order_id))?.order == sent.delivery);
    let elapsed = timer.elapsed().as_micros();
    let events = s.store.load_events()?;
    let n = events.iter().filter(|(_, e)| e.kind() == "hosting").count();
    let digest = s.world.digest();
    if trace {
        for (index, (at, event)) in events
            .iter()
            .enumerate()
            .filter(|(_, (_, e))| e.kind() == "hosting")
        {
            println!(
                "{}",
                json!({"seed":seed,"world_id":WORLD,"seq":index+1,"at":at.0,"record":event})
            );
        }
        println!(
            "{}",
            json!({"seed":seed,"overload":outage,"neighbour":other,"expired":expired,"renew_retry":retry,
            "start_cash_minor":initial,"after_lease_and_optional_upgrade":initial-(charges-1200),
            "effect":view(&s,A,OWNER,Some(order_id))?})
        );
    }
    println!(
        "{}",
        json!({"seed":seed,"boost":boost,"meter_served":served,"charges_minor":charges,"events":events.len(),
        "hosting":n,"delivery_seq":sent.event_refs[0],"reopens":4,"cash_minor":s.world.residents[&OWNER].cash_minor,
        "digest":format!("{digest:016x}"),"elapsed_us":elapsed})
    );
    Ok((digest, served, charges))
}
pub fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let dir = args.next().expect("new output directory");
    if dir == "--legacy" {
        return legacy(args);
    }
    std::fs::create_dir(&dir)?;
    let mut count = 0;
    for seed in args {
        let seed = seed.parse()?;
        let file = |label: &str| Path::new(&dir).join(format!("{seed}-{label}.db"));
        let a = trial(&file("a"), seed, false, seed == 106001)?;
        ensure!(trial(&file("repeat"), seed, false, false)? == a);
        let b = trial(&file("plus"), seed, true, false)?;
        ensure!(b.1 > a.1 && b.2 > a.2);
        count += 1;
    }
    ensure!(count > 0, "provide at least one seed");
    Ok(())
}
// Check only the copy of a synthetic baseline generated by verify.py.
fn legacy(mut args: impl Iterator<Item = String>) -> Result<()> {
    use std::fs::{File, OpenOptions};
    let source = args.next().expect("synthetic profile");
    let copy = args.next().expect("new path");
    let seed = args.next().expect("seed").parse::<u64>()?;
    let expected = args.next().expect("digest");
    let mut writer = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&copy)?;
    std::io::copy(&mut File::open(source)?, &mut writer)?;
    drop(writer);
    let mut s = reopen(Path::new(&copy))?;
    ensure!(
        s.world.seed == seed
            && s.world.residents.len() == 24
            && s.world.now.0 == 4320
            && format!("{:016x}", s.world.digest()) == expected
    );
    ensure!(s.hosting_view(Access::Disabled, None)?.is_none());
    let r = ask(&s, A, Some(OWNER), BASIC);
    let unchanged = s.world.digest();
    ensure!(
        s.host_site(Access::Disabled, r)?.reason == Reason::Disabled
            && s.world.digest() == unchanged
    );
    let owner = s
        .world
        .residents
        .values()
        .find(|r| r.alive && r.age(s.world.now) >= 18 && r.cash_minor >= 1200)
        .unwrap()
        .id;
    let req = ask(&s, A, Some(owner), BASIC);
    let g = Grant {
        owner_id: owner,
        ..auth(&s, A, Some(owner))
    };
    let before = s.world.residents[&owner].cash_minor;
    ensure!(
        s.host_site(Access::Authorized(g), req.clone())?
            .amount_minor
            == 1200
    );
    let mut s = checked_restart(s, Path::new(&copy))?;
    let g = Grant {
        revision: s.world.journal_revision,
        ..g
    };
    ensure!(s.host_site(Access::Authorized(g), req)?.reason == Reason::Replayed);
    ensure!(s.world.residents[&owner].cash_minor == before - 1200);
    println!("legacy-ok");
    Ok(())
}
