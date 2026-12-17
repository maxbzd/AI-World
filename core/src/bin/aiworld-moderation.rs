//! Local owner console, not an HTTP endpoint or remote account system.
use aiworld_core::{
    moderation::{Host, Request, View},
    pack::Pack,
};
use anyhow::{Result, ensure};
use clap::Parser;
use std::{io::Read, path::PathBuf};

#[derive(Parser)]
#[command(
    about = "AI World · Совет клуба. Без --resident: сведения о копии. С --resident: чтение JSON из stdin. Для записи требуется явный режим Бога --intervene."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long)]
    resident: Option<u32>,
    #[arg(long, requires = "resident")]
    intervene: bool,
}
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct ReadQuery {
    world_id: String,
    query: View,
}

fn main() -> Result<()> {
    let args = Args::parse();
    let host = Host::open(
        &args.db,
        &Pack::load(&args.pack)?,
        std::env::var("AIWORLD_MODERATION").as_deref() == Ok("1"),
    )?;
    let result = if let Some(actor) = args.resident {
        let mut data = Vec::new();
        std::io::stdin().take(8193).read_to_end(&mut data)?;
        ensure!(data.len() <= 8192, "request_too_large");
        if args.intervene {
            let r: Request = serde_json::from_slice(&data)?;
            eprintln!(
                "AI World · Режим Бога: действие за вымышленного жителя №{actor} в клубе №{}",
                r.group
            );
            serde_json::to_value(host.execute(actor, &r)?)?
        } else {
            let q: ReadQuery = serde_json::from_slice(&data)?;
            host.read(&q.world_id, actor, q.query)?
        }
    } else {
        host.status()?
    };
    println!("{result}");
    Ok(())
}
