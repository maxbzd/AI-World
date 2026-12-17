//! This file builds unchanged as a core example at both the base and #125.
//! No fixture patches, balances, clock writes, model services or film shortcuts.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    time::MIN_PER_DAY,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::path::Path;
fn main() -> Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    ensure!(
        args.len() >= 3,
        "cinema125driver create DB SEED | tick DB MINUTES | read DB"
    );
    let path = Path::new(&args[2]);
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let mind = Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = if args[1] == "create" {
        let mut s = Sim::create(path, pack, args[3].parse()?, 16, mind)?;
        let at = s.world.now;
        let makers = s
            .world
            .residents
            .values()
            .filter(|r| r.age(at) >= 18 && r.alive && !r.real)
            .take(2)
            .map(|r| r.id)
            .collect::<Vec<_>>();
        ensure!(makers.len() == 2, "two authors required");
        for id in makers {
            let a = s.act_now(
                id,
                "Снять короткий фильм",
                vec![Primitive::CreateWork {
                    work: "film".into(),
                    title: "Тихое течение".into(),
                }],
                at,
            )?;
            ensure!(a.len() == 1 && a[0].ok, "work refused");
        }
        let mut target = at;
        for _ in 0..8 {
            target = target.next_monthly(1, 0);
        }
        s.run_until(target.plus_minutes(22 * 60))?;
        s
    } else {
        Sim::open_saved(path, pack, mind)?
    };
    if args[1] == "tick" {
        let m: i64 = args[3].parse()?;
        ensure!((1..=35 * 1440).contains(&m), "tick range");
        s.run_until(s.world.now.plus_minutes(m))?;
    }
    let w = &s.world;
    let now = w.now;
    let people = w
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.age(now) >= 18)
        .map(|r| {
            let p = w.paths.get(&r.id);
            let last = p.and_then(|p| p.last_session);
            let available = aiworld_core::life::available(r, now)
                && last.is_none_or(|t| now.0 - t.0 >= MIN_PER_DAY)
                && !p.is_some_and(|p| {
                    p.pending.is_some()
                        || p.booking.as_ref().is_some_and(|b| {
                            b.when < now.plus_minutes(30) && b.when.plus_minutes(90) > now
                        })
                });
            let films = r
                .works
                .iter()
                .filter(|x| x.kind == "film" && x.published.is_some())
                .collect::<Vec<_>>();
            json!({"id":r.id,"available":available,"cash":r.cash_minor,
                   "films":films,"relations":r.relations.len(),"last":last})
        })
        .collect::<Vec<_>>();
    let events = s.store.event_counts()?.iter().map(|x| x.1).sum::<i64>();
    println!(
        "{}",
        json!({"seed":w.seed,"now":now,"next":now.next_monthly(1,0),
        "events":events,"digest":format!("{:016x}",w.digest()),"people":people})
    );
    Ok(())
}
