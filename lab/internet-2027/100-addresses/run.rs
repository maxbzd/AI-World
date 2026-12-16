//! Scripted actions on real restored worlds. No fixture in the resolver.
use aiworld_core::{
    addresses::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{path::Path, time::Instant};

#[cfg(test)]
#[path = "tests.rs"]
mod tests;

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, brain())
}
fn access(scope: &str, actor: u32) -> Access<'_> {
    Access::Enabled {
        world_id: scope,
        actor: Some(actor),
    }
}
fn reader(scope: &str) -> Access<'_> {
    Access::Enabled {
        world_id: scope,
        actor: None,
    }
}
fn post(scope: &str, id: u32) -> ObjectRef {
    ObjectRef {
        world_id: scope.into(),
        kind: Kind::Post,
        id: id.into(),
        version: 1,
        site_id: None,
    }
}
fn register(days: u16) -> Action {
    Action::Register {
        days,
        amount_minor: i64::from(days) * 100,
    }
}
fn bind(scope: &str, id: u32) -> Action {
    Action::Bind {
        page: post(scope, id),
    }
}
fn redirect(to: &str) -> Action {
    Action::Redirect { to: to.into() }
}
fn request(s: &Sim, scope: &str, actor: u32, target: &str, action: Action) -> Request {
    Request {
        world_id: scope.into(),
        request_id: format!("cmd:{}:{actor}", s.world.journal_revision),
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        actor,
        target: target.into(),
        action,
    }
}
fn submit(s: &mut Sim, r: Request) -> Result<Outcome> {
    let a = access(&r.world_id, r.actor);
    s.address_command(a, r.clone())
}
fn apply(
    s: &mut Sim,
    scope: &str,
    actor: u32,
    target: &str,
    action: Action,
    why: Reason,
) -> Result<i64> {
    let r = request(s, scope, actor, target, action);
    let old = s.world.journal_revision;
    let out = submit(s, r)?;
    let ok = why == Reason::Applied;
    ensure!(
        out.accepted == ok && out.reason == why && out.cost_minutes == 0,
        "{target} expected {why:?} got {out:?}"
    );
    ensure!(out.revision == s.world.journal_revision && out.revision == old + i64::from(ok));
    ensure!(if ok {
        out.event_ids == [old + 1]
    } else {
        out.event_ids.is_empty() && out.amount_minor == 0
    });
    Ok(out.revision)
}
fn lookup(s: &Sim, scope: &str, name: &str) -> Result<Resolution> {
    s.read_addresses(reader(scope), |d| d.lookup(name, None))
}
fn link(s: &Sim, scope: &str, name: &str) -> Result<Link> {
    let Resolution::Open { link } = lookup(s, scope, name)? else {
        anyhow::bail!("not open: {name}")
    };
    Ok(link)
}
fn follow(s: &Sim, scope: &str, l: &Link) -> Result<Resolution> {
    s.read_addresses(reader(scope), |d| d.follow(l))
}
fn restart(path: &Path, s: Sim) -> Result<Sim> {
    let old = (s.world.digest(), s.world.journal_revision, s.world.now);
    drop(s);
    let s = open(path)?;
    ensure!(
        (s.world.digest(), s.world.journal_revision, s.world.now) == old,
        "replay mismatch"
    );
    Ok(s)
}

fn compare(s: &Sim, scope: &str, before: &Link, now: &Link) -> Result<[u8; 3]> {
    ensure!(before.address == now.address && before.destination != now.destination);
    let name_only = before.address == now.address;
    let lease_only = name_only && before.hops[0].domain_id == now.hops[0].domain_id;
    let status = follow(s, scope, before)?;
    ensure!(status == Resolution::Archived);
    ensure!(follow(s, scope, now)? == (Resolution::Open { link: now.clone() }));
    Ok([
        name_only as u8,
        lease_only as u8,
        matches!(status, Resolution::Open { .. }) as u8,
    ])
}

