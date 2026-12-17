//! Offline operator console. The trusted process selects a save, actor and
//! game at startup. The caller cannot grant itself an identity through JSON.
use aiworld_core::{
    games::{Access, Request},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
};
use anyhow::{Result, ensure};
use clap::Parser;
use std::{io::Read, path::PathBuf, time::UNIX_EPOCH};

#[derive(Parser)]
#[command(about = "AI World · игры · только симуляция. Без --actor открыт публичный просмотр.")]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long)]
    author: u32,
    #[arg(long)]
    work: u32,
    /// Explicit local intervention as this resident (God mode).
    #[arg(long)]
    actor: Option<u32>,
    /// Read a single complete request from stdin, rather than the page.
    #[arg(long)]
    apply: bool,
}

fn main() -> Result<()> {
    let a = Args::parse();
    ensure!(
        std::env::var("AIWORLD_GAMES").as_deref() == Ok("1"),
        "AIWORLD_GAMES is off"
    );
    let path = a.db.canonicalize()?;
    let created = path
        .metadata()?
        .created()?
        .duration_since(UNIX_EPOCH)?
        .as_nanos();
    let mut sim = Sim::open_saved(
        &path,
        Pack::load(&a.pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    // A copied file is another world even if its seed and revision match.
    // This key is for accidental cross-copy isolation, not authentication.
    let key = format!(
        "local-{:016x}",
        fnv1a(format!("{:?}/{created}/{}", path, sim.world.seed).as_bytes())
    );
    let access = if let Some(actor) = a.actor {
        Access::Player {
            world_id: &key,
            actor,
        }
    } else {
        Access::Observe(&key)
    };
    if a.apply {
        let mut buf = vec![];
        std::io::stdin().take(4097).read_to_end(&mut buf)?;
        ensure!(buf.len() <= 4096, "request too large");
        let q: Request = serde_json::from_slice(&buf)?;
        ensure!(q.author == a.author && q.work == a.work, "wrong page");
        println!("{}", sim.game_command(access, q)?);
    } else {
        let mut v = sim.game_page(access, a.author, a.work)?;
        v["actor"] = serde_json::json!(a.actor);
        v["author"] = serde_json::json!(a.author);
        v["work"] = serde_json::json!(a.work);
        println!("{v}");
    }
    Ok(())
}
