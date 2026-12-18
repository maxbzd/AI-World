//! Offline owner UI. Read-only calendar by default; actions require explicit opt-in.
#[path = "subscriptions/menu.rs"]
mod menu;
use aiworld_core::{
    pack::Pack,
    subscriptions::{Desk, Request},
};
use anyhow::{Result, ensure};
use clap::Parser;
use std::{
    io::{self, Read},
    path::PathBuf,
};
#[derive(Parser)]
#[command(
    about = "AI World · игровой календарь подписок. Чтение не списывает деньги. Команды: от лица выбранного жителя, только локальная симуляция."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long)]
    actor: u32,
    /// Apply one explicit intervention from JSON on stdin. No network or real payment.
    #[arg(long)]
    apply: bool,
    /// Interactive keyboard menu: inspect terms, confirm or decline a transaction.
    #[arg(long, conflicts_with = "apply")]
    manage: bool,
}
fn main() -> Result<()> {
    let a = Args::parse();
    ensure!(
        !(a.apply || a.manage) || std::env::var("AIWORLD_SUBSCRIPTIONS").as_deref() == Ok("1"),
        "writes disabled: AIWORLD_SUBSCRIPTIONS=1 required"
    );
    let mut d = Desk::open(&a.db, &Pack::load(&a.pack)?, a.actor, a.apply || a.manage)?;
    if a.manage {
        return menu::run(&mut d, a.actor, io::stdin().lock(), io::stdout().lock());
    }
    let v = if a.apply {
        let mut s = Vec::new();
        io::stdin().take(8193).read_to_end(&mut s)?;
        ensure!(s.len() <= 8192, "request too large");
        let r: Request = serde_json::from_slice(&s)?;
        serde_json::to_value(d.send(r)?)?
    } else {
        d.inspect()?
    };
    println!("{}", serde_json::to_string_pretty(&v)?);
    Ok(())
}
