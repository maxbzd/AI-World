use super::*;
use crate::{payments, sim::Sim};
use anyhow::{Result, ensure};
use rusqlite::{Connection, OptionalExtension, Transaction, TransactionBehavior};

const KEY: &str = "advertising.v1.seal";

pub(crate) fn verify(db: &Connection, w: &World) -> Result<()> {
    let saved: Option<String> = db
        .query_row("SELECT value FROM meta WHERE key=?1", [KEY], |r| r.get(0))
        .optional()?;
    ensure!(
        w.advertising.pending.is_empty()
            && saved
                == (!w.advertising.requests.is_empty()).then(|| w.advertising.seal.to_string()),
        "Нарушена целостность рекламных событий"
    );
    Ok(())
}

impl Record {
    fn reply(&self) -> Reply {
        let seq = self.command.expected_revision + 1;
        let end = seq + self.payments.len() as i64;
        let mut result = Reply {
            accepted: true,
            reason: "committed".into(),
            revision: end,
            event_refs: (seq..=end).collect(),
            cost_minutes: 0,
            read_minutes: if let Action::Read { minutes, .. } = self.command.action {
                minutes
            } else {
                0
            },
            sponsor_delta_minor: 0,
            reader_delta_minor: 0,
            author_delta_minor: 0,
        };
        for p in &self.payments {
            let amount = p.terms.amount_minor;
            match p.kind {
                Operation::Hold => result.sponsor_delta_minor -= amount,
                Operation::Cancel { .. } => result.sponsor_delta_minor += amount,
                Operation::Capture { .. } => result.author_delta_minor += amount,
                Operation::Pay => {
                    result.sponsor_delta_minor += amount;
                    result.reader_delta_minor -= amount;
                }
                Operation::Refund { .. } => unreachable!("not a campaign action"),
            }
        }
        result
    }
}

impl Sim {
    /// Not invoked from normal R6 or HTTP. A refusal changes nothing. A
    /// storage error is ambiguous: reopen and submit the *same* request.
    pub fn sponsor(&mut self, host: &Admission<'_>, cmd: &Command) -> Result<Reply> {
        let w = &self.world;
        let reject = |why: &str| {
            Ok(Reply {
                accepted: false,
                reason: why.into(),
                revision: w.journal_revision,
                event_refs: vec![],
                cost_minutes: 0,
                read_minutes: 0,
                sponsor_delta_minor: 0,
                reader_delta_minor: 0,
                author_delta_minor: 0,
            })
        };
        if host.active_world != cmd.world_id
            || host.actor != cmd.actor
            || !host.allowed
            || host.confirmed != cmd
        {
            return reject("denied");
        }
        let db = self.store.payment_db();
        let tx = Transaction::new_unchecked(db, TransactionBehavior::Immediate)?;
        if !payments::ad_current(&tx, w)? {
            return reject("stale");
        }
        verify(&tx, w)?;
        if self.store.meta_get("studio")?.as_deref() == Some("pending")
            || self.pack.world.currency != "UAH"
        {
            return reject("unavailable");
        }
        if let Some((seq, hash)) = w.advertising.requests.get(&cmd.key()) {
            let raw:String=tx.query_row("SELECT payload FROM events WHERE seq=?1 AND kind='advertising' AND subject IS NULL",
                [seq],|r|r.get(0))?;
            let Event::Advertising { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("Нет квитанции рекламы №{seq}")
            };
            ensure!(
                crate::rng::fnv1a(&serde_json::to_vec(&record)?) == *hash,
                "Изменена квитанция №{seq}"
            );
            if record.command != *cmd {
                return reject("conflict");
            }
            return Ok(record.reply());
        }
        if let Err(why) = cmd.access(host, w) {
            return reject(why);
        }
        let seq = w.journal_revision + 1;
        let record = match cmd.plan(w, seq, w.now) {
            Ok(r) => r,
            Err(why) => return reject(why),
        };
        let answer = record.reply();
        // No mutation of the live world before COMMIT. Stage #142 on a
        // scratch fold, including *each* preceding hold and its balance impact.
        let mut next = w.clone();
        let at = w.now;
        let event = Event::Advertising {
            record: Box::new(record),
        };
        ensure!(
            self.store.append(at, &event)? == seq,
            "Сменилась позиция заявки"
        );
        next.apply(at, &event);
        while let Some(bill) = next.advertising.pending.front() {
            let n = next.journal_revision + 1;
            let payment = match bill.plan(&next, n, at) {
                Ok(r) => r,
                Err(reason) => return reject(&format!("payment:{reason:?}")),
            };
            let ev = Event::Payment {
                record: Box::new(payment),
            };
            check(&next, n, at, &ev)?;
            ensure!(self.store.append(at, &ev)? == n, "Сменилась позиция оплаты");
            next.apply(at, &ev);
            ensure!(next.journal_revision == n, "Оплата не применена");
        }
        ensure!(
            next.journal_revision == answer.revision,
            "Оборвана операция"
        );
        if answer.revision > seq {
            self.store
                .meta_set("payments.v1.seal", &next.payments.ad_seal().to_string())?;
        }
        self.store
            .meta_set(KEY, &next.advertising.seal.to_string())?;
        tx.commit()?;
        self.world = next;
        self.stats.events += answer.event_refs.len() as u64;
        Ok(answer)
    }
}
