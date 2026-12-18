//! Local owner console. Actor comes from the owner, not from a remote client.
use aiworld_core::{
    appstores::{self, Product},
    pack::Pack,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use std::{io::Read, path::PathBuf};
#[derive(Parser)]
#[command(about = "AI World R6 · вымышленные игровые приложения, без реальных установок")]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    cmd: Cmd,
}
#[derive(Subcommand)]
enum Cmd {
    View {
        #[arg(long)]
        owner: u32,
        #[arg(long)]
        work: u32,
        #[arg(long)]
        my: Option<u32>,
    },
    Edition {
        #[arg(long)]
        owner: u32,
        #[arg(long)]
        work: u32,
        #[arg(long)]
        version: u16,
    },
    God {
        #[arg(long)]
        actor: u32,
        #[arg(long)]
        confirm: bool,
    },
}
fn run() -> Result<()> {
    let a = Args::parse();
    ensure!(
        std::env::var("AIWORLD_APPSTORES").as_deref() == Ok("1"),
        "Эксперимент выключен"
    );
    let pack = Pack::load(&a.pack)?;
    let result = match a.cmd {
        Cmd::View { owner, work, my } => {
            appstores::desk::view(&a.db, &pack, Product { owner, work }, my)?
        }
        Cmd::Edition {
            owner,
            work,
            version,
        } => appstores::desk::edition(&a.db, &pack, Product { owner, work }, version)?,
        Cmd::God { actor, confirm } => {
            let mut buf = Vec::new();
            std::io::stdin().take(8193).read_to_end(&mut buf)?;
            ensure!(buf.len() <= 8192, "Слишком большой запрос");
            appstores::desk::act(&a.db, &pack, actor, serde_json::from_slice(&buf)?, confirm)?
        }
    };
    println!("{}", serde_json::to_string(&result)?);
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!(
            "{}",
            serde_json::json!({"accepted":false,"reason":e.to_string()})
        );
        std::process::exit(1)
    }
}
