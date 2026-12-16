use super::*;
use crate::{events::Event, sim::Sim, store::Store};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// Chosen explicitly by the local operator, never made from untrusted input.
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
    fn authorize(self, sim: &Sim) -> std::result::Result<(&'a str, u32), Reason> {
        match self {
            Self::Off => Err(Reason::Disabled),
            Self::God { world_id, actor }
                if sim.pack.world.currency == "UAH"
                    && sim.world.delivery.belongs(world_id)
                    && person(&sim.world, actor, sim.world.now).is_some() =>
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
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub amount_minor: i64,
    pub cost_minutes: i64,
}
impl Outcome {
    fn reply(revision: i64, reason: Reason) -> Self {
        Self {
            accepted: false,
            reason,
            revision,
            event_refs: vec![],
            amount_minor: 0,
            cost_minutes: 0,
        }
    }
    fn receipt(revision: i64, reason: Reason, seq: i64, cost_minutes: i64) -> Self {
        Self {
            accepted: true,
            event_refs: vec![seq],
            cost_minutes,
            ..Self::reply(revision, reason)
        }
    }
}

fn tip(db: &Connection) -> Result<(i64, i64)> {
    let (tail,last,now):(i64,i64,String)=db.query_row(
        "SELECT seq, (SELECT max(seq) FROM events), value FROM sqlite_sequence,meta WHERE name='events' AND key='now'",
        [],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    ensure!(tail == last, "incomplete delivery world");
    Ok((tail, now.parse()?))
}

impl Book {
    pub(crate) fn verify(&self, store: &Store) -> Result<()> {
        let seal = store.meta_get(SEAL)?;
        let expected = (!self.is_empty()).then(|| self.seal.to_string());
        ensure!(seal == expected, "Повреждён журнал доставки");
        if !self.is_empty() {
            let now = store.meta_get("now")?.and_then(|s| s.parse::<i64>().ok());
            ensure!(now.is_some_and(|t| t >= self.last), "Часы отстают от рейса");
        }
        Ok(())
    }
}

impl Sim {
    fn current_delivery(&self) -> Result<()> {
        let w = &self.world;
        ensure!(
            tip(self.store.delivery_db()?)? == (w.journal_revision, w.now.0)
                && w.now.0 >= w.delivery.last
                && self.store.meta_get("studio")?.as_deref() != Some("pending"),
            "Перечитайте сохранение"
        );
        w.delivery.verify(&self.store)
    }
    /// The buyer never receives a courier's schedule or private address.
    pub fn delivery_order(&self, access: Access<'_>, id: i64) -> Result<Option<View>> {
        let Ok((_, actor)) = access.authorize(self) else {
            return Ok(None);
        };
        self.current_delivery()?;
        Ok(self
            .world
            .delivery
            .parcels
            .get(&id)
            .filter(|p| p.order.buyer == actor)
            .map(|p| p.view(&self.world)))
    }
    /// Only one's own current assignment, including the way back.
    pub fn delivery_trip(&self, access: Access<'_>) -> Result<Option<Trip>> {
        let Ok((_, actor)) = access.authorize(self) else {
            return Ok(None);
        };
        self.current_delivery()?;
        Ok(self
            .world
            .delivery
            .trips
            .get(&actor)
            .filter(|x| x.end > self.world.now.0)
            .copied())
    }
    pub fn delivery_command(
        &mut self,
        access: Access<'_>,
        source: &dyn Source,
        c: Command,
    ) -> Result<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let reject = |reason| Ok(Outcome::reply(rev, reason));
        let (world, actor) = match access.authorize(self) {
            Ok(a) => a,
            Err(e) => return reject(e),
        };
        if c.actor != actor || c.world_id != world {
            return reject(Reason::Unavailable);
        }
        if !key(&c.request_id) {
            return reject(Reason::Invalid);
        }
        let tx =
            Transaction::new_unchecked(self.store.delivery_db()?, TransactionBehavior::Immediate)?;
        let at = w.now;
        let (seq, now) = tip(&tx)?;
        if (seq, now) != (rev, at.0) || now < w.delivery.last {
            return Ok(Outcome::reply(seq, Reason::Stale));
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return reject(Reason::Unavailable);
        }
        w.delivery.verify(&self.store)?;
        if let Some(seq) = w.delivery.receipt(&c) {
            let (t, payload): (i64, String) = tx.query_row(
                "SELECT t,payload FROM events WHERE seq=? AND kind='delivery' AND subject IS NULL",
                [seq],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )?;
            let Event::Delivery { record } = serde_json::from_str(&payload)? else {
                anyhow::bail!("wrong receipt")
            };
            ensure!(
                record.command.expected_revision == seq - 1 && t == record.command.expected_minute,
                "broken receipt"
            );
            if record.command != c {
                return reject(Reason::Conflict);
            }
            return Ok(Outcome::receipt(rev, Reason::Replayed, seq, 0));
        }
        if (c.expected_revision, c.expected_minute) != (rev, now) {
            return reject(Reason::Stale);
        }
        let Some(m) = source.settled(w, world, c.order_id) else {
            return reject(Reason::Unavailable);
        };
        if m.world_id != world
            || m.order_id != c.order_id
            || (actor != m.buyer
                && (m.method != Method::LocalDelivery
                    || !matches!(c.action, Action::Depart | Action::NoAccess)
                    || !source.may_carry(w, &m, actor)))
        {
            return reject(Reason::Unavailable);
        }
        let input = if c.action == Action::Cancel && !w.delivery.parcels.contains_key(&c.order_id) {
            // The customer may have moved since settlement. Do not require
            // packing, a deliverable address or new terms in order to cancel.
            Some(&m)
        } else if c.action == Action::Pack {
            let valid = |d: &String| {
                self.pack
                    .city(&m.city)
                    .is_some_and(|x| x.districts.contains(d))
                    || (self.pack.world.home_city == m.city
                        && self.pack.world.district.iter().any(|x| x.id == *d))
            };
            if !valid(&m.home) || !valid(&m.warehouse) {
                return reject(Reason::Address);
            }
            Some(&m)
        } else {
            if w.delivery
                .parcels
                .get(&c.order_id)
                .is_none_or(|p| p.order != m)
            {
                return reject(Reason::Unavailable);
            }
            None
        };
        let record = match Record::plan(w, &c, at, input) {
            Ok(r) => r,
            Err(e) => return reject(e),
        };
        if record.categories.iter().any(|category| {
            !self.pack.category(category).is_some_and(|c| {
                c.leaf && matches!(c.unit.as_str(), "item" | "pair" | "set" | "pack")
            })
        }) {
            return reject(Reason::Unavailable);
        }
        let cost = record.trip.map_or(
            i64::from(
                matches!(c.action, Action::Receive | Action::Refuse)
                    && m.method == Method::LocalDelivery,
            ),
            |r| r.end - r.start,
        );
        let seal = record.seal(w.delivery.seal);
        let event = Event::Delivery {
            record: Box::new(record),
        };
        let seq = self.store.append(at, &event)?;
        ensure!(seq == rev + 1, "unexpected delivery seq");
        self.store.meta_set(SEAL, &seal.to_string())?;
        tx.commit()?;
        self.world.apply(at, &event);
        self.stats.events += 1;
        Ok(Outcome::receipt(seq, Reason::Applied, seq, cost))
    }
}
