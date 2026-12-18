//! Explicit owner CLI; absent from the scheduler and public web.
use aiworld_core::learning::{Op, game};
use clap::{Parser, Subcommand};
use std::path::PathBuf;
#[derive(Parser)]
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
    Status,
    Enable,
    Disable {
        world: String,
    },
    View {
        world: String,
        viewer: u32,
    },
    Act {
        world: String,
        revision: i64,
        minute: i64,
        actor: u32,
        request: String,
        operation: String,
    },
}
fn main() -> anyhow::Result<()> {
    let a = Args::parse();
    let value = match a.cmd {
        Cmd::Status => serde_json::to_value(game::status(&a.db)?)?,
        Cmd::Disable { world } => {
            game::disable(&a.db, &world)?;
            serde_json::Value::Null
        }
        Cmd::Enable => serde_json::to_value(game::enable(&a.db, &a.pack)?)?,
        Cmd::View { world, viewer } => {
            serde_json::to_value(game::view(&a.db, &a.pack, &world, viewer)?)?
        }
        Cmd::Act {
            world,
            revision,
            minute,
            actor,
            request,
            operation,
        } => serde_json::to_value(game::execute(
            &a.db,
            &a.pack,
            &world,
            revision,
            minute,
            actor,
            &request,
            serde_json::from_str::<Op>(&operation)?,
        )?)?,
    };
    println!("{}", value);
    Ok(())
}
