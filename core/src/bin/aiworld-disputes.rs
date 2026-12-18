use aiworld_core::{
    disputes::{Host, Request},
    pack::Pack,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use std::path::PathBuf;
#[derive(Parser)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    action: Cmd,
}
#[derive(Subcommand)]
enum Cmd {
    Status,
    View {
        case: i64,
    },
    Purchases {
        actor: u32,
    },
    Submit {
        #[arg(long)]
        god: u32,
        #[arg(long)]
        request: String,
        #[arg(long)]
        confirm: bool,
    },
}
fn main() -> Result<()> {
    let a = Args::parse();
    let h = Host::open(&a.db, &Pack::load(&a.pack)?)?;
    let v = match a.action {
        Cmd::Status => h.status()?,
        Cmd::View { case } => h.view(case)?,
        Cmd::Purchases { actor } => h.purchases(actor)?,
        Cmd::Submit {
            god,
            request,
            confirm,
        } => {
            let r: Request = serde_json::from_str(&request)?;
            ensure!(god == r.actor, "unavailable");
            if confirm {
                h.submit(
                    std::env::var("AIWORLD_DISPUTES").as_deref() == Ok("1"),
                    god,
                    &r,
                )?
            } else {
                serde_json::json!({"preview":true,"validated":false,"intervention":"fictional resident dispute","action":r.action})
            }
        }
    };
    println!("{}", serde_json::to_string(&v)?);
    Ok(())
}
