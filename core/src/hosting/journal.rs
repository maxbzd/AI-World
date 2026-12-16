//! A trusted game host must resolve the visible target and authorize the
//! principal independently of Request. A grant is not client input.
use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result as EngineResult, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Principal {
    Resident(u32),
    /// Only a trusted aggregate from the simulation may use Demand.
    Meter,
    Observer,
}

#[derive(Debug, Clone, Copy)]
pub struct Grant<'a> {
    pub world_id: &'a str,
    pub principal: Principal,
    pub revision: i64,
    pub minute: i64,
    pub site_id: u64,
    pub owner_id: u32,
    pub version: u64,
}

#[derive(Default, Debug, Clone, Copy)]
pub enum Access<'a> {
    #[default]
    Disabled,
    Authorized(Grant<'a>),
}

#[derive(Debug, Clone, Copy, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Partial,
    Replayed,
    Disabled,
    Stale,
    Conflict,
    Unavailable,
    Invalid,
    InsufficientFunds,
    QuoteChanged,
    Overloaded,
    Expired,
    Busy,
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: u16,
    pub amount_minor: i64,
    pub served: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub delivery: Option<Delivery>,
}

impl Outcome {
    fn refused(reason: Reason, revision: i64) -> Self {
        Self {
            accepted: false,
            reason,
            event_refs: vec![],
            revision,
            cost_minutes: 0,
            amount_minor: 0,
            served: 0,
            delivery: None,
        }
    }
}

impl Grant<'_> {
    fn valid(&self, w: &World) -> bool {
        token(self.world_id, false)
            && (1..=MAX as u64).contains(&self.site_id)
            && (1..=MAX as u64).contains(&self.version)
            && self.revision == w.journal_revision
            && self.minute == w.now.0
            && w.residents.get(&self.owner_id).is_some_and(|x| x.alive)
            && match self.principal {
                Principal::Resident(id) => w.residents.get(&id).is_some_and(|x| x.alive),
                _ => true,
            }
    }

    fn permits(&self, r: &Request) -> bool {
        self.world_id == r.world_id
            && self.site_id == r.site_id
            && self.version == r.version
            && match self.principal {
                Principal::Resident(id) => {
                    r.actor == Some(id) && !matches!(r.action, Action::Demand { .. })
                }
                Principal::Meter => r.actor.is_none() && matches!(r.action, Action::Demand { .. }),
                Principal::Observer => false,
            }
    }
}

fn snapshot(conn: &Connection) -> EngineResult<(i64, i64)> {
    let (seq, mark, clock): (i64,i64,String) = conn.query_row(
        "SELECT (SELECT MAX(seq) FROM events),seq,value FROM sqlite_sequence,meta WHERE name='events' AND key='now'",
        [], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?)),
    )?;
    ensure!(seq == mark, "hosting: interrupted journal");
    Ok((seq, clock.parse()?))
}

impl Sim {
    /// Pure read. A stale host must reload rather than expose a former owner's order.
    pub fn hosting_view(
        &self,
        access: Access<'_>,
        order_id: Option<i64>,
    ) -> EngineResult<Option<View>> {
        let Access::Authorized(g) = access else {
            return Ok(None);
        };
        if !g.valid(&self.world)
            || snapshot(self.store.hosting_connection()?)? != (g.revision, g.minute)
            || self.store.meta_get("studio")?.as_deref() == Some("pending")
        {
            return Ok(None);
        }
        Ok(Some(self.world.hosting.view(g, order_id)))
    }

    /// Rediscover unfinished orders after a restart, without knowing an ID.
    /// For the seller, only completed deliveries are returned. No names.
    /// Page by the last order_id; a fresh scan starts at 0.
    pub fn hosting_inbox(
        &self,
        access: Access<'_>,
        after: i64,
    ) -> EngineResult<Option<Vec<Delivery>>> {
        let Access::Authorized(g) = access else {
            return Ok(None);
        };
        if !(0..=MAX).contains(&after) || self.hosting_view(access, None)?.is_none() {
            return Ok(None);
        }
        Ok(Some(self.world.hosting.inbox(g, after)))
    }

