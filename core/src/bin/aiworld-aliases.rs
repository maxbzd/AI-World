//! Standalone local operator entry point for opt-in testing on a CLOSED copy.
//! No sockets or external accounts. Do not expose role selection to remote clients.
use aiworld_core::aliases::local::{self,Read};
use anyhow::{Result,ensure};
use clap::{Parser,Subcommand};
use std::{io::{self,Read as _},path::PathBuf};
#[derive(Parser)]
#[command(about="Local fictional club aliases — use a closed COPY of an AI World save")]
struct Cli { #[arg(long)] db:PathBuf, #[command(subcommand)] op:Op }
#[derive(Subcommand)]
enum Op {
    /// Explicit opt-in for a closed local copy before the first modification.
    Init,
    /// Observer metadata only. Its world_id and revision bind local requests.
    Status,
    /// Model projection of the selected fictional resident (trusted local operator).
    Own { #[arg(long)] actor:u32 },
    /// Current audience projection. Membership is checked again on every read.
    Club { #[arg(long)] viewer:u32, #[arg(long)] club:u32 },
    /// Explicit operator intervention. Reads one command envelope from stdin.
    Act { #[arg(long)] actor:u32 }
}
fn main()->Result<()> {
    let c=Cli::parse(); let v=match c.op {
        Op::Init => {local::init(&c.db)?;local::read(&c.db,Read::Operator)?},
        Op::Status => local::read(&c.db,Read::Operator)?,
        Op::Own{actor}=>local::read(&c.db,Read::Model(actor))?,
        Op::Club{viewer,club}=>local::read(&c.db,Read::Club{viewer,club})?,
        Op::Act{actor}=>{
            let mut b=Vec::new();io::stdin().take(4097).read_to_end(&mut b)?;
            ensure!(b.len()<=4096,"command too large");
            serde_json::to_value(local::change(&c.db,actor,serde_json::from_slice(&b)?)?)?
        }
    }; println!("{}",serde_json::to_string(&v)?); Ok(())
}
