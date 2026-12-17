//! A confirmation is a pointer to the existing God event, never another cash entry.
//! Check the pointer before the revision: the original write advanced the revision.
use super::{Event, GodOp, ResidentId, Sim, uah_to_minor};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Confirmation {
    pub id: String,
    pub scope: String,
    pub revision: i64,
    pub minute: i64,
    pub digest: String,
}

#[derive(Serialize, Deserialize)]
struct Pointer {
    seq: i64,
    scope: String,
    revision: i64,
    digest: String,
    all: bool,
    wire: u64,
}

#[derive(Serialize)]
pub struct Receipt {
    pub seq: i64,
    pub touched: usize,
    pub date: String,
    pub replayed: bool,
    pub id: String,
}

pub enum Outcome {
    Done(Receipt),
    Invalid(String),
    Conflict,
    Stale,
}

pub struct Command {
    /// None means the original selector was "all", not an expanded list.
    pub targets: Option<Vec<ResidentId>>,
    pub ops: Vec<GodOp>,
    pub note: String,
    /// Extra check for wire-only changes (e.g. ignored fields). Never used to
    /// decide whether an operation already happened or in lieu of typed equality.
    pub wire: u64,
}

impl Sim {
    /// Opaque identity for an open save, stable through process restarts.
    /// Moving the database to a new location deliberately invalidates old drafts.
    pub fn god_revision(&self) -> Result<(String, i64)> {
        let (path, seq) = self.store.god_revision()?;
        Ok((format!("{path:016x}:{:016x}", self.world.seed), seq))
    }

    fn check_money(&self, ids: &[ResidentId], ops: &[GodOp]) -> Result<()> {
        ensure!(
            ids.len() <= 5000
                && ids.iter().collect::<BTreeSet<_>>().len() == ids.len()
                && ids.iter().all(|id| self.world.residents.contains_key(id)),
            "Проверьте выбор жителей"
        );
        self.validate_god(ids, ops)?;
        let mut changed = false;
        for op in ops {
            if let GodOp::SetCash { uah } | GodOp::AddCash { uah } = op {
                let cents = uah_to_minor(*uah);
                ensure!(
                    !changed
                        && uah.is_finite()
                        && cents.unsigned_abs() <= 9_007_199_254_740_991
                        && cents as f64 / 100. == *uah,
                    "Укажите одну сумму с точностью до копейки"
                );
                if matches!(op, GodOp::AddCash { .. }) {
                    ensure!(
                        ids.iter().all(|id| self.world.residents[id]
                            .cash_minor
                            .checked_add(cents)
                            .is_some()),
                        "Слишком большая сумма"
                    );
                }
                changed = true;
            }
        }
        ensure!(
            changed || ops.iter().any(|op| matches!(op, GodOp::Shock { .. })),
            "Нет изменения наличных"
        );
        Ok(())
    }

    pub fn confirm_god(&mut self, key: Confirmation, cmd: Command) -> Result<Outcome> {
        if key.id.len() != 32
            || !key
                .id
                .bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
        {
            return Ok(Outcome::Invalid(
                "Неверный идентификатор подтверждения".into(),
            ));
        }
        let lookup = format!("god-confirm:{}", key.id);
        let tx = self.store.confirmation_tx()?;
        let (scope, revision) = self.god_revision()?;
        if key.scope != scope {
            return Ok(Outcome::Stale);
        }
        let all = cmd.targets.is_none();
        if let Some(saved) = self.store.meta_get(&lookup)? {
            let p: Pointer = serde_json::from_str(&saved)?;
            let (minute, payload): (i64, String) = tx.query_row(
                "SELECT t,payload FROM events WHERE seq=?1 AND kind='god'",
                [p.seq],
                |row| Ok((row.get(0)?, row.get(1)?)),
            )?;
            let Event::God { targets, ops, note } = serde_json::from_str(&payload)? else {
                anyhow::bail!("invalid God confirmation pointer");
            };
            if p.scope != scope
                || p.revision != key.revision
                || key.minute != minute
                || p.digest != key.digest
                || p.wire != cmd.wire
                || p.all != all
                || cmd.targets.as_ref().is_some_and(|ids| ids != &targets)
                || cmd.ops != ops
                || cmd.note != note
            {
                return Ok(Outcome::Conflict);
            }
            return Ok(Outcome::Done(Receipt {
                seq: p.seq,
                touched: targets.len(),
                date: crate::time::SimTime(minute).date_string(),
                id: key.id,
                replayed: true,
            }));
        }

        let now = self.world.now;
        if self.store.external_change()?
            || key.revision != revision
            || key.minute != now.0
            || key.digest != format!("{:016x}", self.world.digest())
        {
            return Ok(Outcome::Stale);
        }
        let targets = cmd.targets.unwrap_or_else(|| self.world.alive_ids());
        if let Err(e) = self.check_money(&targets, &cmd.ops) {
            return Ok(Outcome::Invalid(e.to_string()));
        }

        let ev = Event::God {
            targets: targets.clone(),
            ops: cmd.ops,
            note: cmd.note,
        };
        let seq = self.store.append(now, &ev)?;
        // SQLite can report success but skip an INSERT (e.g. RAISE(IGNORE)).
        // Never acknowledge a stale last_insert_rowid or an absent index.
        ensure!(tx.changes() == 1 && seq > revision, "missing God event");
        let pointer = Pointer {
            seq,
            scope,
            revision,
            digest: key.digest,
            all,
            wire: cmd.wire,
        };
        let indexed = tx.execute(
            "INSERT INTO meta (key,value) VALUES (?1,?2)",
            [lookup, serde_json::to_string(&pointer)?],
        )?;
        ensure!(indexed == 1, "missing God confirmation");
        tx.commit()?;

        // Unlike emit (used inside simulation ticks), do not mutate memory until
        // the only event and its acknowledgement are both durable.
        self.world.apply(now, &ev);
        self.stats.events += 1;
        let touched = targets.len();
        for id in targets {
            self.sync_wake(id);
        }
        Ok(Outcome::Done(Receipt {
            seq,
            touched,
            date: now.date_string(),
            id: key.id,
            replayed: false,
        }))
    }
}
