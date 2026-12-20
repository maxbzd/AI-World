//! Offline owner-side verification only. The caller passes a private staged
//! copy, never an original save. No keys, external models or changes of time.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use clap::Parser;
use rusqlite::{Connection, OpenFlags};
use serde_json::json;
use std::path::PathBuf;

#[derive(Parser)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long)]
    pack: PathBuf,
    /// Optional normal dossier read, for opt-in history measurements.
    #[arg(long)]
    resident: Option<u32>,
    #[arg(long, default_value_t = 20)]
    limit: usize,
}
fn main() -> Result<()> {
    let a = Args::parse();
    let sim = Sim::open_saved(
        &a.db,
        Pack::load(&a.pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let c = Connection::open_with_flags(&a.db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut stmt = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = stmt.query([])?;
    let mut count = 0;
    while let Some(r) = rows.next()? {
        let ev: aiworld_core::events::Event = serde_json::from_str(r.get_ref(4)?.as_str()?)?;
        count += 1;
        ensure!(
            r.get::<_, i64>(0)? == count
                && r.get::<_, String>(2)? == ev.kind()
                && r.get::<_, Option<u32>>(3)? == ev.subject(),
            "Wrong envelope at row {count}"
        );
        let _: SimTime = SimTime(r.get(1)?);
    }
    let history = if let Some(id) = a.resident {
        Some(sim.store.dossier_events(id, false, a.limit)?)
    } else {
        None
    };
    // Aggregate only; traces never contain private text unless the owner
    // explicitly requested their local dossier. Archives are never public.
    println!(
        "{}",
        json!({"clock":sim.world.now.0,"seed":sim.world.seed,"events":count,
       "world_digest":format!("{:016x}",sim.world.digest()),"residents":sim.world.residents.len(),
       "wallet_total":sim.world.residents.values().map(|r|i128::from(r.cash_minor)).sum::<i128>().to_string(),
       "calls":sim.store.llm_call_count()?,"history":history})
    );
    Ok(())
}
