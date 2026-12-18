use aiworld_core::{
    appstores::{Request, desk::growth151 as port},
    growth::Mode,
    pack::Pack,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand, ValueEnum};
use std::{io::Read, path::PathBuf};
#[derive(ValueEnum, Clone, Copy)]
enum Policy {
    Audience,
    Balanced,
}
impl From<Policy> for Mode {
    fn from(p: Policy) -> Mode {
        match p {
            Policy::Audience => Mode::Audience,
            Policy::Balanced => Mode::Balanced,
        }
    }
}
#[derive(Parser)]
#[command(about = "AI World: локальный эксперимент, только вымышленные приложения")]
struct Cli {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    cmd: Cmd,
}
#[derive(Subcommand)]
enum Cmd {
    Summary,
    Window {
        #[arg(long)]
        world_id: String,
        #[arg(long)]
        snapshot: String,
        #[arg(long)]
        at: i64,
        #[arg(long, default_value_t = 0)]
        max_minor: i64,
        #[arg(long, value_enum, default_value = "balanced")]
        policy: Policy,
        #[arg(long)]
        confirm: bool,
    },
    Plan {
        #[arg(long)]
        actor: u32,
        #[arg(long, default_value_t = 0)]
        max_minor: i64,
        #[arg(long, value_enum, default_value = "balanced")]
        policy: Policy,
    },
    Apply {
        #[arg(long)]
        actor: u32,
        #[arg(long, default_value_t = 0)]
        max_minor: i64,
        #[arg(long, value_enum, default_value = "balanced")]
        policy: Policy,
        #[arg(long)]
        confirm: bool,
    },
}
fn main() -> Result<()> {
    let c = Cli::parse();
    let p = Pack::load(&c.pack)?;
    let r = match c.cmd {
        Cmd::Summary => port::summary(&c.db, &p)?,
        Cmd::Window {
            world_id,
            snapshot,
            at,
            max_minor,
            policy,
            confirm,
        } => {
            ensure!(confirm, "Нужно явное подтверждение окна");
            port::window(
                &c.db,
                &p,
                &world_id,
                &snapshot,
                at,
                max_minor,
                policy.into(),
            )?
        }
        Cmd::Plan {
            actor,
            max_minor,
            policy,
        } => port::plan(&c.db, &p, actor, max_minor, policy.into())?,
        Cmd::Apply {
            actor,
            max_minor,
            policy,
            confirm,
        } => {
            ensure!(confirm, "Нужно явное подтверждение");
            let mut b = vec![];
            std::io::stdin().take(8193).read_to_end(&mut b)?;
            ensure!(b.len() <= 8192, "Слишком большой запрос");
            let q: Request = serde_json::from_slice(&b)?;
            port::apply(&c.db, &p, actor, max_minor, policy.into(), q)?
        }
    };
    println!("{}", serde_json::to_string(&r)?);
    Ok(())
}
