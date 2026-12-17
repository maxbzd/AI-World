use aiworld_core::{
    composer::{Owner, Request},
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
    about = "AI World • Сервисы вымышленных жителей. Владелец отдельной остановленной копии игры. Без --god-json и --run-to только чтение. Подтверждённый шаг меняет личный план или показатели жителя."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long)]
    actor: u32,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long, default_value_t = 0)]
    after: i64,
    /// Собственное состояние жителя после настоящего пересчёта R6.
    #[arg(long,conflicts_with_all=["god_json","run_to","proposal"])]
    personal: bool,
    /// Предложение жителя без записи и без автоматического принятия.
    #[arg(long,conflicts_with_all=["god_json","run_to"])]
    proposal: bool,
    /// Полная команда владельца. Текст описания не является программой.
    #[arg(long, conflicts_with = "run_to")]
    god_json: Option<String>,
    /// Обычная симуляция R6 на копии до заданной абсолютной минуты.
    #[arg(long, requires = "world_id")]
    run_to: Option<i64>,
    #[arg(long)]
    world_id: Option<String>,
}

fn main() -> Result<()> {
    let a = Args::parse();
    ensure!(
        std::env::var("AIWORLD_COMPOSER").as_deref() == Ok("1"),
        "Disabled: включите AIWORLD_COMPOSER=1 только на копии"
    );
    let pack = Pack::load(&a.pack)?;
    let owner = Owner::open(&a.db, &pack, a.actor, true)?;
    if a.personal {
        println!("{}", serde_json::to_string_pretty(&owner.personal()?)?);
    } else if a.proposal {
        println!("{}", serde_json::to_string_pretty(&owner.proposal()?)?);
    } else if let Some(raw) = a.god_json {
        ensure!(raw.len() <= 16384, "Слишком большой запрос");
        let req: Request = serde_json::from_str(&raw).map_err(|e| {
            anyhow::anyhow!(
                "Неподдерживаемый принцип или данные. Без записи. Нужен новый блок движка: {e}"
            )
        })?;
        let r = owner.submit(req)?;
        println!("{}", serde_json::to_string(&r)?);
        if !r.accepted {
            std::process::exit(2);
        }
    } else if let Some(t) = a.run_to {
        let d = owner.desk(0)?;
        ensure!(
            a.world_id.as_ref() == Some(&d.world_id)
                && t > d.now_minute
                && t <= d.now_minute + 31 * 1440
                && t <= SimTime::from_ymd(9999, 12, 31).0,
            "Неверный мир или срок"
        );
        let mut sim = Sim::open_saved(
            &a.db,
            pack,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        ensure!(sim.world.now.0 == d.now_minute, "Изменилось время мира");
        sim.run_until(SimTime(t))?;
        println!("{}", serde_json::json!({"now_minute":sim.world.now.0}));
    } else {
        println!("{}", serde_json::to_string_pretty(&owner.desk(a.after)?)?);
    }
    Ok(())
}
