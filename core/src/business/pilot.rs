//! Explicit, prepaid trial of a published method. No background customers.
use crate::{
    model::{BusinessId, ResidentId},
    time::SimTime,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// One batch per company. Historical terms never depend on current pack prices.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Terms {
    pub idea: u32,
    pub owner: ResidentId,
    pub price_minor: i64,
    pub setup_minor: i64,
    pub commission_minor: i64,
    pub tax_minor: i64,
    pub seats: u8,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Alternative {
    Product { business: BusinessId, product: u32 },
    Outside {},
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub enum Record {
    Launch {
        terms: Terms,
    },
    Stop,
    Refuse,
    Other {
        seller: Alternative,
        price_minor: i64,
    },
    Sale {
        price_minor: i64,
        commission_minor: i64,
        tax_minor: i64,
    },
}

#[derive(Clone, Debug, Serialize)]
pub struct Trial {
    pub terms: Terms,
    pub started: SimTime,
    pub stopped: Option<SimTime>,
    pub first: Option<(SimTime, i64)>,
    pub sold: u8,
    pub revenue_minor: i64,
    pub commission_minor: i64,
    pub tax_minor: i64,
    pub refused: usize,
    pub alternatives: usize,
    seen: BTreeSet<ResidentId>,
}

impl Trial {
    pub fn net_minor(&self) -> i64 {
        self.revenue_minor - self.commission_minor - self.tax_minor - self.terms.setup_minor
    }

    pub fn answered(&self, who: ResidentId) -> bool {
        self.seen.contains(&who)
    }
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct Ledger {
    trials: BTreeMap<BusinessId, Trial>,
    claimed: BTreeSet<u32>,
    last_study: BTreeMap<ResidentId, SimTime>,
}

impl Ledger {
    pub fn get(&self, business: BusinessId) -> Option<&Trial> {
        self.trials.get(&business)
    }

    pub(crate) fn is_empty(&self) -> bool {
        self.trials.is_empty()
    }

    /// The typed record and its cash deltas live in the same journal row. This
    /// projection only counts receipts; it must never credit anyone on replay.
    pub(crate) fn apply(
        &mut self,
        at: SimTime,
        who: ResidentId,
        business: BusinessId,
        record: &Record,
    ) {
        if let Record::Launch { terms } = record {
            self.claimed.insert(terms.idea);
            self.trials.insert(
                business,
                Trial {
                    terms: terms.clone(),
                    started: at,
                    stopped: None,
                    first: None,
                    sold: 0,
                    revenue_minor: 0,
                    commission_minor: 0,
                    tax_minor: 0,
                    refused: 0,
                    alternatives: 0,
                    seen: BTreeSet::new(),
                },
            );
            return;
        }
        let trial = self
            .trials
            .get_mut(&business)
            .expect("pilot launched before response");
        match record {
            Record::Stop => {
                trial.stopped = Some(at);
                return;
            }
            Record::Refuse => trial.refused += 1,
            Record::Other { .. } => {
                trial.alternatives += 1;
                self.last_study.insert(who, at);
            }
            Record::Sale {
                price_minor,
                commission_minor,
                tax_minor,
            } => {
                trial.first.get_or_insert((at, *price_minor));
                trial.sold += 1;
                trial.revenue_minor += price_minor;
                trial.commission_minor += commission_minor;
                trial.tax_minor += tax_minor;
                self.last_study.insert(who, at);
            }
            Record::Launch { .. } => unreachable!(),
        }
        trial.seen.insert(who);
    }
}

mod choice;
pub use choice::{Action, Bid, Quote, alternatives, proposals, status};

#[cfg(test)]
mod tests;
