//! Explicit local owner intervention on an offline copy. Reading is side-effect free.
use aiworld_core::{
    learn::{FileOwner, Request},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use clap::Parser;
use std::path::PathBuf;

#[derive(Parser)]
#[command(
    about = "AI World · игровые курсы на копии остановленного мира. Только вымышленные данные. Без --god-json открывается каталог. Отправка работы занимает 30 мин даже при ошибке; первый зачёт списывает подтверждённую стоимость программы в копейках."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long)]
    actor: u32,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Только заголовки доступных программ. Без заданий и результатов.
    #[arg(long, conflicts_with_all = ["god_json", "run_to"])]
    titles: bool,
    /// Явное вмешательство владельца. JSON с полным намерением и ожидаемой версией.
    #[arg(long)]
    god_json: Option<String>,
    /// Запустить обычный мир MockMind до абсолютной минуты R6 (максимум 31 день).
    #[arg(long, requires = "world_id", conflicts_with = "god_json")]
    run_to: Option<i64>,
    /// Ключ файла из каталога. Не переносите на другую копию.
    #[arg(long, requires = "run_to")]
    world_id: Option<String>,
}

fn main() -> Result<()> {
    let a = Args::parse();
    let enabled = std::env::var("AIWORLD_LEARN").as_deref() == Ok("1");
    ensure!(
        enabled,
        "Включите AIWORLD_LEARN=1 только на отдельной копии"
    );
    let pack = Pack::load(&a.pack)?;
    let owner = FileOwner::open(&a.db, &pack, a.actor, enabled)?;
    if a.titles {
        println!(
            "{}",
            serde_json::json!({"simulation":true,"titles":owner.titles()?})
        );
        return Ok(());
    }
    if let Some(target) = a.run_to {
        let desk = owner.desk()?;
        ensure!(a.world_id.as_ref() == Some(&desk.world_id), "WrongWorld");
        ensure!(
            (desk.now_minute..=desk.now_minute + 31 * 1440).contains(&target)
                && target <= SimTime::from_ymd(9999, 12, 31).0,
            "InvalidTime"
        );
        if target > desk.now_minute {
            let mut sim = Sim::open_saved(
                &a.db,
                pack,
                Brain::new(Box::new(MockMind), CacheMode::Record),
            )?;
            ensure!(sim.world.now.0 == desk.now_minute, "Stale");
            sim.run_until(SimTime(target))?;
        }
        println!(
            "{}",
            serde_json::json!({"now_minute":target,"simulation":true})
        );
        return Ok(());
    }
    if let Some(command) = a.god_json {
        ensure!(command.len() <= 4096, "Слишком длинное намерение");
        let request: Request = serde_json::from_str(&command)?;
        let outcome = owner.submit(request)?;
        println!("{}", serde_json::to_string(&outcome)?);
        if !outcome.accepted {
            std::process::exit(2);
        }
    } else {
        println!("{}", serde_json::to_string_pretty(&owner.desk()?)?);
    }
    Ok(())
}
