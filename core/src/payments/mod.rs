//! Confirmed payments inside R6. No external provider. All cash remains R6
//! cash; a hold is the unspent part of a receipt, not a new spendable balance.
//! See lab/internet-2027/142-payments for the host contract and fault tests.
use crate::{
    events::Event,
    model::{BusinessId, ResidentId},
    time::SimTime,
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
mod commit;
pub(crate) use commit::verify;
pub use commit::{Admission, Preview, Statement, StatementLine, Viewer};
#[cfg(test)]
mod tests;

const MAX_JSON: i64 = (1 << 53) - 1;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Account {
    Resident(ResidentId),
    Business(BusinessId),
}

impl Account {
    fn key(self) -> String {
        match self {
            Self::Resident(id) => format!("r:{id}"),
            Self::Business(id) => format!("b:{id}"),
        }
    }
    fn owner(self, w: &World) -> Option<ResidentId> {
        let id = match self {
            Self::Resident(id) => id,
            Self::Business(id) => w.businesses.get(&id).filter(|b| b.open)?.owner,
        };
        w.residents.get(&id).filter(|r| r.alive).map(|r| r.id)
    }
    fn balance(self, w: &World) -> Option<i64> {
        match self {
            Self::Resident(id) => Some(w.residents.get(&id)?.cash_minor),
            Self::Business(id) => Some(w.businesses.get(&id)?.cash_minor),
        }
    }
    fn apply(self, w: &mut World, amount: i64) {
        // Only after validating all legs together; no mutation can interleave.
        if amount == 0 {
            return;
        }
        match self {
            Self::Resident(id) => {
                let r = w.residents.get_mut(&id).expect("validated resident");
                r.cash_minor += amount;
                r.life.peak_cash = r.life.peak_cash.max(r.cash_minor);
            }
            Self::Business(id) => {
                w.businesses
                    .get_mut(&id)
                    .expect("validated business")
                    .cash_minor += amount;
            }
        }
    }
}

/// A product's stable reference. Its version is checked, but a price revision
/// must not allow the same order to be debited a second time.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Basis {
    pub world_id: String,
    pub kind: String,
    pub id: i64,
    pub version: i64,
}

