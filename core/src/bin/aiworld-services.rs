//! Local owner port, OFF unless explicitly enabled. Never opens an HTTP listener.
use aiworld_core::{
    pack::Pack,
    services::{Owner, Request},
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use std::{io::Read, path::PathBuf};
#[derive(Parser)]
#[command(
    about = "AI World: передача вымышленных объектов; только закрытая копия, режим владельца"
)]
struct Cli {
    #[arg(long)]
    db: PathBuf,
    #[arg(long)]
    actor: u32,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    cmd: Cmd,
}
#[derive(Subcommand)]
enum Cmd {
    History {
        #[arg(long)]
        link: i64,
        #[arg(long)]
        version: u32,
    },
    Desk {
        #[arg(long, default_value_t = 0)]
        after: i64,
    },
    God {
        #[arg(long)]
        confirm: bool,
    },
}
fn run() -> Result<()> {
    let c = Cli::parse();
    let enabled = std::env::var("AIWORLD_SERVICES").as_deref() == Ok("1");
    ensure!(enabled, "Disabled");
    let p = Pack::load(&c.pack)?;
    let owner = Owner::open(&c.db, &p, c.actor, enabled)?;
    match c.cmd {
        Cmd::History { link, version } => println!("{}", owner.history(link, version)?),
        Cmd::Desk { after } => println!("{}", serde_json::to_string(&owner.desk(after)?)?),
        Cmd::God { confirm } => {
            let mut v = Vec::new();
            std::io::stdin().take(8193).read_to_end(&mut v)?;
            ensure!(v.len() <= 8192, "RequestTooLarge");
            let req: Request = serde_json::from_slice(&v)?;
            println!("{}", serde_json::to_string(&owner.submit(req, confirm)?)?);
        }
    }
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