pub fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let input = args.next().expect("old profile directory");
    let output = args.next().expect("new directory");
    let out = Path::new(&output);
    std::fs::create_dir(out)?;
    let old = open(&Path::new(&input).join("a.db"))?;
    let seed = old.world.seed;
    let scope = &format!("address-{seed}");
    let order = if seed % 2 == 0 {
        ["a", "b", "bb", "aa"]
    } else {
        ["b", "a", "aa", "bb"]
    };
    for name in order {
        let path = out.join(format!("{name}.db"));
        old.fork(&path, None)?;
        let mut s = open(&path)?;
        ensure!(s.world.digest() == old.world.digest());
        let owner = s.world.posts[0].author;
        let buyer = s.world.posts[1].author;
        let initial = s.world.journal_revision;
        let update = s.world.next_post_id();
        let posts = s.act_now(
            owner,
            "Кружок",
            vec![Primitive::Post {
                text: "Кружок".into(),
                topic: "встреча".into(),
            }],
            s.world.now,
        )?;
        ensure!(posts.len() == 1 && posts[0].ok && s.world.next_post_id() == update + 1);
        let enabled = name.starts_with('b');
        let mut trace = serde_json::Value::Null;
        let mut rebind = None;
        let mut phases = vec![];
        let mut route_us = 0;
        if enabled {
            let t = Instant::now();
            let cash = s.world.residents[&owner].cash_minor;
            let seq = apply(
                &mut s,
                scope,
                owner,
                "Circle.SIM",
                register(1),
                Reason::Applied,
            )?;
            apply(
                &mut s,
                scope,
                buyer,
                "CIRCLE.sim/",
                register(1),
                Reason::Conflict,
            )?;
            ensure!(lookup(&s, scope, "circle.sim")? == Resolution::NoPage);
            apply(
                &mut s,
                scope,
                owner,
                "circle.sim",
                bind(scope, 1),
                Reason::Applied,
            )?;
            let before = link(&s, scope, "circle.sim")?;
            apply(
                &mut s,
                scope,
                owner,
                "circle.sim",
                bind(scope, update),
                Reason::Applied,
            )?;
            let revised = link(&s, scope, "circle.sim/")?;
            rebind = Some(compare(&s, scope, &before, &revised)?);
            apply(
                &mut s,
                scope,
                owner,
                "door.sim",
                register(2),
                Reason::Applied,
            )?;
            apply(
                &mut s,
                scope,
                owner,
                "door.sim/go",
                redirect("circle.sim"),
                Reason::Applied,
            )?;
            apply(
                &mut s,
                scope,
                owner,
                "circle.sim",
                redirect("door.sim/go"),
                Reason::Cycle,
            )?;
            let alias = link(&s, scope, "door.sim/go")?;
            ensure!(alias.hops.len() == 2 && alias.destination == revised.destination);
            ensure!(s.world.residents[&owner].cash_minor == cash - 300);
            s = restart(&path, s)?;
            ensure!(link(&s, scope, "door.sim/go")? == alias);
            let roundtrip: Link = serde_json::from_slice(&serde_json::to_vec(&revised)?)?;
            ensure!(
                follow(&s, scope, &roundtrip)?
                    == (Resolution::Open {
                        link: revised.clone()
                    })
            );
            phases.push((revised, alias));
            trace =
                json!({"register":seq,"owner_before":cash,"owner_after":cash-300,"before":before});
            route_us += t.elapsed().as_micros();
        } else {
            let r = request(&s, scope, owner, "circle.sim", register(1));
            ensure!(s.address_command(Access::Disabled, r)?.reason == Reason::Disabled);
            s = restart(&path, s)?;
        }
        let t = Instant::now();
        s.run_until(s.world.now.plus_days(1))?;
        let first_us = t.elapsed().as_micros();
        let mut reclaim = None;
        let mut last = None;
        if enabled {
            let t = Instant::now();
            let (revised, alias) = phases.pop().unwrap();
            ensure!(lookup(&s, scope, "circle.sim")? == Resolution::Expired);
            apply(
                &mut s,
                scope,
                owner,
                "circle.sim",
                Action::Renew {
                    days: 1,
                    amount_minor: 100,
                },
                Reason::Unavailable,
            )?;
            let cash = s.world.residents[&buyer].cash_minor;
            let r = request(&s, scope, buyer, "circle.sim", register(1));
            let result = submit(&mut s, r.clone())?;
            ensure!(result.reason == Reason::Applied && result.amount_minor == 100);
            s = restart(&path, s)?;
            let duplicate = submit(&mut s, r)?;
            ensure!(
                duplicate.reason == Reason::Replayed && duplicate.event_ids == result.event_ids
            );
            ensure!(s.world.residents[&buyer].cash_minor == cash - 100);
            ensure!(lookup(&s, scope, "circle.sim")? == Resolution::NoPage);
            apply(
                &mut s,
                scope,
                owner,
                "circle.sim",
                bind(scope, 1),
                Reason::Unavailable,
            )?;
            apply(
                &mut s,
                scope,
                buyer,
                "circle.sim",
                bind(scope, 2),
                Reason::Applied,
            )?;
            let current = link(&s, scope, "circle.sim")?;
            reclaim = Some(compare(&s, scope, &revised, &current)?);
            ensure!(
                lookup(&s, scope, "door.sim/go")? == Resolution::Archived
                    && follow(&s, scope, &alias)? == Resolution::Archived
            );
            s = restart(&path, s)?;
            ensure!(
                follow(&s, scope, &revised)? == Resolution::Archived
                    && link(&s, scope, "circle.sim")? == current
            );
            trace["after"] = json!({"old":revised,"new":current,"buyer_before":cash,"buyer_after":cash-100,"retry_seq":duplicate.event_ids[0]});
            last = Some(current);
            route_us += t.elapsed().as_micros();
        } else {
            s = restart(&path, s)?;
            s = restart(&path, s)?;
        }
        let t = Instant::now();
        s.run_until(s.world.now.plus_days(6))?;
        let step_us = first_us + t.elapsed().as_micros();
        let s = restart(&path, s)?;
        if let Some(pin) = last {
            ensure!(follow(&s, scope, &pin)? == Resolution::Archived);
        }
        let rss = std::fs::read_to_string("/proc/self/status")
            .ok()
            .and_then(|status| {
                status
                    .lines()
                    .find(|l| l.starts_with("VmHWM:"))
                    .and_then(|l| l.split_whitespace().nth(1)?.parse::<u64>().ok())
            });
        println!(
            "{}",
            json!({"seed":seed,"variant":name,"world":scope,"initial_seq":initial,"owner":owner,"buyer":buyer,
            "step_us":step_us,"route_us":route_us,"peak_kib":rss,"false_rebind":rebind,"false_reclaim":reclaim,
            "trace":trace,"rev":s.world.journal_revision,"digest":format!("{:016x}",s.world.digest())})
        );
    }
    Ok(())
}
