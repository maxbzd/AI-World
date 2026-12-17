//! Local, offline owner CLI; never an HTTP endpoint.
use aiworld_core::{housing, pack::Pack};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use std::{io::Read, path::PathBuf};

#[derive(Parser)]
#[command(
    about = "AI World R6 · вымышленное жильё и игровые деньги. Только на закрытой копии мира. Один JSON из stdin."
)]
struct Cli {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    mode: Mode,
}
#[derive(Subcommand)]
enum Mode {
    /// Публичный каталог. Не меняет мир.
    Search,
    /// Режим Бога. Без --confirm только проверяет условия.
    God {
        #[arg(long)]
        actor: u32,
        #[arg(long)]
        confirm: bool,
    },
}

fn run() -> Result<()> {
    let cli = Cli::parse();
    ensure!(
        std::env::var("AIWORLD_HOUSING").as_deref() == Ok("1"),
        "Эксперимент выключен"
    );
    let pack = Pack::load(&cli.pack)?;
    let mut buf = Vec::new();
    std::io::stdin().take(8193).read_to_end(&mut buf)?;
    ensure!(buf.len() <= 8192, "Слишком большой запрос");
    match cli.mode {
        Mode::Search => {
            let c = housing::search(&cli.db, &pack, &serde_json::from_slice(&buf)?)?;
            println!("{}", serde_json::to_string(&c)?);
        }
        Mode::God { actor, confirm } => {
            let r: housing::Request = serde_json::from_slice(&buf)?;
            eprintln!(
                "Режим Бога · житель №{actor} · {}: {}",
                if confirm {
                    "изменение копии"
                } else {
                    "предпросмотр"
                },
                serde_json::to_string(&r.action)?
            );
            let outcome = housing::submit(&cli.db, &pack, Some(actor), r, confirm)?;
            println!("{}", serde_json::to_string(&outcome)?);
        }
    }
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!(
            "{}",
            serde_json::json!({"accepted":false,"reason":e.to_string(),"event_refs":[]})
        );
        std::process::exit(1)
    }
}
