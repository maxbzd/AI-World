use aiworld_core::llm::{list_models, load_providers};
use aiworld_core::mind::{Brain, CacheMode, InboxView, Mind, NearbyView, ReflectRequest, ResidentView};
use aiworld_core::mock::MockMind;
use aiworld_core::model::{Sex, Traits, WakeReason};
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use aiworld_core::time::SimTime;
use anyhow::{Context, Result, bail};
use clap::{Args, Parser, Subcommand};
use std::path::PathBuf;

#[derive(Parser)]
#[command(name = "aiworld", about = "AI World: симулятор жизни (ядро)")]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}

#[derive(Args, Clone)]
struct MindArgs {
    /// Кто думает за жителей: mock, имя из providers.toml или mix:имя1,имя2
    #[arg(long, default_value = "mock")]
    mind: String,
    #[arg(long, default_value = "providers.toml")]
    providers: PathBuf,
    /// Журнал сырых ответов моделей (JSON по строке на вызов)
    #[arg(long)]
    llm_log: Option<PathBuf>,
}

#[derive(Subcommand)]
enum Cmd {
    /// Показать, какие модели доступны по ключу провайдера из providers.toml
    Models {
        /// Имя провайдера из providers.toml
        #[arg(long)]
        provider: String,
        #[arg(long, default_value = "providers.toml")]
        providers: PathBuf,
    },
    /// Один тестовый вызов модели: проверить ключ, формат ответа и задержку
    Probe {
        #[command(flatten)]
        m: MindArgs,
        /// Сколько раз повторить вызов (проверка надёжности формата ответа)
        #[arg(long, default_value_t = 1)]
        repeat: u32,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
    },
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
    /// Написать каждому жителю подробный характер (сильной моделью); можно продолжить с места остановки
    Cast {
        #[arg(long)]
        db: PathBuf,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
        /// exceptional (красивые и умные люди) или realistic (обычные люди)
        #[arg(long, default_value = "exceptional")]
        brief: String,
        /// Сколько человек обработать за этот запуск (по умолчанию всех)
        #[arg(long)]
        limit: Option<u32>,
        #[command(flatten)]
        m: MindArgs,
    },
    /// Добавить в мир человека из реальной жизни: вы описываете его, модель пишет портрет и играет за него
    AddPerson {
        #[arg(long)]
        db: PathBuf,
        #[arg(long, default_value = "data/world/kyiv-2019")]
        pack: PathBuf,
        #[arg(long)]
        name: String,
        /// female или male
        #[arg(long)]
        sex: String,
        #[arg(long)]
        age: u32,
        /// Район (например podilskyi)
        #[arg(long)]
        district: Option<String>,
        /// Профессия из пакета данных (например software_developer)
        #[arg(long)]
        profession: Option<String>,
        /// Деньги, грн
        #[arg(long)]
        cash: Option<f64>,
        /// Кто это: рассказ своими словами (факты считаются верными)
        #[arg(long, default_value = "")]
        about: String,
        /// Придуманный персонаж, а не реальный человек (без защитного режима)
        #[arg(long)]
        invented: bool,
        #[command(flatten)]
        m: MindArgs,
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
        /// Сколько ближайших недельных размышлений спрашивать у моделей одновременно (0: по одному).
        /// Результат мира не меняется, быстрее идёт только ожидание ответов.
        #[arg(long, default_value_t = 5)]
        parallel: usize,
        #[command(flatten)]
        m: MindArgs,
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
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn build_minds(m: &MindArgs, pack: &Pack) -> Result<Vec<Box<dyn Mind>>> {
    aiworld_core::llm::build_minds(&m.mind, &m.providers, pack, m.llm_log.as_deref())
}

fn print_usage(sim: &Sim) {
    for (name, u) in sim.usage() {
        println!(
            "Модель {name}: вызовов {}, повторов {}, битых ответов {}, ошибок {}, токенов {} + {}{}",
            u.calls,
            u.retries,
            u.parse_failures,
            u.errors,
            u.prompt_tokens,
            u.completion_tokens,
            if u.substituted > 0 { format!(", ПОДМЕНА МОДЕЛИ в {} ответах", u.substituted) } else { String::new() }
        );
    }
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
        Cmd::Models { provider, providers } => {
            let all = load_providers(&providers)?;
            let cfg = all.iter().find(|p| p.name == provider).with_context(|| format!("в {} нет провайдера '{provider}'", providers.display()))?;
            let ids = list_models(cfg)?;
            println!("{} моделей доступно по ключу {}:", ids.len(), cfg.api_key_env);
            for id in ids {
                println!("  {id}");
            }
        }
        Cmd::Probe { m, repeat, pack } => {
            let pack = Pack::load(&pack)?;
            let minds = build_minds(&m, &pack)?;
            let view = ResidentView {
                id: 1,
                name: "Olena Moroz".into(),
                age: 34,
                date: "2019-03-12".into(),
                district: "podilskyi".into(),
                cash_uah: 8400.0,
                job: Some("teacher".into()),
                mood: 42.0,
                health: 78.0,
                energy: 51.0,
                fitness: 33.0,
                appearance: 48.0,
                skill: 30.0,
                sex: Sex::Female,
                traits: Traits { openness: 0.7, conscientiousness: 0.4, extraversion: 0.3, agreeableness: 0.6, neuroticism: 0.7 },
                diary: vec!["2019-03-05: I wanted to 'go work out' -> trained 1.5h without a gym".into(), "2019-03-08: I wanted to 'get a haircut' -> could not afford haircut (363 UAH)".into()],
                nearby: vec![NearbyView { id: 7, name: "Ihor Kovalenko".into(), closeness: 0.2 }],
                owns: vec![],
                followers: 12,
                following: 3,
                inbox: vec![InboxView { from_id: 7, from: "Ihor Kovalenko".into(), text: "Hi Olena, are you free for coffee on Saturday?".into(), date: "2019-03-11".into() }],
                feed: vec![],
                my_business: None,
                employer: None,
                openings: vec![],
                funding_asks: vec![],
                shops: vec![],
                city: "kyiv".into(),
                citizenship: "UA".into(),
                languages: vec![("uk".into(), 1.0), ("en".into(), 0.4)],
                legal: vec!["Citizen of UA; lives in kyiv.".into()],
                knowledge: vec![],
                destinations: vec![],
                essence: String::new(),
                intelligence: 0.0,
                relationship: String::new(),
                bank: vec![],
                career: vec![],
                family: vec![],
                health_lines: vec![],
                law_lines: vec![],
                market: vec![],
                works: vec![],
                situation: vec![],
                groups: vec![],
                finance: vec!["Income: about 7000 UAH a month after tax from your employer (or pension); next payday 2019-03-15.".into(), "Regular costs: about 9500 UAH a month for housing (you rent) and food, charged on the 1st.".into()],
                people: vec![],
                threads: vec![],
            };
            for mind in &minds {
                for i in 0..repeat {
                    let t0 = std::time::Instant::now();
                    let r = mind.reflect(&ReflectRequest { view: view.clone(), reason: WakeReason::Weekly });
                    println!("== {} #{} ({} мс)", mind.name(), i + 1, t0.elapsed().as_millis());
                    match r {
                        Ok(r) if repeat == 1 => println!("{}", serde_json::to_string_pretty(&r)?),
                        Ok(r) => println!("   ок: {} желаний; мысль: {}", r.intents.len(), r.thought.chars().take(90).collect::<String>()),
                        Err(e) => println!("ОШИБКА: {e:#}"),
                    }
                }
                if let Some(u) = mind.usage() {
                    println!("{u:?}");
                }
            }
        }
        Cmd::AddPerson { db, pack, name, sex, age, district, profession, cash, about, invented, m } => {
            let pack = Pack::load(&pack)?;
            let sex = match sex.to_lowercase().as_str() {
                "female" | "f" | "ж" | "женщина" => Sex::Female,
                "male" | "m" | "м" | "мужчина" => Sex::Male,
                other => bail!("пол: female или male, а не '{other}'"),
            };
            let mut minds = build_minds(&m, &pack)?;
            let mut b = Brain::new(Box::new(MockMind), CacheMode::Record);
            b.set_caster(minds.remove(0));
            let mut sim = Sim::open(&db, pack, b)?;
            let id = sim.add_person(aiworld_core::sim::PersonSpec { name, sex, age, district, profession, cash_uah: cash, traits: None, about, real: !invented, brief: aiworld_core::casting::CastBrief::Realistic })?;
            let r = &sim.world.residents[&id];
            println!("Добавлен: #{id} {} ({} лет){}", r.name, r.age(sim.world.now), if r.real { ", реальный человек: защитный режим" } else { "" });
            println!("Портрет: {}", if r.portrait.is_some() { "написан" } else { "не написан (запустите cast)" });
        }
        Cmd::Cast { db, pack, brief, limit, m } => {
            let pack = Pack::load(&pack)?;
            let brief = aiworld_core::casting::CastBrief::parse(&brief).with_context(|| format!("неизвестный состав '{brief}': exceptional или realistic"))?;
            let mut minds = build_minds(&m, &pack)?;
            let mut b = Brain::new(Box::new(MockMind), CacheMode::Record);
            b.set_caster(minds.remove(0));
            let mut sim = Sim::open(&db, pack, b)?;
            let n = sim.cast(brief, limit, |i, total, name| println!("  [{i}/{total}] {name}"));
            print_usage(&sim);
            println!("Описано жителей: {}", n?);
        }
        Cmd::Run { db, pack, until, months, days, parallel, m } => {
            let pack = Pack::load(&pack)?;
            let minds = build_minds(&m, &pack)?;
            let mut sim = Sim::open(&db, pack, Brain::mixed(minds, CacheMode::Record))?;
            // Commit week by week: a long run with real models must not lose paid answers if it dies.
            sim.chunk_days = Some(7);
            sim.prefetch = parallel;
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
            let run = sim.run_until(target);
            print_usage(&sim);
            let (made, used) = sim.prefetch_stats();
            if made > 0 {
                println!("Заранее запрошено ответов: {made}, пригодилось: {used} ({}%), остальные просто остались в кэше", used * 100 / made);
            }
            let st = run?;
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