    /// Transport only. The authorizing host already owns the session and
    /// its time budget. This never reserves a new minute or simulates a UI.
    pub fn host_site(&mut self, access: Access<'_>, r: Request) -> EngineResult<Outcome> {
        self.host_site_with(access, r, |_, _| Ok(None))
    }

    // The combined host can instead stage a validated #95 one-minute
    // reservation against the preview *after* this effect. Both rows commit
    // or neither does. No callback runs on rejection or receipt recovery.
    pub(crate) fn host_site_with(
        &mut self,
        access: Access<'_>,
        r: Request,
        reserve: impl FnOnce(&World, &Event) -> Result<Option<Event>, Reason>,
    ) -> EngineResult<Outcome> {
        let w = &self.world;
        let fail = |reason| Ok(Outcome::refused(reason, w.journal_revision));
        let Access::Authorized(g) = access else {
            return fail(Reason::Disabled);
        };
        if !g.valid(w) || !g.permits(&r) {
            return fail(Reason::Unavailable);
        }
        let tx = Transaction::new_unchecked(
            self.store.hosting_connection()?,
            TransactionBehavior::Immediate,
        )?;
        let (rev, minute) = snapshot(&tx)?;
        if rev != w.journal_revision || minute != w.now.0 {
            return Ok(Outcome::refused(Reason::Stale, rev));
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return fail(Reason::Unavailable);
        }
        if let Some(seq) = w.hosting.prior(&r) {
            let payload: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |row| {
                    row.get(0)
                })?;
            let Event::Hosting { record } = serde_json::from_str(&payload)? else {
                anyhow::bail!("hosting: broken request index")
            };
            if record.request != r || record.owner_id != g.owner_id {
                return fail(Reason::Conflict);
            }
            let mut out = Outcome::refused(Reason::Replayed, rev);
            out.accepted = true;
            out.event_refs.push(seq);
            // Historical delivery status only; callers must refresh the view.
            out.delivery = record.effect.delivery;
            return Ok(out);
        }
        let effect = match Record::plan(w, w.now, g.owner_id, &r) {
            Ok(e) => e,
            Err(reason) => return fail(reason),
        };
        let partial = matches!(r.action, Action::Demand { requests } if requests > effect.served);
        let actor = r.actor;
        let event = Event::Hosting {
            record: Box::new(Record {
                payload_version: 1,
                owner_id: g.owner_id,
                request: r,
                effect,
            }),
        };
        let seq = self.store.append(w.now, &event)?;
        ensure!(seq == rev + 1, "hosting: sequence changed");
        let mut refs = vec![seq];
        let reservation = match reserve(w, &event) {
            Ok(slot) => slot,
            Err(reason) => return fail(reason),
        };
        if let Some(ev) = &reservation {
            ensure!(
                actor.is_some() && ev.kind() == "attention" && ev.subject() == actor,
                "hosting: invalid reservation"
            );
            let at = self.store.append(w.now, ev)?;
            ensure!(at == seq + 1, "hosting: invalid time receipt");
            refs.push(at);
        }
        tx.commit()?;
        let now = w.now;
        self.world.apply(now, &event);
        if let Some(slot) = &reservation {
            self.world.apply(now, slot);
        }
        self.stats.events += refs.len() as u64;
        Ok(Outcome {
            accepted: true,
            reason: if partial {
                Reason::Partial
            } else {
                Reason::Applied
            },
            revision: *refs.last().unwrap(),
            event_refs: refs,
            cost_minutes: u16::from(reservation.is_some()),
            amount_minor: effect.amount_minor,
            served: effect.served,
            delivery: effect.delivery,
        })
    }
}
