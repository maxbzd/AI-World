//! Explicit, offline owner tool. Never called by the simulator or desktop.
use aiworld_core::{assistant, pack::Pack};
use anyhow::{Context, Result, ensure};
use clap::{Parser, Subcommand};
use serde_json::{Value, json};
use std::{
    io::{self, Read},
    path::PathBuf,
};

#[derive(Parser)]
#[command(
    about = "Симуляция AI World · локальный помощник study-v1. Только для владельца закрытой копии мира. JSON через stdin."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long)]
    actor: u32,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    mode: Mode,
}

#[derive(Subcommand)]
enum Mode {
    /// Просмотр владельца: один Question. Нет чтения от лица жителя.
    Preview,
    /// Вмешательство владельца: один Command. Чтение занимает сеанс досуга.
    God,
}

fn run(args: Args) -> Result<Value> {
    ensure!(
        std::env::var("AIWORLD_ASSISTANT").as_deref() == Ok("1"),
        "Выключено. Для локального опыта: AIWORLD_ASSISTANT=1"
    );
    let mut body = Vec::new();
    io::stdin().take(8193).read_to_end(&mut body)?;
    ensure!(body.len() <= 8192, "Слишком большой запрос");
    let pack = Pack::load(&args.pack)?;
    let result = match args.mode {
        Mode::Preview => {
            let q = serde_json::from_slice(&body).context("Неверный формат вопроса")?;
            serde_json::to_value(assistant::preview(&args.db, &pack, args.actor, &q)?)?
        }
        Mode::God => {
            let c = serde_json::from_slice(&body).context("Неверный формат команды")?;
            serde_json::to_value(assistant::intervene(&args.db, &pack, args.actor, &c)?)?
        }
    };
    Ok(result)
}

fn main() {
    match run(Args::parse()) {
        Ok(v) => println!("{v}"),
        Err(e) => {
            println!("{}", json!({"accepted":false,"reason":e.to_string()}));
            std::process::exit(1);
        }
    }
}
