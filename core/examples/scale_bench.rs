//! Temporary, offline Studio worlds for scripts/scale. JSONL; diagnostics go to stderr.
use aiworld_core::{
    casting::CastBrief,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    studio::Founder,
};
use anyhow::{Result, ensure};
use clap::Parser;
use serde::Serialize;
use serde_json::{Value, json};
use std::{
    fs,
    path::PathBuf,
    time::{Duration, Instant},
};

#[derive(Parser)]
struct Args {
    /// Use a fresh disposable path. Never point at a player's save.
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value_t = 22001)]
    seed: u64,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long, default_value_t = 50, value_parser = clap::value_parser!(u32).range(1..=1000))]
    people: u32,
    /// Additional simulated days. Zero captures just the confirmed roster.
    #[arg(long, default_value_t = 7, value_parser = clap::value_parser!(u32).range(0..=365))]
    days: u32,
    /// Measure replay, optionally continuing the temporary world.
    #[arg(long)]
    reopen: bool,
    /// Soft bound on db + WAL + shared memory, checked at most seven days apart.
    #[arg(long, default_value_t = 512, value_parser = clap::value_parser!(u64).range(1..=4096))]
    budget_mib: u64,
}

fn digest(value: impl Serialize) -> Result<String> {
    Ok(format!("{:016x}", fnv1a(&serde_json::to_vec(&value)?)))
}

fn state(sim: &Sim) -> Result<Value> {
    let w = &sim.world;
    let all = || w.residents.values();
    Ok(json!({
        "now": w.now.0, "seed": w.seed, "pack": sim.pack.hash,
        "world": format!("{:016x}", w.digest()),
        "money": digest(all().map(|r| (r.id, r.cash_minor, r.deposit_minor, &r.loans)).collect::<Vec<_>>())?,
        "goals": digest((&w.agendas, all().map(|r| (r.id, r.portrait.as_ref().map(|p| &p.goals))).collect::<Vec<_>>()))?,
        "mortality": digest(all().map(|r| (r.id, r.alive, r.died)).collect::<Vec<_>>())?,
        "population": w.residents.len(), "alive": all().filter(|r| r.alive).count(),
        "portraits": all().filter(|r| r.portrait.is_some()).count(),
        "events": sim.store.event_counts()?.iter().map(|(_, count)| count).sum::<i64>(),
    }))
}

fn peak_kib() -> Option<u64> {
    fs::read_to_string("/proc/self/status")
        .ok()?
        .lines()
        .find_map(|s| {
            s.strip_prefix("VmHWM:")?
                .split_whitespace()
                .next()?
                .parse()
                .ok()
        })
}

fn create(a: &Args, pack: Pack, brain: Brain) -> Result<Sim> {
    let mut sim = Sim::create_studio(&a.db, pack, a.seed, a.people, brain)?;
    sim.store.meta_set("studio", "pending")?;
    for _ in 0..a.people.div_ceil(100) {
        sim.cast_batch(CastBrief::Realistic, Some(100), true, |_, _, _| {})?;
    }
    let w = &sim.world;
    ensure!(
        w.residents.len() == a.people as usize
            && w.residents
                .values()
                .all(|r| r.portrait.as_ref().is_some_and(|p| !p.biography.is_empty())),
        "incomplete cast"
    );
    let people = w
        .residents
        .values()
        .map(|r| Founder::from_resident(r, w.now))
        .collect();
    let revision = format!("{:016x}", w.digest());
    sim.start_cast(people, &revision)?;
    sim.store.meta_set("scale_bench", "1")?;
    Ok(sim)
}

fn main() -> Result<()> {
    let a = Args::parse();
    let bytes = || {
        ["", "-wal", "-shm"]
            .into_iter()
            .map(|suffix| {
                let mut path = a.db.as_os_str().to_owned();
                path.push(suffix);
                fs::metadata(path).map_or(0, |m| m.len())
            })
            .sum::<u64>()
    };
    if a.reopen {
        let db = rusqlite::Connection::open_with_flags(
            &a.db,
            rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
        )?;
        let marker: String =
            db.query_row("SELECT value FROM meta WHERE key='scale_bench'", [], |r| {
                r.get(0)
            })?;
        ensure!(marker == "1", "not a scale fixture");
    }
    let pack = Pack::load(&a.pack)?;
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let before = Instant::now();
    let mut sim = if a.reopen {
        Sim::open(&a.db, pack, brain)?
    } else {
        create(&a, pack, brain)?
    };
    let init_us = before.elapsed().as_micros();
    let mut peak_bytes = bytes();
    println!(
        "{}",
        json!({"phase": if a.reopen {"open"} else {"create"}, "us":init_us, "peak_kib":peak_kib(), "db_bytes":peak_bytes, "state":state(&sim)?})
    );
    sim.chunk_days = Some(7);
    let start = sim.world.now;
    let mut elapsed = Duration::ZERO;
    let mut day = 0;
    while day < a.days {
        ensure!(
            peak_bytes <= a.budget_mib << 20,
            "disk budget exceeded after day {day}"
        );
        let stop = [1, 31, a.days]
            .into_iter()
            .filter(|&x| x > day)
            .min()
            .unwrap();
        day = stop.min(day + 7);
        let before = Instant::now();
        sim.run_until(start.plus_days(day.into()))?;
        elapsed += before.elapsed();
        peak_bytes = peak_bytes.max(bytes());
        if day == stop || peak_bytes > a.budget_mib << 20 {
            println!(
                "{}",
                json!({"phase":"run", "day":day, "us":elapsed.as_micros(), "peak_kib":peak_kib(), "db_bytes":bytes(), "peak_bytes":peak_bytes, "state":state(&sim)?})
            );
        }
    }
    ensure!(
        peak_bytes <= a.budget_mib << 20,
        "disk budget exceeded after day {day}"
    );
    Ok(())
}
