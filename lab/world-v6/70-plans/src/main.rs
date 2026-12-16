//! Experimental executable; no hooks in the application or real save paths.
mod account;
mod budget;
#[path = "../../../world-v5/55-actions/src/engine.rs"]
mod engine;
#[path = "../../../world-v5/55-actions/src/evidence.rs"]
mod evidence;
#[path = "../../../world-v5/55-actions/src/goal.rs"]
mod goal;
#[path = "../../../world-v5/55-actions/src/planner.rs"]
mod planner;
mod run;
#[cfg(test)]
mod tests;

use aiworld_core::{events::Event, model::Primitive as P, sim::Sim};
use anyhow::{Context, Result, ensure};
use engine::{Scratch, WEEKS};
use evidence::Ledger;
use goal::Goal;
use serde::{Deserialize, Serialize};
use std::env;

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
enum Mode {
    A, // native IntentPlan
    B, // queue
    C, // legacy adaptive
    D, // budget-aware adaptive
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
struct Config {
    text: String,
    seed: u64,
    cash: u32,
    compete: bool,
    cancel: Option<i64>,
    commands: usize,
    minutes: i64,
    kopecks: i64,
    split: bool,
    spend: bool,
}

impl Config {
    fn new(text: &str, seed: u64) -> Self {
        Self {
            text: text.trim().to_owned(),
            seed,
            cash: 60000,
            compete: false,
            cancel: None,
            commands: 5,
            minutes: 480,
            kopecks: 0,
            split: false,
            spend: false,
        }
    }
    fn check(&self) -> Result<()> {
        ensure!(
            self.text.len() <= 1024 && !self.text.chars().any(char::is_control),
            "Формат цели"
        );
        ensure!(
            (0..=1_000_000_000).contains(&self.kopecks)
                && (0..=100_800).contains(&self.minutes)
                && self.commands <= WEEKS as usize
                && self.cancel.is_none_or(|n| (1..=WEEKS).contains(&n)),
            "Неверный предел или неделя"
        );
        ensure!(
            self.spend == (self.kopecks > 0) && (!self.split || Goal::read(&self.text).fee),
            "Две части допустимы только для гонорара"
        );
        Ok(())
    }
}

fn compare(cfg: &Config) -> Result<Vec<run::Report>> {
    cfg.check()?;
    let g = Goal::read(&cfg.text);
    let scratch = Scratch::new()?;
    let source = engine::source(
        &scratch.0.join("source.db"),
        cfg.seed,
        cfg.cash,
        cfg.compete,
    )?;
    let original = source.store.load_events()?;
    let mut reports = vec![];
    for mode in [Mode::A, Mode::B, Mode::C, Mode::D] {
        let path = scratch.0.join(format!("{mode:?}.db"));
        source.fork(&path, None)?;
        reports.push(
            run::play(&path, cfg, mode, &g)
                .with_context(|| format!("seed {} {mode:?}", cfg.seed))?,
        );
    }
    ensure!(source.store.load_events()? == original && source.store.meta_get("lab70")?.is_none());
    Ok(reports)
}

const HELP: &str = r#"plan-budget "Ужин: встреча у дома; общий черновик; практика кулинария; гонорар" --kopecks 1500
--seed N       Вымышленный мир, по умолчанию 701001. Данные не берутся из игры.
--kopecks N    Потолок прямых списаний на весь замысел в копейках, без фона (0).
--minutes N    Человеко-минуты владельца, соавторов и брони встреч (480).
--commands N   Не более N команд инициатора в десяти недельных окнах (5).
--commands 0   Отключить все действия замысла. Фон продолжает жить.
--split        Явно разрешить гонорар двумя переводами 600 + 900 вместо 1500.
--cancel 1..10 С этой недели только отмена, уже состоявшиеся операции не откатываются.
--compete      Другой житель может занять время собеседника.
Ответ: JSON [параметры, условия, [A: IntentPlan, B: очередь, C: №55, D: с бюджетом]]."#;

fn main() -> Result<()> {
    let mut args = env::args().skip(1);
    let text = args.next().context("Укажите цель или --help")?;
    if matches!(text.as_str(), "--help" | "-h") {
        println!("{HELP}");
        return Ok(());
    }
    let mut cfg = Config::new(&text, 701001);
    while let Some(flag) = args.next() {
        match flag.as_str() {
            "--seed" => cfg.seed = args.next().context("seed")?.parse()?,
            "--minutes" => cfg.minutes = args.next().context("minutes")?.parse()?,
            "--commands" => cfg.commands = args.next().context("commands")?.parse()?,
            "--kopecks" => cfg.kopecks = args.next().context("kopecks")?.parse()?,
            "--cancel" => cfg.cancel = Some(args.next().context("week")?.parse()?),
            "--compete" => cfg.compete = true,
            "--split" => cfg.split = true,
            _ => anyhow::bail!("Неизвестный аргумент {flag}"),
        }
    }
    cfg.spend = cfg.kopecks > 0;
    let results = compare(&cfg)?;
    let mut contract = Goal::read(&cfg.text).contract();
    if cfg.split {
        contract["criteria"]["fee"] =
            "После общего черновика этому же соавтору: 600 коп., затем 900. Первая часть не закрывает условие.".into();
    }
    println!(
        "{}",
        serde_json::to_string_pretty(&(&cfg, contract, results))?
    );
    Ok(())
}
