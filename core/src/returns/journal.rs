use super::*;
use crate::{events::Event, sim::Sim, store::Store};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// Session data supplied by the host, never deserialized from the command.
#[derive(Clone, Copy, Default)]
pub enum Access<'a> {
    #[default]
    Off,
    Observe,
    God {
        world_id: &'a str,
        actor: ResidentId,
    },
}
impl<'a> Access<'a> {
    fn authorize(self, s: &Sim) -> std::result::Result<(&'a str, ResidentId), Reason> {
        match self {
            Self::Off => Err(Reason::Disabled),
            Self::God { world_id, actor }
                if s.world.returns.belongs(world_id)
                    && s.pack.world.currency == "UAH"
                    && person(&s.world, actor, s.world.now) =>
            {
                Ok((world_id, actor))
            }
            _ => Err(Reason::Unavailable),
        }
    }
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    /// No automatic payment and no shadow timer for an administrative command.
    pub amount_minor: i64,
    pub cost_minutes: i64,
}
impl Outcome {
    fn new(revision: i64, reason: Reason, receipt: Option<i64>) -> Self {
        Self {
            accepted: receipt.is_some(),
            reason,
            revision,
            event_refs: receipt.into_iter().collect(),
            amount_minor: 0,
            cost_minutes: 0,
        }
    }
}

/// No private inventory levels, consent tokens, resident IDs or addresses.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Step {
    pub seq: i64,
    pub at_minute: i64,
    pub role: Role,
    pub action: Action,
    pub stage: Stage,
    pub finding: Option<Finding>,
    pub source_refs: Vec<i64>,
}
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct View {
    pub order_id: i64,
    pub revision: i64,
    pub reply_by: i64,
    pub overdue: bool,
    pub history: Vec<Step>,
}

impl Book {
    pub(crate) fn verify(&self, store: &Store) -> Result<()> {
        let saved = store.meta_get(SEAL)?;
        ensure!(
            saved == (!self.is_empty()).then(|| self.seal.to_string()),
            "Неверная история обращений"
        );
        if !self.is_empty() {
            ensure!(
                store
                    .meta_get("now")?
                    .and_then(|s| s.parse::<i64>().ok())
                    .is_some_and(|t| t >= self.last),
                "Часы отстают от обращений"
            );
        }
        Ok(())
    }
    fn read(&self, db: &Connection, seq: i64) -> Result<Box<Record>> {
        let (t, json): (i64, String) = db.query_row(
            "SELECT t,payload FROM events WHERE seq=? AND kind='returns' AND subject IS NULL",
            [seq],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )?;
        let Event::Returns { record: r } = serde_json::from_str(&json)? else {
            anyhow::bail!("Повреждён запрос")
        };
        ensure!(
            r.command.expected_minute == t
                && r.command.expected_revision == seq - 1
                && self.receipt(&r.command) == Some((seq, r.fingerprint())),
            "Повреждена запись обращения №{seq}"
        );
        Ok(r)
    }
}

fn tip(db: &Connection) -> Result<(i64, i64)> {
    let (seq, max, time): (i64, i64, String) = db.query_row(
        "SELECT seq,(SELECT max(seq) FROM events),(SELECT value FROM meta WHERE key='now')
         FROM sqlite_sequence WHERE name='events'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
    )?;
    ensure!(seq == max, "Оборван журнал мира");
    Ok((seq, time.parse()?))
}

impl Sim {
    /// Participant-only history. A read neither files a complaint nor advances a deadline.
    pub fn returns_view(&self, access: Access<'_>, order_id: i64) -> Result<Option<View>> {
        let Ok((_, actor)) = access.authorize(self) else {
            return Ok(None);
        };
        let w = &self.world;
        let tx = self.store.returns_db()?.unchecked_transaction()?;
        ensure!(
            tip(&tx)? == (w.journal_revision, w.now.0),
            "Перечитайте сохранение"
        );
        w.returns.verify(&self.store)?;
        let Some(x) = w.returns.cases.get(&order_id) else {
            return Ok(None);
        };
        if x.order.role(actor).is_none() || !x.order.valid(w, w.now) {
            return Ok(None);
        }
        let mut history = Vec::new();
        for &seq in &x.steps {
            let r = w.returns.read(&tx, seq)?;
            ensure!(r.facts.order == x.order, "Смешение заявок");
            history.push(Step {
                seq,
                at_minute: r.command.expected_minute,
                role: r.role,
                action: r.command.action,
                stage: r.stage,
                finding: r.finding,
                source_refs: r.source_refs,
            });
        }
        Ok(Some(View {
            order_id,
            revision: w.journal_revision,
            reply_by: x.reply_by,
            overdue: x.stage == Stage::Waiting && w.now.0 >= x.reply_by,
            history,
        }))
    }

    pub fn returns_command(
        &mut self,
        access: Access<'_>,
        source: &dyn Source,
        c: Command,
    ) -> Result<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let deny = |reason| Ok(Outcome::new(rev, reason, None));
        let (id, actor) = match access.authorize(self) {
            Ok(v) => v,
            Err(reason) => return deny(reason),
        };
        if id != c.world_id || actor != c.actor {
            return deny(Reason::Unavailable);
        }
        if !key(&c.request_id) {
            return deny(Reason::Invalid);
        }
        let tx =
            Transaction::new_unchecked(self.store.returns_db()?, TransactionBehavior::Immediate)?;
        let (max, now) = tip(&tx)?;
        if (max, now) != (rev, w.now.0) {
            return Ok(Outcome::new(max, Reason::Stale, None));
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return deny(Reason::Unavailable);
        }
        w.returns.verify(&self.store)?;
        if let Some((seq, _)) = w.returns.receipt(&c) {
            let saved = w.returns.read(&tx, seq)?;
            if saved.command != c {
                return deny(Reason::Conflict);
            }
            if !saved.facts.order.valid(w, w.now) {
                return deny(Reason::Unavailable);
            }
            return Ok(Outcome::new(rev, Reason::Replayed, Some(seq)));
        }
        if (c.expected_revision, c.expected_minute) != (rev, now) {
            return deny(Reason::Stale);
        }
        let Some(f) = source.facts(w, id, c.order_id) else {
            return deny(Reason::Unavailable);
        };
        // A different connection might have edited an old row without
        // advancing AUTOINCREMENT. Do not extend a damaged case. The number
        // of steps is bounded by the one-proposal, one-appeal state machine.
        if let Some(case) = w.returns.cases.get(&c.order_id) {
            if case.order.role(actor).is_none() {
                return deny(Reason::Unavailable);
            }
            for &seq in &case.steps {
                let step = w.returns.read(&tx, seq)?;
                ensure!(step.facts.order == case.order, "Смешение заявок");
            }
        }
        let r = match Record::plan(w, &c, w.now, &f) {
            Ok(v) => v,
            Err(reason) => return deny(reason),
        };
        let seal = mix(w.returns.seal, r.fingerprint()).to_string();
        let event = Event::Returns {
            record: Box::new(r),
        };
        let seq = self.store.append(w.now, &event)?;
        ensure!(seq == rev + 1, "Конфликт журнала обращений");
        self.store.meta_set(SEAL, &seal)?;
        tx.commit()?;
        self.world.apply(SimTime(now), &event);
        self.stats.events += 1;
        Ok(Outcome::new(seq, Reason::Applied, Some(seq)))
    }
}
