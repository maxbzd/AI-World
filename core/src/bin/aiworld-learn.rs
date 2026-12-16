//! Explicit local owner intervention on an offline copy. Reading is side-effect free.
use aiworld_core::{
    learn::{FileOwner, Request},
    pack::Pack,
};
use anyhow::{Result, ensure};
use clap::Parser;
use std::path::PathBuf;

#[derive(Parser)]
#[command(
    about = "AI World · игровые курсы на копии остановленного мира. Только вымышленные данные. Без --god-json открывается каталог. Отправка работы занимает 30 мин даже при ошибке; первый зачёт списывает подтверждённую стоимость программы в копейках."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long)]
    actor: u32,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Явное вмешательство владельца. JSON с полным намерением и ожидаемой версией.
    #[arg(long)]
    god_json: Option<String>,
}

fn main() -> Result<()> {
    let a = Args::parse();
    let enabled = std::env::var("AIWORLD_LEARN").as_deref() == Ok("1");
    ensure!(
        enabled,
        "Включите AIWORLD_LEARN=1 только на отдельной копии"
    );
    let owner = FileOwner::open(&a.db, &Pack::load(&a.pack)?, a.actor, enabled)?;
    if let Some(command) = a.god_json {
        ensure!(command.len() <= 4096, "Слишком длинное намерение");
        let request: Request = serde_json::from_str(&command)?;
        let outcome = owner.submit(request)?;
        println!("{}", serde_json::to_string(&outcome)?);
        if !outcome.accepted {
            std::process::exit(2);
        }
    } else {
        println!("{}", serde_json::to_string_pretty(&owner.desk()?)?);
    }
    Ok(())
}