impl Basis {
    fn key(&self) -> String {
        format!("{}:{}", self.kind, self.id)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Terms {
    pub basis_ref: Basis,
    pub payer: Account,
    pub recipient: Account,
    /// The fee goes to a named existing till; it cannot be silently burnt.
    pub service: BusinessId,
    pub currency: String,
    /// Gross including fee, never a floating point amount.
    pub amount_minor: i64,
    pub fee_minor: i64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Hold,
    Pay,
    Capture {
        transaction_id: i64,
    },
    Cancel {
        transaction_id: i64,
    },
    /// Target cumulative gross, not an increment. A second request with
    /// another key for the same target cannot refund the same units twice.
    Refund {
        transaction_id: i64,
        total_minor: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world_id: String,
    pub request_id: String,
    pub actor: ResidentId,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub kind: Operation,
    pub terms: Terms,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Held,
    Settled,
    Cancelled,
    PartiallyRefunded,
    Refunded,
}

/// All four deltas are signed, nominal R6 kopiykas. Positive held_minor
/// means money is reserved; negative consumes or releases that reservation.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Movement {
    pub payer: i64,
    pub recipient: i64,
    pub service: i64,
    pub held_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub payload_version: u16,
    pub command: Command,
    pub transaction_id: i64,
    pub source_refs: Vec<i64>,
    pub status: Status,
    pub refunded_minor: i64,
    pub movement: Movement,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Committed,
    WrongScope,
    Denied,
    Busy,
    Stale,
    Invalid,
    Unavailable,
    InsufficientFunds,
    Overflow,
    Conflict,
    InvalidState,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Reply {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub transaction_id: Option<i64>,
    pub status: Option<Status>,
    pub movement: Movement,
}

impl Record {
    fn fingerprint(&self) -> u64 {
        crate::rng::fnv1a(&serde_json::to_vec(self).expect("serializable payment"))
    }
    fn reply(&self) -> Reply {
        let seq = self.command.expected_revision + 1;
        Reply {
            accepted: true,
            reason: Reason::Committed,
            event_refs: vec![seq],
            revision: seq,
            cost_minutes: 0,
            transaction_id: Some(self.transaction_id),
            status: Some(self.status),
            movement: self.movement,
        }
    }
    fn legs(&self) -> [(Account, i64); 3] {
        let t = &self.command.terms;
        [
            (t.payer, self.movement.payer),
            (t.recipient, self.movement.recipient),
            (Account::Business(t.service), self.movement.service),
        ]
    }
}

// Only the latest transaction state and pointers into the existing journal.
#[derive(Clone, Debug, Serialize)]
struct Position {
    terms: Terms,
    transaction_id: i64,
    status: Status,
    refunded_minor: i64,
    last_seq: i64,
}

#[derive(Clone, Debug, Default, Serialize)]
struct Scope {
    last_minute: i64,
    requests: BTreeMap<String, (i64, u64)>,
    positions: BTreeMap<String, Position>,
    pages: BTreeMap<String, Vec<i64>>,
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct Index {
    scopes: BTreeMap<String, Scope>,
    /// Rolling integrity guard for accidental edits, NOT authentication.
    seal: u64,
}

impl Index {
    pub(crate) fn is_empty(&self) -> bool {
        self.scopes.is_empty()
    }
    /// A fork may not abandon a reserve under its source world's key.
    /// Close the reserve in the original, then make a new copy.
    fn foreign_hold(&self, active: &str) -> bool {
        self.scopes
            .iter()
            .any(|(id, s)| id != active && s.positions.values().any(|p| p.status == Status::Held))
    }
    fn seal_after(&self, r: &Record) -> u64 {
        crate::rng::mix(self.seal, r.fingerprint())
    }
    fn apply(&mut self, r: &Record) {
        let c = &r.command;
        let seq = c.expected_revision + 1;
        self.seal = self.seal_after(r);
        let scope = self.scopes.entry(c.world_id.clone()).or_default();
        scope.last_minute = c.expected_minute;
        scope
            .requests
            .insert(c.request_id.clone(), (seq, r.fingerprint()));
        scope.positions.insert(
            c.terms.basis_ref.key(),
            Position {
                terms: c.terms.clone(),
                transaction_id: r.transaction_id,
                status: r.status,
                refunded_minor: r.refunded_minor,
                last_seq: seq,
            },
        );
        for (account, amount) in r.legs() {
            // A hold is private to the payer until it is settled.
            if amount != 0 || account == c.terms.payer {
                scope.pages.entry(account.key()).or_default().push(seq);
            }
        }
    }
}

fn token(s: &str) -> bool {
    !matches!(s, "." | "..")
        && (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._:-".contains(&b))
}

type Decision<T> = Result<T, Reason>;

impl Command {
    fn plan(&self, w: &World, seq: i64, at: SimTime) -> Decision<Record> {
        let t = &self.terms;
        let basis = &t.basis_ref;
        let fee = t.fee_minor;
        let gross = t.amount_minor;
        let service = Account::Business(t.service);
        if !token(&self.world_id)
            || self.world_id.contains(':')
            || self.actor == 0
            || at < w.start
            || at > SimTime::from_ymd(9999, 12, 31)
            || !basis
                .kind
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
            || !token(&self.request_id)
            || !token(&basis.kind)
            || basis.world_id != self.world_id
            || !(1..=MAX_JSON).contains(&basis.id)
            || !(1..=MAX_JSON).contains(&basis.version)
            || t.currency != "UAH"
            || !(1..=MAX_JSON).contains(&gross)
            || !(0..gross).contains(&fee)
            || t.payer == t.recipient
            || t.payer == service
            || t.recipient == service
        {
            return Err(Reason::Invalid);
        }
        if w.payments.foreign_hold(&self.world_id) {
            return Err(Reason::WrongScope);
        }
        let scope = w.payments.scopes.get(&self.world_id);
        if !(1..=MAX_JSON).contains(&seq)
            || self.expected_revision != seq - 1
            || w.journal_revision != seq - 1
            || self.expected_minute != at.0
            || scope.is_some_and(|s| s.last_minute > at.0)
        {
            return Err(Reason::Stale);
        }
        if scope.is_some_and(|s| s.requests.contains_key(&self.request_id)) {
            return Err(Reason::Conflict);
        }
        let payer = t.payer.owner(w).ok_or(Reason::Unavailable)?;
        let mut authority = payer;
        // A closed seller/service must never prevent cancellation by a living payer.
        if !matches!(self.kind, Operation::Cancel { .. }) {
            let recipient = t.recipient.owner(w).ok_or(Reason::Unavailable)?;
            service.owner(w).ok_or(Reason::Unavailable)?;
            if matches!(self.kind, Operation::Refund { .. }) {
                authority = recipient;
            }
        }
        if self.actor != authority {
            return Err(Reason::Denied);
        }
        let previous = scope.and_then(|s| s.positions.get(&basis.key()));
        let prior = |id: i64| -> Decision<&Position> {
            previous
                .filter(|p| p.transaction_id == id && p.terms == *t)
                .ok_or(Reason::Conflict)
        };
        let mut out = Record {
            payload_version: 1,
            command: self.clone(),
            transaction_id: seq,
            source_refs: previous.map(|p| vec![p.last_seq]).unwrap_or_default(),
            status: Status::Settled,
            refunded_minor: 0,
            movement: Movement::default(),
        };
        let m = &mut out.movement;
        match self.kind {
            Operation::Pay | Operation::Hold => {
                if previous.is_some() {
                    return Err(Reason::Conflict);
                }
                m.payer = -gross;
                if self.kind == Operation::Hold {
                    m.held_minor = gross;
                    out.status = Status::Held;
                } else {
                    m.recipient = gross - fee;
                    m.service = fee;
                }
            }
            Operation::Cancel { transaction_id } | Operation::Capture { transaction_id } => {
                if prior(transaction_id)?.status != Status::Held {
                    return Err(Reason::InvalidState);
                }
                out.transaction_id = transaction_id;
                m.held_minor = -gross;
                if matches!(self.kind, Operation::Cancel { .. }) {
                    m.payer = gross;
                    out.status = Status::Cancelled;
                } else {
                    m.recipient = gross - fee;
                    m.service = fee;
                }
            }
            Operation::Refund {
                transaction_id,
                total_minor,
            } => {
                let p = prior(transaction_id)?;
                if !matches!(p.status, Status::Settled | Status::PartiallyRefunded)
                    || total_minor <= p.refunded_minor
                    || total_minor > gross
                {
                    return Err(Reason::InvalidState);
                }
                // Difference of cumulative floors: independent of the partition;
                // even the last kopiyka of the fee is returned on a full refund.
                let share = |x: i64| ((x as i128 * fee as i128) / gross as i128) as i64;
                m.payer = total_minor - p.refunded_minor;
                m.service = share(p.refunded_minor) - share(total_minor);
                m.recipient = -m.payer - m.service;
                out.transaction_id = transaction_id;
                out.refunded_minor = total_minor;
                out.status = if total_minor == gross {
                    Status::Refunded
                } else {
                    Status::PartiallyRefunded
                };
            }
        }
        for (account, amount) in out.legs() {
            if amount == 0 {
                continue;
            }
            let cash = account.balance(w).ok_or(Reason::Unavailable)?;
            if amount < 0 && cash < -amount {
                return Err(Reason::InsufficientFunds);
            }
            cash.checked_add(amount).ok_or(Reason::Overflow)?;
        }
        Ok(out)
    }
}

pub(crate) fn check(w: &World, seq: i64, at: SimTime, ev: &Event) -> anyhow::Result<()> {
    if let Event::Payment { record } = ev {
        anyhow::ensure!(
            record.command.plan(w, seq, at).as_ref().ok() == Some(record.as_ref()),
            "Нарушены условия расчёта в записи №{seq}"
        );
    }
    Ok(())
}

pub(crate) fn apply(w: &mut World, record: &Record) {
    for (account, amount) in record.legs() {
        account.apply(w, amount)
    }
    w.payments.apply(record);
}
