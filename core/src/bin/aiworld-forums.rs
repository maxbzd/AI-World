//! Local, opt-in UI for the operator of a fictional save. No API keys, no
//! browser, and no file selection by posts. JSON is data on stdin only.
use aiworld_core::{
    forums::{Query, Request, Session},
    pack::Pack,
    rng::fnv1a,
};
use anyhow::{Result, ensure};
use clap::Parser;
use serde::Deserialize;
use serde_json::json;
use std::{io::Read, path::PathBuf};

#[derive(Parser)]
#[command(
    about = "Форумы AI World · локальная симуляция. Без --stdin: только состояние. С --stdin: JSON-запрос на чтение; --intervene требует --resident и явного запроса на изменение."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long)]
    resident: Option<u32>,
    #[arg(long)]
    stdin: bool,
    /// Режим Бога: одно явное действие от лица вымышленного жителя
    #[arg(long,requires_all=["stdin","resident"])]
    intervene: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ReadRequest {
    world_id: String,
    query: Query,
}

fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(
        std::env::var("AIWORLD_FORUMS").as_deref() == Ok("1"),
        "Нужен явный выбор: AIWORLD_FORUMS=1"
    );
    let path = args.db.canonicalize()?;
    // Local CLI scope, not an account or security token. For the desktop
    // adapter use the host save identity rather than copying this key.
    let birth = path.metadata()?.created()?;
    let locator = format!("{birth:?}:{path:?}");
    let id = format!("cli-{:016x}", fnv1a(locator.as_bytes()));
    let mut session = Session::open(&path, Pack::load(&args.pack)?, &id, true)?;
    let result = if !args.stdin {
        json!({"simulation":"AI World","world_id":id,"revision":session.revision(),"at_minute":session.now().0})
    } else {
        let mut bytes = vec![];
        std::io::stdin().take(32_769).read_to_end(&mut bytes)?;
        ensure!(bytes.len() <= 32_768, "Слишком длинный запрос");
        if args.intervene {
            let req: Request = serde_json::from_slice(&bytes)?;
            let who = args.resident.expect("clap requires --resident");
            eprintln!("AI World · Режим Бога: вмешательство за жителя №{who}");
            serde_json::to_value(session.execute(who, req)?)?
        } else {
            let r: ReadRequest = serde_json::from_slice(&bytes)?;
            session.view(&r.world_id, args.resident, r.query)?
        }
    };
    println!("{result}");
    Ok(())
}
