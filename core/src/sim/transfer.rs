//! Explicit delivery boundary for tools operating on a paused saved world. No global
//! amount/time deduplication. The caller assigns ONE ID per confirmation and retains it.
use super::*;
use anyhow::{Context, ensure};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct TransferIntent {
    pub scope: String,
    pub intent: String,
    pub from: ResidentId,
    pub to: ResidentId,
    pub amount_minor: i64,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct TransferReceipt {
    pub command: TransferIntent,
    pub event_seq: i64,
    pub result: ResolvedAction,
}

impl TransferIntent {
    fn read(&self, s: &Store, key: &str) -> Result<Option<TransferReceipt>> {
        let Some((seq, event)) = s.transfer_event(key)? else {
            return Ok(None);
        };
        let Event::ActionResolved {
            id,
            intent,
            mut actions,
        } = event
        else {
            bail!("invalid transfer receipt")
        };
        ensure!(
            intent == "ordinary_transfer_v1" && actions.len() == 1,
            "invalid transfer receipt"
        );
        let result = actions.pop().unwrap();
        ensure!(
            id == self.from
                && result.primitive
                    == (Primitive::Transfer {
                        to: self.to,
                        amount_minor: self.amount_minor
                    }),
            "intent conflict: sender, recipient or amount differs"
        );
        // The receipt is the actual event. Never acknowledge a projection
        // with a missing credit, wrong payer or extra monetary effect.
        let cash: Vec<_> = result
            .effects
            .iter()
            .filter_map(|(who, d)| {
                if let Delta::Cash { amount } = d {
                    Some((*who, *amount))
                } else {
                    None
                }
            })
            .collect();
        let sums_match = if result.ok {
            self.from != self.to
                && self.amount_minor > 0
                && cash
                    == [
                        (self.from, -self.amount_minor),
                        (self.to, self.amount_minor),
                    ]
        } else {
            cash.is_empty()
        };
        ensure!(sums_match, "unbalanced transfer receipt");
        Ok(Some(TransferReceipt {
            command: self.clone(),
            event_seq: seq,
            result,
        }))
    }
}

impl Sim {
    fn open_for_transfer(db: &Path, pack: Pack, brain: Brain) -> Result<Self> {
        // Acquire the write lock BEFORE the snapshot (otherwise two different payments
        // might both spend the same opening balance). Dropping this private Sim on any
        // error rolls back both the event and tag, without leaking dirty in-memory state.
        let store = Store::open(db)?;
        store.lock_transfer()?;
        ensure!(
            store.meta_get("studio")?.as_deref() != Some("pending"),
            "finish the studio roster first"
        );
        Self::replay_store(store, pack, brain, true)
    }

    pub fn transfer_scope(db: &Path, pack: Pack, brain: Brain) -> Result<String> {
        let sim = Self::open_for_transfer(db, pack, brain)?;
        let scope = sim.store.transfer_scope(db, true)?;
        sim.store.commit()?;
        Ok(scope)
    }

    pub fn submit_transfer(
        db: &Path,
        pack: Pack,
        brain: Brain,
        req: &TransferIntent,
    ) -> Result<TransferReceipt> {
        ensure!(
            (1..=128).contains(&req.intent.len())
                && req
                    .intent
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b)),
            "invalid intent ID"
        );
        let mut sim = Self::open_for_transfer(db, pack, brain)?;
        ensure!(
            sim.store.transfer_scope(db, false)? == req.scope,
            "intent belongs to another world"
        );
        let key = format!("{}:{}", req.scope, req.intent);
        if let Some(result) = req.read(&sim.store, &key)? {
            return Ok(result);
        }
        let from = sim
            .world
            .residents
            .get(&req.from)
            .filter(|r| r.alive)
            .context("sender not living")?;
        if req.amount_minor > 0 && req.amount_minor <= from.cash_minor && req.to != req.from {
            if let Some(to) = sim.world.residents.get(&req.to).filter(|r| r.alive) {
                ensure!(
                    to.cash_minor.checked_add(req.amount_minor).is_some(),
                    "recipient balance overflow"
                );
            }
        }
        let op = Primitive::Transfer {
            to: req.to,
            amount_minor: req.amount_minor,
        };
        let mut receipt = None;
        sim.act_now_before_commit(
            req.from,
            "ordinary_transfer_v1",
            vec![op],
            sim.world.now,
            |store| {
                store.tag_transfer(&key)?;
                receipt = Some(req.read(store, &key)?.context("missing transfer event")?);
                Ok(())
            },
        )?;
        receipt.context("missing committed transfer")
    }
}
