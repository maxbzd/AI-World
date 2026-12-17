//! Local owner console. Reads do not spend game time or mutate the R6 journal.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rides::{Command, Route},
    sim::Sim,
};
use anyhow::{Result, ensure};
use clap::{Parser, Subcommand};
use serde_json::{Value, json};
use std::path::PathBuf;

#[derive(Parser)]
#[command(
    about = "AI World · вымышленная поездка, без реальных сервисов. Только для владельца копии мира."
)]
struct Args {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    action: Work,
}

#[derive(Subcommand)]
enum Work {
    /// Режим владельца: текущая версия, интервал и тариф активных поездок.
    Status,
    /// Найти водителя и увидеть условия без изменения мира.
    Quote { actor: u32, route: String },
    /// Режим Бога: выполнить одну явно подтверждённую команду в копии мира.
    God { actor: u32, command: String },
    /// Режим Бога: продвинуть часы мира на 1–1440 минут с mock.
    Advance { minutes: i64 },
}

fn main() {
    match run() {
        Ok(value) => println!("{value}"),
        Err(e) => {
            eprintln!("{}", json!({"accepted":false,"reason":format!("{e:#}")}));
            std::process::exit(1);
        }
    }
}

fn run() -> Result<Value> {
    let args = Args::parse();
    let mut s = Sim::open_saved(
        &args.db,
        Pack::load(&args.pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let stamp = s.ride_stamp()?;
    match args.action {
        Work::Status => {
            let pending = s
                .world
                .rides
                .pending()
                .map(|(ride, q)| {
                    json!({"ride":ride,"terms":q,
                "phase":if stamp.now_minute<q.pickup{"waiting"}else{"travelling"}})
                })
                .collect::<Vec<_>>();
            Ok(
                json!({"simulation":true,"stamp":stamp,"pending":pending,"arrivals":s.ride_arrivals()?}),
            )
        }
        Work::Quote { actor, route } => Ok(json!({"simulation":true,"stamp":stamp,
            "quote":s.ride_quote(actor,&serde_json::from_str::<Route>(&route)?)?})),
        Work::God { actor, command } => Ok(serde_json::to_value(
            s.ride_confirm(actor, serde_json::from_str::<Command>(&command)?)?,
        )?),
        Work::Advance { minutes } => {
            ensure!(
                std::env::var("AIWORLD_RIDES").as_deref() == Ok("1")
                    && (1..=1440).contains(&minutes),
                "Включите эксперимент, шаг 1–1440 минут"
            );
            let until = s.world.now.plus_minutes(minutes);
            s.run_until(until)?;
            Ok(json!({"simulation":true,"stamp":s.ride_stamp()?}))
        }
    }
}
