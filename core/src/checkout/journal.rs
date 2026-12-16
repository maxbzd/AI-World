use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// Separate from the command. Only a deliberate local operator action is
/// implemented; no model-generated authority and no network endpoint.
#[derive(Clone, Copy)]
pub enum Access<'a> {
    Off,
    Observe,
    God {
        world_id: &'a str,
        actor: ResidentId,
    },
}
impl<'a> Access<'a> {
    fn identity(&self, sim: &Sim) -> std::result::Result<(&'a str, u32), Reason> {
        match *self {
            Access::Off => Err(Reason::Disabled),
            Access::God { world_id, actor }
                if sim.pack.world.currency == "UAH"
                    && sim.world.checkout.belongs(world_id)
                    && person(&sim.world, actor, sim.world.now) =>
            {
                Ok((world_id, actor))
            }
            _ => Err(Reason::Unavailable),
        }
    }
}

#[derive(Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub order_id: Option<i64>,
    pub state: Option<State>,
    pub total_minor: Option<i64>,
    pub amount_minor: i64,
    pub cost_minutes: u16,
}
impl Outcome {
    fn reply(reason: Reason, revision: i64) -> Self {
        Self {
            accepted: false,
            reason,
            event_refs: vec![],
            revision,
            order_id: None,
            state: None,
            total_minor: None,
            amount_minor: 0,
            cost_minutes: 0,
        }
    }
    fn receipt(reason: Reason, seq: i64, w: &World, id: i64) -> Self {
        let order = &w.checkout.orders[&id];
        Self {
            accepted: true,
            event_refs: vec![seq],
            order_id: Some(id),
            state: Some(order.state(w.now.0)),
            total_minor: Some(order.terms.total_minor),
            ..Self::reply(reason, w.journal_revision)
        }
    }
}
fn tip(db: &Connection) -> Result<(i64, i64)> {
    let (seq, tail, now): (i64, i64, String) = db.query_row(
        "SELECT seq,(SELECT MAX(seq) FROM events),value FROM sqlite_sequence,meta
       WHERE name='events' AND key='now'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
    )?;
    ensure!(seq == tail, "incomplete checkout journal");
    Ok((seq, now.parse()?))
}
fn current(sim: &Sim) -> Result<()> {
    let w = &sim.world;
    ensure!(
        sim.store.meta_get("studio")?.as_deref() != Some("pending")
            && w.checkout.last_minute <= w.now.0
            && tip(sim.store.checkout_connection()?)? == (w.journal_revision, w.now.0),
        "stale or incomplete checkout world"
    );
    w.checkout.verify(&sim.store)
}

impl Sim {
    /// A refusal (inner Err) is not a failed DB operation (outer Err).
    pub fn checkout_preview(
        &self,
        access: Access<'_>,
        source: &dyn Source,
        cart: &Cart,
    ) -> Result<std::result::Result<Quote, Reason>> {
        let (world_id, buyer) = match access.identity(self) {
            Ok(x) => x,
            Err(reason) => return Ok(Err(reason)),
        };
        let w = &self.world;
        current(self)?;
        if let Err(reason) = cart.validate(w.journal_revision) {
            return Ok(Err(reason));
        }
        let quote = source
            .snapshot(w, world_id, buyer, cart, w.now)
            .ok_or(Reason::Unavailable)
            .and_then(|snap| snap.evaluate(w, world_id, buyer, cart, w.now));
        current(self)?;
        Ok(quote)
    }
    /// One buyer's private receipt. Historical terms are never a payment authorization.
    pub fn checkout_order(&self, access: Access<'_>, id: i64) -> Result<Option<Order>> {
        let Ok((_, buyer)) = access.identity(self) else {
            return Ok(None);
        };
        current(self)?;
        Ok(self.world.checkout.view(buyer, id, self.world.now.0))
    }

    /// Recover the last page of one's own orders after losing a response
    /// (or the entire client-side cart). Exclusive seq cursor, newest first.
    pub fn checkout_orders(&self, access: Access<'_>, before: Option<i64>) -> Result<Vec<Order>> {
        let Ok((_, buyer)) = access.identity(self) else {
            return Ok(vec![]);
        };
        current(self)?;
        let book = &self.world.checkout;
        Ok(book
            .orders
            .range(..before.unwrap_or(i64::MAX))
            .rev()
            .filter_map(|(&id, _)| book.view(buyer, id, self.world.now.0))
            .take(32)
            .collect())
    }

    /// Re-read authoritative supply under the R6 write lock. No public JSON
    /// field can assert stock, the linked form's status, or host permissions.
    pub fn checkout_command(
        &mut self,
        access: Access<'_>,
        source: &dyn Source,
        c: Command,
    ) -> Result<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let reject = |reason| Ok(Outcome::reply(reason, rev));
        let (world_id, buyer) = match access.identity(self) {
            Ok(x) => x,
            Err(reason) => return reject(reason),
        };
        if c.world_id != world_id || c.actor != buyer {
            return reject(Reason::Unavailable);
        }
        if !key(&c.request_id) {
            return reject(Reason::Invalid);
        }
        let tx = Transaction::new_unchecked(
            self.store.checkout_connection()?,
            TransactionBehavior::Immediate,
        )?;
        let (seq, minute) = tip(&tx)?;
        if (seq, minute) != (rev, w.now.0) || minute < w.checkout.last_minute {
            return Ok(Outcome::reply(Reason::Stale, seq));
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return reject(Reason::Unavailable);
        }
        w.checkout.verify(&self.store)?;
        if let Some((seq, hash)) = w.checkout.receipt(&c) {
            let (minute, payload): (i64, String) = tx.query_row(
                "SELECT t,payload FROM events WHERE seq=? AND kind='checkout' AND subject IS NULL",
                [seq],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )?;
            let Event::Checkout { record } = serde_json::from_str(&payload)? else {
                anyhow::bail!("invalid checkout replay")
            };
            ensure!(
                record.command.expected_revision == seq - 1
                    && record.command.expected_minute == minute
                    && record.fingerprint() == hash,
                "invalid checkout receipt"
            );
            if record.command != c {
                return reject(Reason::Conflict);
            }
            return Ok(Outcome::receipt(Reason::Replayed, seq, w, c.order_id()));
        }
        if (c.expected_revision, c.expected_minute) != (rev, minute) {
            return reject(Reason::Stale);
        }
        let witness = match &c.action {
            Action::Reserve { quote } => {
                let cart = quote.cart();
                if let Err(reason) = cart.validate(rev) {
                    return reject(reason);
                }
                let Some(snap) = source.snapshot(w, world_id, buyer, &cart, w.now) else {
                    return reject(Reason::Unavailable);
                };
                Some(snap)
            }
            Action::Cancel { .. } => None,
        };
        let record = Record {
            payload_version: 1,
            command: c,
            witness,
        };
        if let Err(reason) = record.validate(w, w.now) {
            return reject(reason);
        }
        let order_id = record.command.order_id();
        let seal = w.checkout.next_seal(&record);
        let event = Event::Checkout {
            record: Box::new(record),
        };
        let at = w.now;
        let seq = self.store.append(at, &event)?;
        ensure!(seq == rev + 1, "unexpected checkout seq");
        self.store.meta_set(SEAL, &seal.to_string())?;
        tx.commit()?;
        self.world.apply(at, &event);
        self.stats.events += 1;
        Ok(Outcome::receipt(
            Reason::Applied,
            seq,
            &self.world,
            order_id,
        ))
    }
}
