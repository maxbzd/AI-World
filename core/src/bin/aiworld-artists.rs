//! Offline, explicit owner intervention; stdin is JSON, never a program.
use aiworld_core::{
    artists::{Desk, Request, Stamp},
    pack::Pack,
    time::SimTime,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use serde_json::{Value, json};
use std::{io::Read, path::PathBuf};

#[derive(Parser)]
#[command(about = "AI World · ансамбли. Только вымышленная игра, без внешних платежей.")]
struct Cli {
    #[arg(long)]
    db: PathBuf,
    /// Локальный режим Бога: полный доступ к своей игровой копии.
    #[arg(long)]
    god: bool,
    #[command(subcommand)]
    command: Command,
}
#[derive(Subcommand)]
enum Command {
    /// Только выпущенные аранжировки, без договоров и сведений о расчёте.
    Catalog,
    /// Условия, статусы и текущая ревизия. Требует --god.
    Inspect,
    /// Получить предполагаемый эффект запроса из stdin. Не записывает.
    Preview,
    /// Подтвердить точный запрос из stdin. Повтор с тем же ключом идемпотентен.
    Apply,
    /// Запустить обычный MockMind до указанной минуты. Из stdin читается stamp.
    Advance {
        #[arg(long)]
        to: i64,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
    },
}
fn input<T: serde::de::DeserializeOwned>() -> Result<T> {
    let mut bytes = Vec::new();
    std::io::stdin().take(8193).read_to_end(&mut bytes)?;
    ensure!(bytes.len() <= 8192, "RequestTooLarge");
    Ok(serde_json::from_slice(&bytes)?)
}
fn run(cli: Cli) -> Result<Value> {
    let desk = Desk::new(
        cli.db,
        std::env::var("AIWORLD_ARTISTS").as_deref() == Ok("1"),
    );
    if matches!(cli.command, Command::Catalog) {
        return Ok(json!({"releases":desk.read()?.catalog()}));
    }
    ensure!(cli.god, "OwnerConfirmationRequired");
    match cli.command {
        Command::Catalog => unreachable!(),
        Command::Inspect => Ok(desk.read()?.owner_view()),
        Command::Preview | Command::Apply => {
            desk.submit(input::<Request>()?, matches!(cli.command, Command::Apply))
        }
        Command::Advance { to, pack } => {
            let stamp = input::<Stamp>()?;
            desk.advance(&stamp, SimTime(to), Pack::load(&pack)?)?;
            Ok(json!({"status":"advanced","minute":to}))
        }
    }
}
fn main() {
    match run(Cli::parse()) {
        Ok(response) => println!("{response}"),
        Err(err) => {
            eprintln!(
                "{}",
                json!({"accepted":false,"reason":err.to_string(),"cost_minutes":0,"amount_minor":0,"event_refs":[],"revision":null})
            );
            std::process::exit(2)
        }
    }
}
