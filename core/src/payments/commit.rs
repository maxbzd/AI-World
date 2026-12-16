use super::*;
use crate::sim::Sim;
use anyhow::{Context, Result, ensure};
use rusqlite::{Connection, OptionalExtension, Transaction, TransactionBehavior};

/// Supplied by the trusted host, never by the wire request. Re-check consent
/// to the exact terms AND operation (including the refund ceiling).
pub struct Admission<'a> {
    pub active_world: &'a str,
    pub actor: ResidentId,
    pub terms: &'a Terms,
    pub operation: Operation,
    pub allowed: bool,
    /// The surrounding order action owns its time reservation. Settlement
    /// itself is an instantaneous effect, not a second scheduler action.
    pub available: bool,
}

pub struct Viewer<'a> {
    pub active_world: &'a str,
    pub actor: ResidentId,
    pub allowed: bool,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Statement {
    pub account: Account,
    pub currency: String,
    pub spendable_minor: i64,
    pub held_minor: i64,
    pub revision: i64,
    pub entries: Vec<StatementLine>,
    pub next_before: Option<i64>,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct StatementLine {
    pub seq: i64,
    pub at_minute: i64,
    pub transaction_id: i64,
    pub basis_ref: Basis,
    pub status: Status,
    pub cash_delta: i64,
    pub held_delta: i64,
}

// Single metadata scalar. Detect stripped/replaced events without a second
// log. The local file is trusted, not signed against coordinated forgery.
const KEY: &str = "payments.v1.seal";
pub(crate) fn verify(db: &Connection, w: &World) -> Result<()> {
    let stored: Option<String> = db
        .query_row("SELECT value FROM meta WHERE key=?1", [KEY], |r| r.get(0))
        .optional()?;
    let expected = (!w.payments.is_empty()).then(|| w.payments.seal.to_string());
    ensure!(stored == expected, "Нарушена целостность истории расчётов");
    Ok(())
}

fn current(db: &Connection, w: &World) -> Result<bool> {
    let (seq, last, clock): (i64, i64, String) = db.query_row(
        "SELECT seq,(SELECT max(seq) FROM events),(SELECT value FROM meta WHERE key='now')
         FROM sqlite_sequence WHERE name='events'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
    )?;
    ensure!(seq == last, "Оборван журнал мира");
    if seq != w.journal_revision || clock.parse::<i64>()? != w.now.0 {
        return Ok(false);
    }
    verify(db, w)?;
    Ok(true)
}

fn read(db: &Connection, seq: i64) -> Result<Box<Record>> {
    let (minute, json): (i64, String) = db.query_row(
        "SELECT t,payload FROM events WHERE seq=?1 AND kind='payment' AND subject IS NULL",
        [seq],
        |r| Ok((r.get(0)?, r.get(1)?)),
    )?;
    let Event::Payment { record } = serde_json::from_str(&json)? else {
        anyhow::bail!("Нет квитанции №{seq}")
    };
    ensure!(
        record.command.expected_revision == seq - 1
            && record.command.expected_minute == minute
            && record.payload_version == 1,
        "Неверная ссылка на квитанцию №{seq}"
    );
    Ok(record)
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Boundary {
    BeforeCommit,
    AfterCommit,
}

impl Sim {
    /// Explicit opt-in only. On storage error reopen the DB and retry the
    /// identical command: no replacement key or optimistic success.
    pub fn confirm_payment(&mut self, host: &Admission<'_>, cmd: Command) -> Result<Reply> {
        self.payment_at(host, cmd, |_| {})
    }

    pub(super) fn payment_at(
        &mut self,
        host: &Admission<'_>,
        cmd: Command,
        hook: impl Fn(Boundary),
    ) -> Result<Reply> {
        let w = &self.world;
        let refuse = |reason| {
            Ok(Reply {
                accepted: false,
                reason,
                revision: w.journal_revision,
                event_refs: vec![],
                cost_minutes: 0,
                transaction_id: None,
                status: None,
                movement: Movement::default(),
            })
        };
        if host.active_world != cmd.world_id
            || host.actor != cmd.actor
            || cmd.terms.basis_ref.world_id != cmd.world_id
        {
            return refuse(Reason::WrongScope);
        }
        if !host.allowed || *host.terms != cmd.terms || host.operation != cmd.kind {
            return refuse(Reason::Denied);
        }
        let tx =
            Transaction::new_unchecked(self.store.payment_db(), TransactionBehavior::Immediate)?;
        if !current(&tx, w)? {
            return refuse(Reason::Stale);
        }
        if let Some(seq) = w
            .payments
            .scopes
            .get(&cmd.world_id)
            .and_then(|s| s.requests.get(&cmd.request_id))
        {
            let record = read(&tx, *seq)?;
            if record.command != cmd {
                return refuse(Reason::Conflict);
            }
            return Ok(record.reply());
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return refuse(Reason::Unavailable);
        }
        if !host.available {
            return refuse(Reason::Busy);
        }
        if cmd.terms.currency != self.pack.world.currency {
            return refuse(Reason::Invalid);
        }
        let next = w
            .journal_revision
            .checked_add(1)
            .context("Слишком длинный журнал")?;
        let at = w.now;
        let record = match cmd.plan(w, next, at) {
            Ok(r) => r,
            Err(reason) => return refuse(reason),
        };
        let answer = record.reply();
        let seal = w.payments.seal_after(&record);
        let ev = Event::Payment {
            record: Box::new(record),
        };
        ensure!(
            self.store.append(at, &ev)? == next,
            "Изменился номер проводки"
        );
        self.store.meta_set(KEY, &seal.to_string())?;
        hook(Boundary::BeforeCommit);
        tx.commit()?;
        hook(Boundary::AfterCommit);
        self.world.apply(at, &ev);
        self.stats.events += 1;
        Ok(answer)
    }

    /// Cash is the actual current account; rows are only the payment module's
    /// contributions. Rent, earnings and living costs are not checkout facts.
    /// No private text, other party's balance, actor or request key.
    pub fn payment_statement(
        &self,
        viewer: &Viewer<'_>,
        account: Account,
        before: Option<i64>,
        limit: usize,
    ) -> Result<Option<Statement>> {
        let w = &self.world;
        if !viewer.allowed || !token(viewer.active_world) || account.owner(w) != Some(viewer.actor)
        {
            return Ok(None);
        }
        ensure!(
            !w.payments.foreign_hold(viewer.active_world),
            "В исходном мире осталось удержание. Завершите его перед копированием"
        );
        let tx = self.store.payment_db().unchecked_transaction()?;
        ensure!(current(&tx, w)?, "Откройте актуальную копию мира");
        let mut out = Statement {
            account,
            currency: self.pack.world.currency.clone(),
            revision: w.journal_revision,
            spendable_minor: account.balance(w).context("Нет счёта")?,
            held_minor: 0,
            entries: vec![],
            next_before: None,
        };
        let Some(scope) = w.payments.scopes.get(viewer.active_world) else {
            return Ok(Some(out));
        };
        out.held_minor = scope
            .positions
            .values()
            .filter(|p| p.terms.payer == account && p.status == Status::Held)
            .try_fold(0_i64, |a, p| a.checked_add(p.terms.amount_minor))
            .context("Лимит удержаний")?;
        if let Some(page) = scope.pages.get(&account.key()) {
            let end = page.partition_point(|seq| *seq < before.unwrap_or(i64::MAX));
            let start = end.saturating_sub(limit.clamp(1, 100));
            for &seq in page[start..end].iter().rev() {
                let r = read(&tx, seq)?;
                ensure!(r.command.world_id == viewer.active_world, "Чужая квитанция");
                let cash_delta = r
                    .legs()
                    .into_iter()
                    .find(|(a, _)| *a == account)
                    .context("Чужой счёт")?
                    .1;
                out.entries.push(StatementLine {
                    seq,
                    at_minute: r.command.expected_minute,
                    transaction_id: r.transaction_id,
                    basis_ref: r.command.terms.basis_ref,
                    status: r.status,
                    cash_delta,
                    held_delta: if r.command.terms.payer == account {
                        r.movement.held_minor
                    } else {
                        0
                    },
                });
            }
            if start > 0 {
                out.next_before = Some(page[start])
            }
        }
        Ok(Some(out))
    }
}
