//! Owner tool for a closed experimental copy; no request listener.
use aiworld_core::freelance::{command, view};
use anyhow::{Result, ensure};
use clap::Parser;
use serde_json::json;
use std::{io::Read, path::PathBuf};

#[derive(Parser)]
#[command(about = "Вымышленные заказы AI World. Откройте отдельную копию закрытого мира.")]
struct Cli {
    #[arg(long)]
    db: PathBuf,
    /// Владелец смотрит карточки от имени этого жителя.
    #[arg(long)]
    actor: u32,
    /// Показать до 32 заказов и 32 пакетов с номерами меньше указанного.
    #[arg(long, conflicts_with = "god")]
    before: Option<i64>,
    /// Изменить мир от имени жителя: одна команда JSON со стандартного ввода.
    /// Приёмка, разрешение спора и подтверждение аванса перемещают игровые деньги.
    #[arg(long)]
    god: bool,
}

fn run(cli: Cli) -> Result<serde_json::Value> {
    if !cli.god {
        return view(&cli.db, cli.actor, cli.before);
    }
    ensure!(
        std::env::var("AIWORLD_FREELANCE").as_deref() == Ok("1"),
        "disabled"
    );
    let mut raw = vec![];
    std::io::stdin().take(8193).read_to_end(&mut raw)?;
    ensure!(raw.len() <= 8192, "request_too_large");
    let outcome = command(&cli.db, cli.actor, serde_json::from_slice(&raw)?)?;
    Ok(json!(outcome))
}
fn main() {
    match run(Cli::parse()) {
        Ok(v) => println!("{v}"),
        Err(e) => {
            println!(
                "{}",
                json!({"accepted":false,"reason":e.to_string(),"event_refs":[]})
            );
            std::process::exit(1);
        }
    }
}
