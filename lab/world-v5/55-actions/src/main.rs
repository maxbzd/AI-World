mod engine;
mod evidence;
mod goal;
mod planner;
use aiworld_core::{
    events::Event,
    intent_planner::{IntentPlan, Receipt},
    model::Primitive,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use engine::{MARK, Scratch, WEEKS, slot};
use evidence::Ledger;
use goal::Goal;
use serde::{Deserialize, Serialize};
use std::{env, path::Path};

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
enum Mode {
    A,
    B,
    C,
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
struct Config {
    text: String,
    seed: u64,
    spend: bool,
    cash: u32,
    compete: bool,
    cancel: Option<i64>,
    limit: usize,
}
impl Config {
    fn new(text: &str, seed: u64) -> Self {
        Self {
            text: text.trim().to_owned(),
            seed,
            spend: false,
            cash: 60000,
            compete: false,
            cancel: None,
            limit: WEEKS as usize,
        }
    }
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
struct Trace {
    week: i64,
    at: i64,
    district: String,
    choice: Option<Primitive>,
    reason: String,
}
#[derive(Debug, Serialize)]
struct Report {
    mode: Mode,
    digest: String,
    completion: String,
    ledger: Ledger,
    trace: Vec<Trace>,
    // Linked native events for cross-checks without persisting a save.
    receipts: Vec<(usize, i64, Event)>,
}

fn describe(s: &Sim, cfg: &Config, mode: Mode, g: &Goal, trace: Vec<Trace>) -> Result<Report> {
    let events = s.store.load_events()?;
    let e = evidence::read(g, &events, &s.world, cfg.spend)?;
    let receipts = events
        .into_iter()
        .enumerate()
        .filter_map(|(i, (t, event))| {
            e.links
                .iter()
                .any(|(seq, ..)| *seq == i + 1)
                .then_some((i + 1, t.0, event))
        })
        .collect();
    let status = if e.full(g) {
        "full"
    } else if e.proof.is_empty() {
        "none"
    } else {
        "partial"
    };
    Ok(Report {
        mode,
        digest: format!("{:016x}", s.world.digest()),
        completion: status.into(),
        ledger: e,
        trace,
        receipts,
    })
}

/// An internal checkpoint only in the temporary fork; the CLI never accepts
/// a path, a serialized primitive, a plan or a model reply. R6 commits a
/// scheduled turn and its clock together. If the caller misses the receipt,
/// recover it rather than submitting the payment to a later turn.
#[derive(Serialize, Deserialize)]
struct Progress {
    cfg: Config,
    mode: Mode,
    plan: IntentPlan,
    trace: Vec<Trace>,
    pending: Option<Trace>,
}
impl Progress {
    fn persist(&self, s: &Sim) -> Result<()> {
        s.store.meta_set("lab55", &serde_json::to_string(self)?)
    }
    fn start(s: &Sim, cfg: &Config, mode: Mode) -> Result<Self> {
        ensure!(s.store.meta_get("lab55")?.is_none());
        let a = Self {
            cfg: cfg.clone(),
            mode,
            plan: IntentPlan::new(&cfg.text, &s.world.view(1, s.world.now), None),
            trace: vec![],
            pending: None,
        };
        a.persist(s)?;
        Ok(a)
    }
    fn resume(s: &mut Sim, cfg: &Config, mode: Mode) -> Result<Self> {
        let mut a: Self =
            serde_json::from_str(&s.store.meta_get("lab55")?.context("no checkpoint")?)?;
        ensure!(a.cfg == *cfg && a.mode == mode, "wrong contract");
        let g = Goal::read(&cfg.text);
        if a.pending.is_some() {
            a.settle(s, &g)?;
        }
        let e = evidence::read(&g, &s.store.load_events()?, &s.world, cfg.spend)?;
        ensure!(a.trace.len() == e.slots as usize, "checkpoint out of sync");
        Ok(a)
    }
    fn issue(&mut self, s: &mut Sim, g: &Goal) -> Result<()> {
        let week = self.trace.len() as i64 + 1;
        let t = slot(s.world.start, week);
        ensure!(
            week <= WEEKS && self.pending.is_none() && s.world.now < t,
            "wrong clock"
        );
        s.run_until(t.plus_minutes(-1))?;
        let e = evidence::read(g, &s.store.load_events()?, &s.world, self.cfg.spend)?;
        ensure!(e.slots == week - 1);
        // Secondary matched-attempt check only. At the ordinary ten-turn
        // limit this guard cannot bind before the horizon. Do not suppress
        // meetings, incoming work or paydays when the owner must stand down.
        let planner::Decision(choice, reason) = if e.attempts >= self.cfg.limit {
            planner::Decision(None, "Достигнут предел попыток".into())
        } else {
            planner::next(self.mode, &self.cfg, g, &e, &s.world, t, &mut self.plan)
        };
        let district = s.world.residents[&1].district.clone();
        self.pending = Some(Trace {
            week,
            at: t.0,
            district,
            choice,
            reason,
        });
        self.persist(s)
    }
    fn settle(&mut self, s: &mut Sim, g: &Goal) -> Result<()> {
        let row = self.pending.as_ref().context("nothing pending")?;
        let t = slot(s.world.start, row.week);
        ensure!(row.week == self.trace.len() as i64 + 1 && row.at == t.0 && row.week <= WEEKS);
        if s.world.now == t.plus_minutes(-1) {
            s.replace_brain(engine::brain(row.choice.clone()));
            s.run_until(t)?;
        }
        ensure!(s.world.now == t, "stale checkpoint");
        let after = s.store.load_events()?;
        let mut submitted = None;
        // Background routines can be emitted last, with a later timestamp
        // than the turn itself. A reverse take_while(at == t) loses receipts.
        for (i, (at, ev)) in after.iter().enumerate() {
            if let Event::ActionResolved {
                id: 1,
                intent,
                actions,
            } = ev
                && intent == MARK
                && *at == t
            {
                ensure!(submitted.is_none() && actions.len() == 1);
                submitted = Some(actions[0].primitive.clone());
                if self.mode == Mode::A || g.native.is_some() || g.prototype {
                    self.plan.next(
                        &s.world.view(1, t),
                        t,
                        Some(Receipt {
                            serial: (i as u64 + 1) * 4,
                            actor: 1,
                            action: &actions[0],
                        }),
                    );
                }
            }
        }
        ensure!(
            row.choice == submitted,
            "scheduled and committed steps differ"
        );
        self.trace.push(self.pending.take().unwrap());
        self.persist(s)
    }
    fn tick(&mut self, s: &mut Sim, g: &Goal) -> Result<()> {
        self.issue(s, g)?;
        self.settle(s, g)
    }
}
fn run(path: &Path, cfg: &Config, mode: Mode, g: &Goal) -> Result<Report> {
    let mut s = Sim::open_saved(path, engine::pack()?, engine::brain(None))?;
    let mut p = Progress::start(&s, cfg, mode)?;
    for _ in 1..=WEEKS {
        p.tick(&mut s, g)?;
        if matches!(
            p.trace.last().unwrap().choice,
            Some(Primitive::Buy { .. } | Primitive::Transfer { .. } | Primitive::Initiative { .. })
        ) {
            s = engine::reopen(s, path)?;
            p = Progress::resume(&mut s, cfg, mode)?;
        }
    }
    s.run_until(s.world.start.plus_days(7 * WEEKS))?;
    let mut s = engine::reopen(s, path)?;
    let p = Progress::resume(&mut s, cfg, mode)?;
    describe(&s, cfg, mode, g, p.trace)
}
fn compare(cfg: &Config) -> Result<Vec<Report>> {
    ensure!(
        cfg.text.len() <= 1024 && !cfg.text.chars().any(char::is_control),
        "invalid input"
    );
    let g = Goal::read(&cfg.text);
    let scratch = Scratch::new()?;
    let path = scratch.0.join("source.db");
    let source = engine::source(&path, cfg.seed, cfg.cash, cfg.compete)?;
    let original = source.store.load_events()?;
    let mut out = vec![];
    for mode in [Mode::A, Mode::B, Mode::C] {
        let copy = scratch.0.join(format!("{mode:?}.db"));
        source.fork(&copy, None)?;
        out.push(run(&copy, cfg, mode, &g).with_context(|| format!("{mode:?} seed {}", cfg.seed))?);
    }
    ensure!(
        original == source.store.load_events()? && source.store.meta_get("lab55")?.is_none(),
        "source changed"
    );
    Ok(out)
}
const HELP: &str = r#"action-lab "Летопись района: встреча у парка; общий черновик; практика музыка; гонорар; анонс" --spend
Другие примеры: "Отдохнуть", "Проба: урок рисования", "Витраж: практика рисунок; купить камеру".
--seed N       Начальный мир (по умолчанию 55001).
--cash N       Начальная касса в игровых гривнах (60000).
--spend        Разрешить прямые игровые расходы на шаги. Не влияет на бытовой фон.
--compete      Другая пара сначала пытается договориться о встрече.
--cancel 1..10 Отменить дальнейшие шаги в начале указанной недели.
--limit 0..10  Ограничить число отправленных команд (10); календарь идёт 70 дней.
Выход: JSON [параметры, условия, результаты A/B/C]. Это не создание медиафайлов."#;
fn main() -> Result<()> {
    let mut args = env::args().skip(1);
    let text = args.next().context("Нужен текст цели")?;
    if matches!(text.as_str(), "-h" | "--help") {
        println!("{HELP}");
        return Ok(());
    }
    let mut cfg = Config::new(&text, 55001);
    while let Some(flag) = args.next() {
        match flag.as_str() {
            "--spend" => cfg.spend = true,
            "--compete" => cfg.compete = true,
            "--seed" => cfg.seed = args.next().context("seed")?.parse()?,
            "--cash" => cfg.cash = args.next().context("cash")?.parse()?,
            "--limit" => {
                let n = args.next().context("limit")?.parse()?;
                ensure!(n <= WEEKS as usize);
                cfg.limit = n;
            }
            "--cancel" => {
                let n = args.next().context("week")?.parse()?;
                ensure!((1..=WEEKS).contains(&n));
                cfg.cancel = Some(n);
            }
            _ => anyhow::bail!("unknown flag"),
        }
    }
    let runs = compare(&cfg)?;
    println!(
        "{}",
        serde_json::to_string_pretty(&(&cfg, Goal::read(&cfg.text).contract(), &runs))?
    );
    Ok(())
}

#[cfg(test)]
mod tests;
