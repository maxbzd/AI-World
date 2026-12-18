use super::*;
use crate::{
    rng::{fnv1a, mix},
    sim::Sim,
    store::Store,
};
use rusqlite::{Connection, OptionalExtension, Transaction, TransactionBehavior};
use serde_json::{Value, json};

pub(crate) const SEAL: &str = "food.v1.seal";

/// Supplied separately by the trusted owner host, never decoded from a model.
#[derive(Clone, Copy, Debug)]
pub enum Access<'a> {
    Off,
    Observe,
    God { world_id: &'a str, actor: u32 },
}

impl<'a> Access<'a> {
    fn authorize(self, w: &World) -> Result<(&'a str, u32)> {
        let Self::God { world_id, actor } = self else {
            anyhow::bail!("Только явное вмешательство владельца")
        };
        ensure!(
            valid_key(world_id)
                && w.food.initial_seed.is_none_or(|seed| seed == w.seed)
                && w.food.id.as_deref().is_none_or(|id| id == world_id),
            "Другой мир"
        );
        person(w, actor, w.now)?;
        Ok((world_id, actor))
    }
}

#[derive(Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: String,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    // Incremental cost of this call, never of a replayed command.
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub receipt: Option<Receipt>,
}

impl Outcome {
    fn denied(reason: &str, revision: i64) -> Self {
        Self {
            accepted: false,
            reason: reason.into(),
            revision,
            event_refs: vec![],
            cost_minutes: 0,
            amount_minor: 0,
            receipt: None,
        }
    }
    fn event(record: &Record, revision: i64, replay: bool) -> Self {
        Self {
            accepted: true,
            reason: if replay { "replayed" } else { "applied" }.into(),
            revision,
            event_refs: vec![record.request.expected_revision + 1],
            cost_minutes: if replay {
                0
            } else {
                record.receipt.cost_minutes
            },
            amount_minor: if replay {
                0
            } else {
                record.receipt.charged_minor
            },
            receipt: Some(record.receipt.clone()),
        }
    }
}

impl Book {
    // Accidental corruption check; this is not authentication against a save editor.
    pub(super) fn chain(&self, r: &Record) -> u64 {
        mix(
            self.seal,
            fnv1a(&serde_json::to_vec(r).expect("plain receipt")),
        )
    }
    pub(crate) fn verify(&self, seal: Option<&str>, now: SimTime) -> Result<()> {
        ensure!(
            self.last <= now.0
                && match self.id {
                    Some(_) => seal == Some(format!("{:016x}", self.seal).as_str()),
                    None => seal.is_none(),
                },
            "Повреждён журнал заказов"
        );
        Ok(())
    }
}

fn tip(db: &Connection) -> Result<(i64, i64)> {
    let (seq, clock, tail): (i64, String, i64) = db.query_row(
        "SELECT seq,value,(SELECT MAX(seq) FROM events) FROM sqlite_sequence,meta
         WHERE name='events' AND key='now'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
    )?;
    ensure!(seq == tail, "Повреждена граница журнала");
    Ok((seq, clock.parse()?))
}

fn check(store: &Store, w: &World) -> Result<()> {
    ensure!(
        store.meta_get("studio")?.as_deref() != Some("pending"),
        "Мир ещё не запущен"
    );
    w.food.verify(store.meta_get(SEAL)?.as_deref(), w.now)
}

