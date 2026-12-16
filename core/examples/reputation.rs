//! Local terminal client for the owner of a fictional save. No network.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    reputation::{Access, Command},
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use clap::{Parser, Subcommand};
use serde_json::json;
use std::path::PathBuf;

#[derive(Parser)]
#[command(about = "AI World · отзывы в вымышленном мире, только на копии сохранения")]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Отдельный ID активного мира у владельца, не семя и не имя человека.
    #[arg(long)]
    world_id: String,
    #[command(subcommand)]
    mode: Mode,
}
#[derive(Subcommand)]
enum Mode {
    /// Наблюдение: сводка продавца, либо товара у этого продавца.
    View {
        #[arg(long)]
        seller: u32,
        #[arg(long)]
        product: Option<u32>,
    },
    /// Приватные квитанции выбранного жителя в режиме Бога.
    Sales {
        #[arg(long)]
        god: u32,
        #[arg(long)]
        before: Option<i64>,
    },
    /// Сначала покажет вмешательство. Передавать --confirm только для записи.
    Submit {
        #[arg(long)]
        god: u32,
        #[arg(long)]
        command: String,
        #[arg(long)]
        confirm: bool,
    },
}
fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(
        std::env::var("AIWORLD_REPUTATION").as_deref() == Ok("1"),
        "Эксперимент выключен: нужен AIWORLD_REPUTATION=1"
    );
    let mut sim = Sim::open_saved(
        &args.db,
        Pack::load(&args.pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let world_id = &args.world_id;
    let authority = |actor| Access::God { world_id, actor };
    let result = match args.mode {
        Mode::View { seller, product } => json!(
            sim.review_summary(Access::Observe { world_id }, None, seller, product)?
                .context("Сводка недоступна")?
        ),
        Mode::Sales { god, before } => json!(
            sim.review_sales(authority(god), before)?
                .context("Квитанции недоступны")?
        ),
        Mode::Submit {
            god,
            command,
            confirm,
        } => {
            let intent: Command = serde_json::from_str(&command)?;
            ensure!(
                intent.world_id == *world_id && intent.actor == god,
                "Чужая команда"
            );
            if !confirm {
                json!({"preview_only":true,"not_validated":true,"intervention":"Режим Бога: изменение отзыва","command":intent,"cost_minutes":0,"amount_minor":0})
            } else {
                json!(sim.review_command(authority(god), None, intent)?)
            }
        }
    };
    println!(
        "{}",
        serde_json::to_string_pretty(
            &json!({"simulation":true,"world_id":world_id,"revision":sim.world.journal_revision,"minute":sim.world.now.0,"result":result})
        )?
    );
    Ok(())
}
