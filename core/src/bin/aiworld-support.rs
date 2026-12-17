//! Trusted local owner of a paused copy. Never a remote authentication scheme.
use aiworld_core::{
    pack::Pack,
    support::{Access, Desk, Request},
};
use anyhow::{Result, ensure};
use clap::Parser;
use std::{io::Read, path::PathBuf};

#[derive(Parser)]
#[command(
    about = "AI World · Patreon и Substack в симуляции. Только локальная копия остановленного мира."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Явный режим Бога: действовать за выбранного вымышленного жителя.
    #[arg(long)]
    player: Option<u32>,
    /// Прочитать одно подтверждённое намерение JSON со stdin.
    #[arg(long, requires = "player", conflicts_with = "channel")]
    execute: bool,
    /// Канал: номер события его создания. Без этого параметра открыть каталог.
    #[arg(long)]
    channel: Option<i64>,
    /// Показать до 32 следующих записей каждой коллекции.
    #[arg(long, default_value_t = 0)]
    after: i64,
}
fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(
        std::env::var("AIWORLD_SUPPORT").as_deref() == Ok("1"),
        "Эксперимент выключен: AIWORLD_SUPPORT=1, только на копии мира"
    );
    let mut desk = Desk::open(
        &args.db,
        &Pack::load(&args.pack)?,
        args.player.map_or(Access::Observer, Access::Player),
    )?;
    if args.execute {
        let mut data = Vec::new();
        std::io::stdin().take(32769).read_to_end(&mut data)?;
        ensure!(data.len() <= 32768, "Слишком большой запрос");
        let r: Request = serde_json::from_slice(&data)?;
        let receipt = desk.send(r)?;
        println!("{}", serde_json::to_string(&receipt)?);
        if !receipt.accepted {
            std::process::exit(2);
        }
    } else {
        println!("{}", desk.view(args.channel, args.after)?);
    }
    Ok(())
}
