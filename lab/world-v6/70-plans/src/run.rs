//! One pending command per weekly turn in a temporary fork. Check receipts
//! after reopen, never retry a transfer merely because a callback was lost.
use crate::{
    Config, Event, Goal, Mode, P, Sim,
    account::{self, Account},
    budget,
    engine::{self, MARK, WEEKS, slot},
};
use aiworld_core::intent_planner::{IntentPlan, Receipt};
use anyhow::{Context, Result, ensure};
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use std::path::Path;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Trace {
    pub week: i64,
    pub at: i64,
    pub choice: Option<P>,
    pub reason: String,
    pub minutes: i64,
    pub paid: i64,
    pub attempts: usize,
    pub reserve: i64,
    pub allow_minutes: i64,
    pub allow_cash: i64,
}
#[derive(Debug, PartialEq, Serialize)]
pub struct Report {
    pub mode: Mode,
    pub digest: String,
    pub completion: String,
    #[serde(flatten)]
    pub cost: Account,
    pub trace: Vec<Trace>,
    pub receipts: Vec<(usize, i64, Event)>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub terminal: Option<(usize, i64, Event)>,
}

// Ten calendar opportunities do not imply ten decisions. The R6
// scheduler stops waking a deceased resident. Do not issue a command,
// invent a Reflected event, resurrect them or discard their earlier work.
fn decisions(s: &Sim, windows: i64) -> i64 {
    let died = s.world.residents[&1].died;
    (1..=windows)
        .take_while(|i| died.is_none_or(|t| slot(s.world.start, *i) < t))
        .count() as i64
}
fn scheduled(
    mode: Mode,
    cfg: &Config,
    g: &Goal,
    a: &Account,
    s: &Sim,
    week: i64,
    plan: &mut IntentPlan,
) -> Result<Trace> {
    ensure!(a.ledger.slots == decisions(s, week - 1));
    let t = slot(s.world.start, week);
    if let Some(at) = s.world.residents[&1].died {
        ensure!(at < t && !s.world.residents[&1].alive);
        return Ok(Trace {
            week,
            at: t.0,
            choice: None,
            reason: format!(
                "Жизнь завершилась на минуте {}. Нового недельного решения нет.",
                at.0
            ),
            minutes: a.minutes,
            paid: a.ledger.paid,
            attempts: a.ledger.attempts,
            reserve: a.reserved,
            allow_minutes: 0,
            allow_cash: 0,
        });
    }
    budget::select(mode, cfg, g, a, s, t, plan)
}

// Independent last gate inside the engine's transaction. This trigger is only
// installed in NEW laboratory forks. Background events never use this marker.
// A price drift, changed action or replay aborts the turn before persistence.
const FENCE: &str = r#"
CREATE TRIGGER plan70_guard BEFORE INSERT ON events
WHEN json_extract(NEW.payload,'$.intent')='55/решение'
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM meta
        WHERE key='lab70'
          AND json_type(value,'$.pending.choice')='object'
          AND NEW.t=json_extract(value,'$.pending.at')
          AND json_extract(NEW.payload,'$.id')=1
          AND json_array_length(NEW.payload,'$.actions')=1
          AND json_extract(NEW.payload,'$.actions[0].primitive')=json_extract(value,'$.pending.choice')
          AND json_extract(NEW.payload,'$.actions[0].minutes') BETWEEN 0 AND json_extract(value,'$.pending.allow_minutes')
          AND (SELECT coalesce(sum(-json_extract(f.value,'$[1].amount')),0)
               FROM json_each(NEW.payload,'$.actions[0].effects') f
               WHERE json_extract(f.value,'$[1].type')='cash' AND json_extract(f.value,'$[1].amount')<0
              ) <= json_extract(value,'$.pending.allow_cash')
    ) OR EXISTS (
        SELECT 1 FROM events WHERE t=NEW.t AND json_extract(payload,'$.intent')='55/решение'
    ) THEN RAISE(ABORT,'plan70: stale, duplicate, changed or over budget') END;
END;
"#;

#[derive(Serialize, Deserialize)]
pub struct Progress {
    cfg: Config,
    mode: Mode,
    plan: IntentPlan,
    pub trace: Vec<Trace>,
    pub pending: Option<Trace>,
}

