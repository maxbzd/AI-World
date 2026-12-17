//! Local owner CLI. Read the quote before submitting another intention.
//! No external service or model input is used.
use aiworld_core::{
    food::{Access, Request},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use std::{
    io::{self, Read},
    path::PathBuf,
};

#[derive(Parser)]
#[command(about = "AI World · вымышленная кухня · режим Бога на копии мира")]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long)]
    world_id: String,
    #[arg(long)]
    actor: u32,
    /// Разрешить локальное вмешательство владельца
    #[arg(long)]
    god: bool,
    #[command(subcommand)]
    op: Op,
}
#[derive(Subcommand)]
enum Op {
    /// Состояние героя и меню без заказа
    Menu,
    /// Одна подтверждённая команда JSON из stdin
    Apply,
    /// Прокрутить весь мир R6 (mock), максимум один день
    Advance { minutes: i64 },
}
fn main() -> Result<()> {
    let a = Args::parse();
    ensure!(a.god, "Только с явным --god на копии мира");
    let access = Access::God {
        world_id: &a.world_id,
        actor: a.actor,
    };
    let mut sim = Sim::open_saved(
        &a.db,
        Pack::load(&a.pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    match a.op {
        Op::Apply => {
            let mut bytes = vec![];
            io::stdin().take(4097).read_to_end(&mut bytes)?;
            ensure!(bytes.len() <= 4096, "Слишком длинный запрос");
            let q: Request = serde_json::from_slice(&bytes)?;
            let reply = sim.food_command(access, q)?;
            println!("{}", serde_json::to_string(&reply)?);
            ensure!(reply.accepted, "Команда отклонена");
        }
        Op::Menu => println!("{}", sim.food_menu(access)?),
        Op::Advance { minutes } => {
            ensure!((1..=1440).contains(&minutes), "От 1 до 1440 минут");
            sim.food_menu(access)?;
            sim.run_until(sim.world.now.plus_minutes(minutes))?;
            println!("{}", serde_json::json!({"now_minute":sim.world.now.0}));
        }
    }
    Ok(())
}
