//! Exactly one synthetic debug world. The driver supplies a fresh directory.
mod evidence;
mod links;
mod native;
mod search;
#[cfg(test)]
mod tests;
use aiworld_core::{
    events::Event,
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    time::{MIN_PER_WEEK as WEEK, SimTime},
};
use anyhow::{Result, ensure};
use search::{Trace, brain, stock};
use serde::Serialize;
use serde_json::{Value, json};
use std::{
    env, fs,
    path::{Path, PathBuf},
    time::Instant,
};

const PACK: u64 = 0x72b2483360f80273;
fn pack() -> Result<Pack> {
    let p =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../data/world/kyiv-2019"))?;
    ensure!(p.hash == PACK && p.start.0 == 0);
    Ok(p)
}

#[derive(Serialize, PartialEq, Debug)]
struct Snapshot {
    week: i64,
    seed: u64,
    last: usize,
    latest_minute: i64,
    log_hash: String,
    digest: String,
}
type Log = Vec<(SimTime, Event)>;
fn snapshot(s: &Sim, week: i64) -> Result<(Snapshot, Log)> {
    let log = s.store.load_events()?;
    let latest = log.iter().map(|(t, _)| t.0).max().unwrap();
    ensure!(
        s.world.now.0 == week * WEEK && latest <= s.world.now.0,
        "unfinished cut {}: {} > {}",
        week,
        latest,
        s.world.now.0
    );
    ensure!(
        s.store.llm_call_count()? == 0,
        "unexpected saved model calls"
    );
    let snapshot = Snapshot {
        week,
        seed: s.world.seed,
        last: log.len(),
        latest_minute: latest,
        log_hash: format!("{:016x}", fnv1a(&serde_json::to_vec(&log)?)),
        digest: format!("{:016x}", s.world.digest()),
    };
    Ok((snapshot, log))
}
fn equal(a: &Log, b: &Log) -> Result<()> {
    ensure!(
        a.len() == b.len(),
        "event counts {} vs {}",
        a.len(),
        b.len()
    );
    for (i, (left, right)) in a.iter().zip(b).enumerate() {
        ensure!(
            left == right && serde_json::to_vec(left)? == serde_json::to_vec(right)?,
            "first divergent event #{}",
            i + 1
        );
    }
    Ok(())
}
fn timed<T>(ms: &mut u128, f: impl FnOnce() -> Result<T>) -> Result<T> {
    let start = Instant::now();
    let r = f()?;
    *ms += start.elapsed().as_micros();
    Ok(r)
}

fn branch(
    db: &Path,
    resume: bool,
    prefix: &Log,
    open: &mut u128,
) -> Result<(Value, Log, search::Audit)> {
    let trace = Trace::default();
    let mut load = || {
        timed(open, || {
            Sim::open_saved(db, pack()?, brain(Some(trace.clone())))
        })
    };
    let mut s = load()?;
    let (start, events) = snapshot(&s, 40)?;
    equal(&events, prefix)?;
    drop(events);
    s.run_until(SimTime(46 * WEEK))?;
    let (mid, events) = snapshot(&s, 46)?;
    if resume {
        drop(s);
        s = load()?;
        let (restored, actual) = snapshot(&s, 46)?;
        equal(&events, &actual)?;
        ensure!(restored == mid);
    }
    drop(events);
    s.run_until(SimTime(51 * WEEK))?;
    let (week51, _) = snapshot(&s, 51)?;
    s.run_until(SimTime(52 * WEEK))?;
    let (end, events) = snapshot(&s, 52)?;
    drop(s);
    let audit = std::sync::Arc::try_unwrap(trace)
        .unwrap()
        .into_inner()
        .unwrap();
    Ok((json!([start, mid, week51, end]), events, audit))
}
fn main() -> Result<()> {
    let mut args = env::args().skip(1);
    let seed: u64 = args.next().expect("debug seed").parse()?;
    ensure!(
        (360001..=360008).contains(&seed),
        "only the eight registered debug worlds"
    );
    let dir = PathBuf::from(args.next().expect("new output folder"));
    ensure!(args.next().is_none());
    fs::create_dir(&dir)?;
    let trace = Trace::default();
    let mut open = 0;
    let mut verify = 0;
    let mut common = Sim::create(
        &dir.join("prefix.db"),
        pack()?,
        seed,
        16,
        brain(Some(trace.clone())),
    )?;
    let (birth, first) = snapshot(&common, 0)?;
    let roster: Vec<_> = first
        .iter()
        .filter(|(_, e)| matches!(e, Event::Born { .. }))
        .collect();
    ensure!(roster.len() == 16);
    let roster_hash = format!("{:016x}", fnv1a(&serde_json::to_vec(&roster)?));
    common.run_until(SimTime(40 * WEEK))?;
    let (prefix, events) = snapshot(&common, 40)?;
    let facts = timed(&mut verify, || {
        evidence::fold(&events, common.world.digest(), true)
    })?;
    let audit = trace.lock().unwrap();
    ensure!(audit.max_slots <= search::CAP);
    fs::write(
        dir.join("local_search.json"),
        serde_json::to_vec(&audit.windows)?,
    )?;
    let mut control = Sim::create(&dir.join("control.db"), pack()?, seed, 16, brain(None))?;
    control.run_until(SimTime(40 * WEEK))?;
    let (passive_off, comparison) = snapshot(&control, 40)?;
    timed(&mut verify, || equal(&events, &comparison))?;
    ensure!(prefix == passive_off);
    drop(comparison);
    drop(control);
    // Restart integrity check only, NOT transmission trials T and T'.
    let path_a = dir.join("integrity-a.db");
    let path_b = dir.join("integrity-b.db");
    common.fork(&path_a, None)?;
    common.fork(&path_b, None)?;
    drop(common);
    let (cuts, a, ca) = branch(&path_a, false, &events, &mut open)?;
    let (cuts_b, b, cb) = branch(&path_b, true, &events, &mut open)?;
    timed(&mut verify, || equal(&a, &b))?;
    ensure!(cuts == cuts_b && ca == cb, "restart mismatch");
    drop((events, a, b));
    let mut original = Sim::create(&dir.join("original.db"), pack()?, seed, 16, stock())?;
    let (birth2, initial) = snapshot(&original, 0)?;
    equal(&first, &initial)?;
    ensure!(birth == birth2);
    original.run_until(SimTime(40 * WEEK))?;
    let (stock40, matched) = snapshot(&original, 40)?;
    let at40 = timed(&mut verify, || {
        evidence::fold(&matched, original.world.digest(), true)
    })?;
    drop(matched);
    original.run_until(SimTime(52 * WEEK))?;
    let (baseline, history) = snapshot(&original, 52)?;
    let reference = timed(&mut verify, || {
        evidence::fold(&history, original.world.digest(), false)
    })?;
    drop(original);
    eprintln!("open_us={open} verify_us={verify}");
    let result = json!({"seed":seed,"pack":format!("{PACK:016x}"),"birth":birth,
        "prefix":prefix,"local":*audit,"facts":facts,
        "integrity_no_sharing":{"cuts":cuts,"calls":ca},
        "roster_hash":roster_hash, "stock40":stock40,"stock40_facts":at40,"stock52":baseline,"stock_facts":reference});
    println!("{}", serde_json::to_string(&result)?);
    Ok(())
}