impl Progress {
    fn persist(&self, s: &Sim) -> Result<()> {
        s.store.meta_set("lab70", &serde_json::to_string(self)?)
    }
    fn current(&self, s: &Sim) -> Result<()> {
        ensure!(
            s.store.meta_get("lab70")?.as_deref() == Some(serde_json::to_string(self)?.as_str()),
            "obsolete checkpoint"
        );
        Ok(())
    }
    pub fn start(s: &Sim, path: &Path, cfg: &Config, mode: Mode) -> Result<Self> {
        cfg.check()?;
        ensure!(s.store.meta_get("lab70")?.is_none());
        Connection::open(path)?.execute_batch(FENCE)?;
        let p = Self {
            cfg: cfg.clone(),
            mode,
            plan: IntentPlan::new(&cfg.text, &s.world.view(1, s.world.now), None),
            trace: vec![],
            pending: None,
        };
        p.persist(s)?;
        Ok(p)
    }
    pub fn resume(s: &mut Sim, cfg: &Config, mode: Mode) -> Result<Self> {
        let mut p: Self =
            serde_json::from_str(&s.store.meta_get("lab70")?.context("missing checkpoint")?)?;
        ensure!(p.cfg == *cfg && p.mode == mode, "different contract");
        let g = Goal::read(&cfg.text);
        if p.pending.is_some() {
            p.settle(s, &g)?;
        }
        let log = s.store.load_events()?;
        let a = account::read(cfg, &g, &log, &s.world)?;
        ensure!(
            decisions(s, p.trace.len() as i64) == a.ledger.slots,
            "checkpoint clock mismatch"
        );
        let expected: Vec<_> = p
            .trace
            .iter()
            .filter_map(|t| t.choice.as_ref().map(|c| (t.at, c)))
            .collect();
        let actual: Vec<_> = log
            .iter()
            .filter_map(|(t, e)| match e {
                Event::ActionResolved {
                    id: 1,
                    intent,
                    actions,
                } if intent == MARK => Some((t.0, &actions[0].primitive)),
                _ => None,
            })
            .collect();
        ensure!(expected == actual, "checkpoint receipt mismatch");
        Ok(p)
    }
    pub fn issue(&mut self, s: &mut Sim, g: &Goal) -> Result<()> {
        self.current(s)?;
        let week = self.trace.len() as i64 + 1;
        let t = slot(s.world.start, week);
        ensure!(week <= WEEKS && self.pending.is_none() && s.world.now < t);
        s.run_until(t.plus_minutes(-1))?;
        let a = account::read(&self.cfg, g, &s.store.load_events()?, &s.world)?;
        self.pending = Some(scheduled(
            self.mode,
            &self.cfg,
            g,
            &a,
            s,
            week,
            &mut self.plan,
        )?);
        self.persist(s)
    }
    pub fn settle(&mut self, s: &mut Sim, g: &Goal) -> Result<()> {
        self.current(s)?;
        let row = self.pending.as_ref().context("nothing pending")?;
        let t = slot(s.world.start, row.week);
        ensure!(row.week == self.trace.len() as i64 + 1 && row.at == t.0 && row.week <= WEEKS);
        if s.world.now == t.plus_minutes(-1) {
            // The insertion fence cannot detect a damaged pending row if
            // both its amount and command changed in storage. Re-authorize
            // against actual receipts, never against that row itself.
            let before = account::read(&self.cfg, g, &s.store.load_events()?, &s.world)?;
            let expected = scheduled(
                self.mode,
                &self.cfg,
                g,
                &before,
                s,
                row.week,
                &mut self.plan.clone(),
            )?;
            ensure!(*row == expected, "pending action no longer authorized");
            s.replace_brain(engine::brain(row.choice.clone()));
            s.run_until(t)?;
        }
        ensure!(s.world.now == t, "stale or future checkpoint");
        let log = s.store.load_events()?;
        let a = account::read(&self.cfg, g, &log, &s.world)?;
        ensure!(a.ledger.slots == decisions(s, row.week));
        let mut submitted = None;
        for (i, (at, e)) in log.iter().enumerate() {
            if let Event::ActionResolved {
                id: 1,
                intent,
                actions,
            } = e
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
        ensure!(submitted == row.choice, "different committed command");
        self.trace.push(self.pending.take().unwrap());
        self.persist(s)
    }
    pub fn tick(&mut self, s: &mut Sim, g: &Goal) -> Result<()> {
        self.issue(s, g)?;
        self.settle(s, g)
    }
}

pub fn finish(mut s: Sim, path: &Path, mut p: Progress, g: &Goal) -> Result<Report> {
    while p.trace.len() < WEEKS as usize {
        p.tick(&mut s, g)?;
        if matches!(
            p.trace.last().unwrap().choice,
            Some(P::Transfer { .. } | P::Buy { .. } | P::Initiative { .. })
        ) {
            s = engine::reopen(s, path)?;
            p = Progress::resume(&mut s, &p.cfg, p.mode)?;
        }
    }
    s.run_until(s.world.start.plus_days(7 * WEEKS))?;
    let mut s = engine::reopen(s, path)?;
    let p = Progress::resume(&mut s, &p.cfg, p.mode)?;
    let log = s.store.load_events()?;
    let cost = account::read(&p.cfg, g, &log, &s.world)?;
    let terminal = log.iter().enumerate().find_map(|(i, (t, ev))| {
        matches!(ev, Event::Died { id: 1, .. }).then(|| (i + 1, t.0, ev.clone()))
    });
    ensure!(terminal.as_ref().map(|r| r.1) == s.world.residents[&1].died.map(|t| t.0));
    let receipts = cost
        .ledger
        .links
        .iter()
        .map(|(seq, ..)| {
            let (t, e) = &log[seq - 1];
            (*seq, t.0, e.clone())
        })
        .collect();
    let completion = if cost.ledger.full(g) {
        "full"
    } else if cost.ledger.proof.is_empty() {
        "none"
    } else {
        "partial"
    };
    Ok(Report {
        mode: p.mode,
        digest: format!("{:016x}", s.world.digest()),
        completion: completion.into(),
        cost,
        trace: p.trace,
        receipts,
        terminal,
    })
}

pub fn play(path: &Path, cfg: &Config, mode: Mode, g: &Goal) -> Result<Report> {
    let s = Sim::open_saved(path, engine::pack()?, engine::brain(None))?;
    let p = Progress::start(&s, path, cfg, mode)?;
    finish(s, path, p, g)
}
