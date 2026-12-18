//! Offline profiler: use only an already-created, disposable R6 save.
//! Opens real simulation, no replacement state or decisions. JSON lines only.
use aiworld_core::{mind::{Brain,CacheMode}, mock::MockMind, pack::Pack, sim::Sim};
use anyhow::{Result,ensure};
use clap::Parser;
use serde_json::json;
use std::{fs,path::PathBuf,time::Instant};

#[derive(Parser)]
struct Args {
    #[arg(long)] db: PathBuf,
    #[arg(long,default_value="data/world/kyiv-2019")] pack: PathBuf,
    #[arg(long, value_parser=clap::value_parser!(u32).range(1..=31))] days: u32,
    #[arg(long)] seed: u64,
    #[arg(long)] people: u32,
    /// Time to open the save is separate from pack parsing. No system page-cache flush.
    #[arg(long)] measure: bool,
}
fn mem_kib() -> (Option<u64>,Option<u64>) {
    let status=fs::read_to_string("/proc/self/status").unwrap_or_default();
    let field=|key:&str| status.lines().find_map(|l| l.strip_prefix(key)?.split_whitespace().next()?.parse().ok());
    (field("VmRSS:"),field("VmHWM:"))
}
fn main()->Result<()> {
    let a=Args::parse();
    // Only run in a dedicated scratch directory prepared by the Python driver.
    let dir=a.db.parent().ok_or_else(||anyhow::anyhow!("no parent"))?;
    ensure!(a.db.file_name().and_then(|s|s.to_str())==Some("sample.db") &&
        fs::read_to_string(dir.join(".profiling180-disposable")).ok().as_deref()==Some("disposable\n"),
        "refusing an unmarked save; use campaign.py");
    let before=Instant::now();
    let pack=Pack::load(&a.pack)?;
    let pack_us=before.elapsed().as_micros();
    let before=Instant::now();
    let mut sim=Sim::open_saved(&a.db,pack,Brain::new(Box::new(MockMind),CacheMode::Record))?;
    let open_us=before.elapsed().as_micros();
    ensure!(sim.world.seed==a.seed && sim.world.residents.len()>=a.people as usize,"wrong world");
    sim.chunk_days=Some(7);
    sim.prefetch=5;
    if a.measure {sim.profiling180=Some(Box::default());}
    println!("{}",json!({"phase":"open","pack_us":pack_us,"open_us":open_us,
        "now":sim.world.now.0,"pop":sim.world.residents.len(),"rss_peak_kib":mem_kib(),"enabled":sim.skip_empty_prefetch}));
    let initial=sim.world.now;
    for d in 1..=a.days {
        let t=Instant::now(); let stats=sim.run_until(initial.plus_days(d as i64))?;
        let us=t.elapsed().as_micros(); let mem=mem_kib();
        println!("{}",json!({"phase":"day","day":d,"us":us,"rss_peak_kib":mem,"reflections":stats.reflections,
        "actions_ok":stats.actions_ok,"refusals":stats.actions_refused,"events":stats.events,"now":sim.world.now.0}));
    }
    println!("{}",json!({"phase":"final","digest":format!("{:016x}",sim.world.digest()),"prefetch":sim.prefetch_stats(),
        "stages":sim.profiling180.as_deref().map(|c|c.report()),"population":sim.world.residents.len()}));
    Ok(())
}
