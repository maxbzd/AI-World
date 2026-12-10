use aiworld_core::mind::{Brain, CacheMode};
use aiworld_core::mock::MockMind;
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use aiworld_core::time::SimTime;
use anyhow::{Context, Result, bail};
use clap::{Parser, Subcommand};
use std::path::PathBuf;

#[derive(Parser)]
#[command(name = "aiworld", about = "AI World: симулятор жизни (ядро)")]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}

#[derive(Subcommand)]
enum Cmd {
    /// Создать новый мир с первоначальным населением
    New {
        #[arg(long)]
        db: PathBuf,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
        #[arg(long, default_value_t = 1)]
        seed: u64,
        #[arg(long, default_value_t = 60)]
        residents: u32,
    },
    /// Прокрутить мир вперёд (до даты, на N месяцев или на N дней)
    Run {
        #[arg(long)]
        db: PathBuf,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
        /// Дата вида ГГГГ-ММ-ДД
        #[arg(long)]
        until: Option<String>,
        #[arg(long)]
        months: Option<u32>,
        #[arg(long)]
        days: Option<i64>,
    },
    /// Скопировать мир в новый файл; с --reseed будущее пойдёт иначе
    Fork {
        #[arg(long)]
        db: PathBuf,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        reseed: Option<u64>,
    },
    /// Показать состояние мира
    Report {
        #[arg(long)]
        db: PathBuf,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
        /// Сколько дневников жителей показать
        #[arg(long, default_value_t = 3)]
        sample: usize,
    },
}

fn brain() -> Brain {
    // Пока только заглушка-«разум». Настоящие модели подключаются через тот же трейт Mind.
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn main() -> Result<()> {
    match Cli::parse().cmd {
        Cmd::New { db, pack, seed, residents } => {
            let pack = Pack::load(&pack)?;
            let sim = Sim::create(&db, pack, seed, residents, brain())?;
            println!("Мир «{}» создан: {} жителей, старт {}, файл {}", sim.pack.world.name, residents, sim.world.now, db.display());
            let counts = sim.pack.provenance_counts();
            println!("Данные пака по происхождению: {counts:?}");
            if counts.get("placeholder").copied().unwrap_or(0) > 0 {
                println!("ВНИМАНИЕ: часть цен и зарплат — заглушки, а не реальные данные.");
            }
        }
        Cmd::Run { db, pack, until, months, days } => {
            let mut sim = Sim::open(&db, Pack::load(&pack)?, brain())?;
            let from = sim.world.now;
            let target = match (until, months, days) {
                (Some(s), None, None) => SimTime::parse(&s).with_context(|| format!("не разобрал дату '{s}', нужен формат ГГГГ-ММ-ДД"))?,
                (None, Some(m), None) => {
                    let (y, mo, d) = from.ymd();
                    let total = (y * 12 + mo as i32 - 1) + m as i32;
                    SimTime::from_ymd(total / 12, (total % 12) as u32 + 1, d.min(28))
                }
                (None, None, Some(n)) => from.plus_days(n),
                _ => bail!("укажите ровно одно из: --until, --months, --days"),
            };
            if target <= from {
                bail!("мир уже на дате {}, целевая дата {} не позже", from.date_string(), target.date_string());
            }
            let st = sim.run_until(target)?;
            println!(
                "{} → {}: размышлений {}, действий выполнено {}, отказано {}, смертей {}, финансовых кризисов {}, событий записано {}",
                from.date_string(),
                target.date_string(),
                st.reflections,
                st.actions_ok,
                st.actions_refused,
                st.deaths,
                st.distress,
                st.events
            );
        }
        Cmd::Fork { db, pack, out, reseed } => {
            let sim = Sim::open(&db, Pack::load(&pack)?, brain())?;
            sim.fork(&out, reseed)?;
            println!("Мир на {} скопирован в {}{}", sim.world.now.date_string(), out.display(), reseed.map(|s| format!(" (новое зерно случайности {s})")).unwrap_or_default());
        }
        Cmd::Report { db, pack, sample } => {
            let sim = Sim::open(&db, Pack::load(&pack)?, brain())?;
            let w = &sim.world;
            let alive: Vec<_> = w.residents.values().filter(|r| r.alive).collect();
            println!("Дата мира: {}   Живых: {}   Умерших: {}   Слепок состояния: {:016x}", w.now.date_string(), alive.len(), w.residents.len() - alive.len(), w.digest());
            let mut cash: Vec<f64> = alive.iter().map(|r| r.cash_minor as f64 / 100.0).collect();
            cash.sort_by(|a, b| a.partial_cmp(b).unwrap());
            if !cash.is_empty() {
                let q = |p: f64| cash[((cash.len() - 1) as f64 * p).round() as usize];
                println!("Деньги (грн): p10 {:.0}, медиана {:.0}, p90 {:.0}; в долгах {}", q(0.1), q(0.5), q(0.9), cash.iter().filter(|c| **c < 0.0).count());
            }
            println!("События в журнале:");
            for (k, n) in sim.store.event_counts()? {
                println!("  {k:<16} {n}");
            }
            println!("Закэшированных вызовов «разума»: {}", sim.store.llm_call_count()?);
            println!("Происхождение данных пака: {:?}", sim.pack.provenance_counts());
            for r in alive.iter().take(sample) {
                println!("\n— {} (#{}), {} лет, район {}, работа {:?}, деньги {:.0} грн", r.name, r.id, r.age(w.now), r.district, r.profession, r.cash_minor as f64 / 100.0);
                for line in r.diary.iter().rev().take(5).rev() {
                    println!("    {line}");
                }
            }
        }
    }
    Ok(())
}
