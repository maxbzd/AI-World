//! Explicit owner intervention only. Stdin is data, never shell or model input.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    press::{Access, Request},
    rng::fnv1a,
    sim::Sim,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use std::{
    io::{Read, stdin},
    path::{Path, PathBuf},
    time::UNIX_EPOCH,
};

#[derive(Parser)]
#[command(
    name = "aiworld-press",
    about = "AI World · вымышленные издания. Не отправляет сообщения за пределы симуляции."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Явное действие владельца за жителя. Без этого флага видна только публичная выдача.
    #[arg(long)]
    god_as: Option<u32>,
    #[command(subcommand)]
    command: Command,
}
#[derive(Subcommand)]
enum Command {
    /// Публичные материалы или, с --god-as, свой редакционный стол и входящие вопросы.
    Show {
        #[arg(long)]
        days: Option<u8>,
    },
    /// Принять один полный запрос JSON из stdin. Публикация занимает 25 игровых минут.
    Send {
        #[arg(long)]
        confirm: bool,
    },
}

// A copied world, even one with the same seed and revision, has a new host ID.
// Neither the path nor the filesystem timestamp is emitted as a display field.
fn identity(p: &Path) -> Result<String> {
    let path = p.canonicalize()?;
    let birth = path
        .metadata()?
        .created()?
        .duration_since(UNIX_EPOCH)?
        .as_nanos();
    let mut bytes = path.as_os_str().as_encoded_bytes().to_vec();
    bytes.extend(birth.to_le_bytes());
    Ok(format!("r6-{:016x}", fnv1a(&bytes)))
}
fn run() -> Result<()> {
    let args = Args::parse();
    ensure!(
        std::env::var("AIWORLD_PRESS").as_deref() == Ok("1"),
        "Редакции отключены. Включайте AIWORLD_PRESS=1 только на копии мира."
    );
    let world_id = identity(&args.db)?;
    let mut sim = Sim::open_saved(
        &args.db,
        Pack::load(&args.pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let access = Access::Enabled {
        world_id: &world_id,
        actor: args.god_as,
    };
    match args.command {
        Command::Show { days } => println!(
            "{}",
            serde_json::to_string(&sim.press_snapshot(access, days)?)?
        ),
        Command::Send { confirm } => {
            ensure!(
                confirm && args.god_as.is_some(),
                "Требуются --god-as и send --confirm"
            );
            let mut input = Vec::new();
            stdin().take(16385).read_to_end(&mut input)?;
            ensure!(input.len() <= 16384, "request too large");
            let req: Request = serde_json::from_slice(&input)?;
            println!(
                "{}",
                serde_json::to_string(&sim.press_command(access, req)?)?
            );
        }
    }
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!(
            "{}",
            serde_json::json!({"accepted":false,"reason":e.to_string()})
        );
        std::process::exit(2);
    }
}
