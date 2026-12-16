//! For the owner of an offline R6 copy only. Never serve this over HTTP.
use aiworld_core::{
    cinema::{Access, Request, Session},
    pack::Pack,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use serde_json::{Value, json};
use std::{io::Read, path::PathBuf};

#[derive(Parser)]
#[command(
    about = "AI World · симуляция кинотеатров на копии остановленного мира. Не настоящие сервисы."
)]
struct Cli {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Режим Бога: явно выбрать вымышленного совершеннолетнего жителя.
    #[arg(long)]
    god: Option<u32>,
    #[command(subcommand)]
    cmd: Cmd,
}
#[derive(Subcommand)]
enum Cmd {
    /// Открытые и анонсированные выпуски. Не создаёт просмотров.
    Catalog,
    /// Личный кабинет, в том числе недосмотренные фильмы. Нужен --god.
    Desk,
    /// Явное вмешательство: одна команда JSON через stdin. Нужен --god.
    Send,
}

fn run() -> Result<Value> {
    let cli = Cli::parse();
    let access = if std::env::var("AIWORLD_CINEMA").as_deref() == Ok("1") {
        cli.god.map_or(Access::Observer, Access::God)
    } else {
        Access::Disabled
    };
    let mut s = Session::open(&cli.db, Pack::load(&cli.pack)?, access)?;
    Ok(match cli.cmd {
        Cmd::Catalog => serde_json::to_value(s.catalog()?)?,
        Cmd::Desk => json!({"simulation":true,"god":s.desk()?}),
        Cmd::Send => {
            let mut data = Vec::new();
            std::io::stdin().lock().take(8193).read_to_end(&mut data)?;
            ensure!(data.len() <= 8192, "request size");
            let req: Request = serde_json::from_slice(&data)?;
            json!({"simulation":true,"god":s.submit(req)?})
        }
    })
}
fn main() {
    match run() {
        Ok(v) => println!("{v}"),
        Err(e) => {
            eprintln!(
                "{}",
                json!({"simulation":true,"accepted":false,"reason":format!("{e:#}")})
            );
            std::process::exit(2);
        }
    }
}
