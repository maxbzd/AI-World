use aiworld_core::messengers::{
    self,
    model::{Request, Service},
};
use anyhow::{Result, ensure};
use clap::Subcommand;
use std::{
    io::{self, Read},
    path::Path,
};
/// Private owner console; viewing does not put a read receipt in the journal.
#[derive(Subcommand)]
pub enum Command {
    /// Изменяет копию игрового мира только по явной команде владельца.
    Enable,
    Disable,
    Status,
    /// Посмотреть почту выбранного вымышленного жителя. Это не действие жителя.
    View {
        #[arg(long)]
        world: String,
        #[arg(long)]
        actor: u32,
        #[arg(long)]
        service: String,
    },
    /// Явное вмешательство владельца: одна JSON-команда из stdin.
    Act,
}
pub fn run(path: &Path, cmd: Command) -> Result<()> {
    let v = match cmd {
        Command::Enable => messengers::switch(path, true)?,
        Command::Disable => messengers::switch(path, false)?,
        Command::Status => messengers::status(path)?,
        Command::View {
            world,
            actor,
            service,
        } => {
            let s: Service = serde_json::from_value(serde_json::Value::String(service))?;
            messengers::view(path, &world, actor, s)?
        }
        Command::Act => {
            let mut input = Vec::new();
            io::stdin().take(100001).read_to_end(&mut input)?;
            ensure!(input.len() <= 100000, "input too large");
            let r: Request = serde_json::from_slice(&input)?;
            messengers::act(path, r)?
        }
    };
    println!("{}", serde_json::to_string(&v)?);
    Ok(())
}