impl Sim {
    /// Only public offerings, the active buyer's own orders and the owner's
    /// own eligible dishes. No address, names of other buyers or worker IDs.
    pub fn food_menu(&self, access: Access<'_>) -> Result<Value> {
        let w = &self.world;
        let (world_id, actor) = access.authorize(w)?;
        ensure!(self.pack.world.currency == "UAH", "Только UAH");
        let tx = Transaction::new_unchecked(self.store.food_db()?, TransactionBehavior::Deferred)?;
        let book = &w.food;
        let t = w.now;
        ensure!(tip(&tx)? == (book.revision, t.0), "Обновите состояние мира");
        check(&self.store, w)?;
        let a = &w.residents[&actor];
        let mut offers = Vec::new();
        let mut stock = Vec::new();
        let mut orders = Vec::new();
        for b in w.businesses.values().filter(|b| {
            b.owner == actor && b.city == a.city && b.open && b.archetype == "food_venue"
        }) {
            for p in &b.products {
                if venue(w, b.id, p.id, t).is_ok() {
                    stock.push(json!({"business":b.id,"product":p.id,"name":p.name,
                        "price_minor":sticker(p,&self.pack,t),"sales_month":b.sales_month,"cash_minor":b.cash_minor}));
                }
            }
        }
        for (&seq, l) in &book.lots {
            if l.city != a.city || current(w, l, t).is_err() {
                continue;
            }
            let (b, p) = venue(w, l.business, l.product, t)?;
            let leg = if a.district == l.district { 15 } else { 50 };
            let fee = 100 * leg;
            let ready = book.ready(l, t);
            offers.push(
                json!({"lot":seq,"business":b.id,"restaurant":b.name,"district":l.district,
                "product":p.id,"dish":p.name,"stock":book.remaining(seq,t),
                "pickup_minor":l.price_minor,"delivery_minor":l.price_minor+fee,
                "courier_fee_minor":fee,"start_if_paid_now":book.start(l,t),
                "ready_if_paid_now":ready,"delivery_eta":ready+leg,"pickup_return":ready+2*leg+5,
                "closes":l.closes,"kitchen_can_finish":ready<l.closes}),
            );
        }
        let invitations: Vec<_> = book
            .orders
            .iter()
            .rev()
            .filter(|(_, o)| o.invited == Some(actor) && o.held(t.0) && o.courier.is_none())
            .take(30)
            .map(|(&id, o)| {
                let l = &book.lots[&o.lot];
                json!({"order_id":id,"business":l.business,"expires":o.created+15,
                    "courier_minor":o.fee(l),"round_trip":2*o.leg(l)+5})
            })
            .collect();
        for (&id, o) in book
            .orders
            .iter()
            .rev()
            .filter(|(_, o)| o.buyer == actor)
            .take(30)
        {
            let l = &book.lots[&o.lot];
            let status = if o.cancelled {
                "cancelled"
            } else if o.eaten.is_some() {
                "eaten"
            } else if let Some((_, p)) = &o.paid {
                if t.0 > p.ready_minute.unwrap() + 180 {
                    "spoiled"
                } else if t.0 >= p.arrival_minute.unwrap() {
                    "arrived"
                } else if t.0 >= p.ready_minute.unwrap() {
                    "travelling"
                } else if t.0 >= p.kitchen_start_minute.unwrap() {
                    "kitchen"
                } else {
                    "queued"
                }
            } else if !o.held(t.0) {
                "expired"
            } else if o.method == Method::Delivery && o.courier.is_none() {
                "no_courier"
            } else {
                "reserved"
            };
            orders.push(
                json!({"order_id":id,"lot":o.lot,"platform":o.platform,"method":o.method,
                "state":status,"total_minor":l.price_minor+o.fee(l),"expires":o.created+15,
                "ready_if_paid_now":o.held(t.0).then(||book.ready(l,t)),
                "payment":o.paid.as_ref().map(|(_,r)|r),"eaten_ref":o.eaten}),
            );
        }
        Ok(
            json!({"simulation":"AI World · вмешательство владельца","world_id":world_id,
            "services":[{"name":"Glovo","platform":Platform::Glovo,"wait_limit":Platform::Glovo.wait_limit()},
                        {"name":"Wolt","platform":Platform::Wolt,"wait_limit":Platform::Wolt.wait_limit()}],
            "actor":actor,"seed":w.seed,"revision":book.revision,"now_minute":t.0,"currency":"UAH",
            "cash_minor":a.cash_minor,"hunger":book.hunger(actor,t),"energy":a.body.energy,"mood":a.body.mood,
            "busy_until":book.resume(actor,t).0,"stockable":stock,"menu":offers,"orders":orders,"invitations":invitations}),
        )
    }

    pub fn food_command(&mut self, access: Access<'_>, q: Request) -> Result<Outcome> {
        let w = &self.world;
        let book = &w.food;
        let rev = book.revision;
        if !matches!(access.authorize(w),Ok((world,actor))if world==q.world_id && actor==q.actor) {
            return Ok(Outcome::denied("Нет доступа", 0));
        }
        let tx = Transaction::new_unchecked(self.store.food_db()?, TransactionBehavior::Immediate)?;
        let (head, minute) = tip(&tx)?;
        if (head, minute) != (rev, w.now.0) {
            return Ok(Outcome::denied("Перечитайте сохранение", head));
        }
        check(&self.store, w)?;
        if let Some(r) = book.receipts.get(&q.request_id) {
            if q != r.request {
                return Ok(Outcome::denied("Ключ уже использован", rev));
            }
            let payload:String=tx.query_row(
                "SELECT payload FROM events WHERE seq=?1 AND t=?2 AND kind='food_v1' AND subject IS NULL",
                (q.expected_revision+1,q.expected_minute),|row|row.get(0))?;
            ensure!(
                matches!(serde_json::from_str::<Event>(&payload)?,Event::FoodV1{record} if *record==*r),
                "Квитанция изменилась"
            );
            return Ok(Outcome::event(r, rev, true));
        }
        let receipt = match q
            .price(w, &self.pack, w.now)
            .and_then(|_| plan(w, w.now, &q))
        {
            Ok(r) => r,
            Err(e) => return Ok(Outcome::denied(&e.to_string(), rev)),
        };
        let record = Record {
            payload_version: 1,
            request: q,
            receipt,
        };
        let seal = format!("{:016x}", book.chain(&record));
        let result = Outcome::event(&record, rev + 1, false);
        let event = Event::FoodV1 {
            record: Box::new(record),
        };
        ensure!(
            self.store.append(w.now, &event)? == rev + 1,
            "Граница журнала изменилась"
        );
        self.store.meta_set(SEAL, &seal)?;
        // A storage adapter can skip a write without returning an SQL error.
        // Do not acknowledge a charge until both halves are readable in this transaction.
        let stored: Option<String> = tx.query_row(
            "SELECT payload FROM events WHERE seq=?1 AND t=?2 AND kind='food_v1' AND subject IS NULL",
            (rev + 1, w.now.0), |row| row.get(0)
        ).optional()?;
        ensure!(
            tip(&tx)? == (rev + 1, w.now.0)
                && self.store.meta_get(SEAL)?.as_deref() == Some(seal.as_str())
                && stored.as_deref() == Some(serde_json::to_string(&event)?.as_str()),
            "Заказ не сохранён целиком"
        );
        tx.commit()?;
        self.stats.events += 1;
        self.world.apply(self.world.now, &event);
        Ok(result)
    }
}
