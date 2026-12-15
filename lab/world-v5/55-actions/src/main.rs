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
use serde::Serialize;
use std::{env, path::Path};

#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
enum Mode {
    A,
    B,
    C,
}
#[derive(Clone, Debug, Serialize)]
struct Config {
    text: String,
    seed: u64,
    spend: bool,
    cash: u32,
    compete: bool,
    cancel: Option<i64>,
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
        }
    }
}
#[derive(Debug, Serialize)]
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
}

fn describe(s: &Sim, cfg: &Config, mode: Mode, g: &Goal, trace: Vec<Trace>) -> Result<Report> {
    let e = evidence::read(g, &s.store.load_events()?, &s.world, cfg.spend)?;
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
    })
}

fn tick(
    s: &mut Sim,
    cfg: &Config,
    mode: Mode,
    g: &Goal,
    plan: &mut IntentPlan,
    week: i64,
) -> Result<Trace> {
    let t = slot(s.world.start, week);
    ensure!(
        s.world.now < t && s.store.meta_get("lab55")? == Some(serde_json::to_string(&(cfg, mode))?),
        "wrong clock or contract"
    );
    s.run_until(t.plus_minutes(-1))?;
    let events = s.store.load_events()?;
    let e = evidence::read(g, &events, &s.world, cfg.spend)?;
    ensure!(e.slots == week - 1);
    let planner::Decision(choice, reason) = planner::next(mode, cfg, g, &e, &s.world, t, plan);
    let district = s.world.residents[&1].district.clone();
    s.replace_brain(engine::brain(choice.clone()));
    s.run_until(t)?;
    let after = s.store.load_events()?;
    let mut submitted = None;
    for (i, (_, ev)) in after.iter().enumerate().skip(events.len()) {
        if let Event::ActionResolved {
            id: 1,
            intent,
            actions,
        } = ev
            && intent == MARK
        {
            ensure!(submitted.is_none() && actions.len() == 1);
            submitted = Some(actions[0].primitive.clone());
            if mode == Mode::A || g.native.is_some() || g.prototype {
                plan.next(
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
    ensure!(choice == submitted, "scheduled and committed steps differ");
    Ok(Trace {
        week,
        at: t.0,
        district,
        choice,
        reason,
    })
}

fn start(s: &Sim, cfg: &Config, mode: Mode) -> Result<IntentPlan> {
    ensure!(s.store.meta_get("lab55")?.is_none());
    s.store
        .meta_set("lab55", &serde_json::to_string(&(cfg, mode))?)?;
    Ok(IntentPlan::new(
        &cfg.text,
        &s.world.view(1, s.world.now),
        None,
    ))
}
fn run(path: &Path, cfg: &Config, mode: Mode, g: &Goal) -> Result<Report> {
    let mut s = Sim::open_saved(path, engine::pack()?, engine::brain(None))?;
    let mut plan = start(&s, cfg, mode)?;
    let mut trace = vec![];
    for week in 1..=WEEKS {
        let row = tick(&mut s, cfg, mode, g, &mut plan, week)?;
        if matches!(
            row.choice,
            Some(Primitive::Buy { .. } | Primitive::Transfer { .. })
        ) {
            s = engine::reopen(s, path)?;
        }
        trace.push(row);
    }
    s.run_until(s.world.start.plus_days(7 * WEEKS))?;
    let s = engine::reopen(s, path)?;
    describe(&s, cfg, mode, g, trace)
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
fn main() -> Result<()> {
    let mut args = env::args().skip(1);
    let text = args.next().context("Нужен текст цели")?;
    let mut cfg = Config::new(&text, 55001);
    while let Some(flag) = args.next() {
        match flag.as_str() {
            "--spend" => cfg.spend = true,
            "--compete" => cfg.compete = true,
            "--seed" => cfg.seed = args.next().context("seed")?.parse()?,
            "--cash" => cfg.cash = args.next().context("cash")?.parse()?,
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
        serde_json::to_string_pretty(&(cfg.clone(), Goal::read(&cfg.text), runs))?
    );
    Ok(())
}
