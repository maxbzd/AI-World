//! The event log is the source of truth. World state is a fold over these events.

use crate::model::*;
use crate::time::SimTime;
use serde::{Deserialize, Serialize};

fn default_home() -> String {
    "kyiv".to_string()
}

fn home_country() -> String {
    "UA".to_string()
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Event {
    /// Private replay only; not part of the public event feed or a resident dossier.
    PrivateAlias { fact: crate::aliases::Fact },
    WorldCreated {
        seed: u64,
        residents: u32,
        pack: String,
        pack_hash: u64,
        start: SimTime,
        #[serde(default = "default_home")]
        home_city: String,
    },
    Born {
        id: ResidentId,
        name: String,
        sex: Sex,
        born: SimTime,
        traits: Traits,
        body: Body,
        skill: f32,
        district: String,
        profession: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        occupation: Option<Occupation>,
        /// Gross monthly wage in base-year (2019) kopiykas.
        wage_minor: i64,
        cash_minor: i64,
        owns_home: bool,
        lifestyle: Tier,
        #[serde(default = "home_country")]
        citizenship: String,
        #[serde(default)]
        languages: std::collections::BTreeMap<String, f32>,
        /// Set for a child born in the world.
        #[serde(default)]
        mother: Option<ResidentId>,
        #[serde(default)]
        father: Option<ResidentId>,
        /// A real person the user added: protected from the darkest storylines.
        #[serde(default)]
        real: bool,
        /// Where the person lives from birth; absent means the pack's home city.
        #[serde(default)]
        city: Option<String>,
    },
    Reflected {
        id: ResidentId,
        reason: WakeReason,
        thought: String,
        intents: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        recalled: Vec<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        lookup: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        source: Option<String>,
    },
    ActionResolved { id: ResidentId, intent: String, actions: Vec<ResolvedAction> },
    Payday { id: ResidentId, amount_minor: i64 },
    LivingCosts { id: ResidentId, amount_minor: i64, housing_minor: i64, food_minor: i64, provenance: Provenance },
    Effects { id: ResidentId, cause: String, effects: Vec<(ResidentId, Delta)> },
    Distress { id: ResidentId },
    /// An application was decided (processing time passed, the dice were rolled).
    CaseDecided { id: ResidentId, case: u32, approved: bool, note: String, permit: Option<Permit>, visa: Option<Visa>, citizenship: Option<String> },
    /// Legal right to stay ran out: the resident returns to a city they may live in.
    StatusLost { id: ResidentId, reason: String, city: String, district: String },
    /// A business's month: figures computed by code, then paid out to staff and owners.
    BusinessMonthly {
        id: BusinessId,
        revenue_minor: i64,
        costs_minor: i64,
        profit_minor: i64,
        /// Net wages credited to employees.
        wages: Vec<(ResidentId, i64)>,
        dividends: Vec<(ResidentId, i64)>,
        reputation_d: f32,
    },
    BusinessClosed { id: BusinessId, reason: String },
    /// Routine spending of one resident for a month: what they paid to local businesses and what
    /// went to the world outside the simulated businesses.
    Consumption { id: ResidentId, purchases: Vec<(BusinessId, i64)>, outside_minor: i64 },
    /// Sponsorship income of a creator with a large enough audience.
    CreatorIncome { id: ResidentId, amount_minor: i64, followers: u32 },
    Died { id: ResidentId, cause: String },
    /// A death's property and vehicles go to an heir (their loans were settled from the estate).
    Bequest { from: ResidentId, to: ResidentId, properties: Vec<u32>, vehicles: Vec<u32>, home: bool },
    Reseeded { seed: u64 },
    /// The player acted as God on people (one or many) with the given operations.
    /// The full written description of a person, made by the casting model.
    Portrait {
        id: ResidentId,
        portrait: crate::model::Portrait,
        // A manually chosen starting skill takes priority over the intelligence bonus.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        initial_skill: Option<f32>,
    },
    /// Month-end share prices of every open company (kopiykas per share).
    Quotes { prices: Vec<(BusinessId, i64)> },
    /// A couple's month together: how often they were intimate (a count, never a description).
    CoupleMonth { a: ResidentId, b: ResidentId, times: u32 },
    /// A resident's month at the bank: interest earned on the deposit, instalments paid
    /// (loan, interest, principal), instalments missed (loan ids).
    BankMonthly { id: ResidentId, deposit_interest_minor: i64, payments: Vec<(u32, i64, i64)>, missed: Vec<u32> },
    /// Three missed instalments: the loans are written off, the credit record is ruined and a
    /// mortgaged flat is lost.
    Defaulted { id: ResidentId },
    /// One month of study: tuition paid, one month closer to the diploma.
    StudyMonthly { id: ResidentId, tuition_minor: i64 },
    /// What a parent pays for a child's month (kopiykas).
    ChildCosts { id: ResidentId, amount_minor: i64 },
    /// A death's estate: cash and deposits less debts go to the heirs.
    Estate { from: ResidentId, transfers: Vec<(ResidentId, i64)> },
    /// A resident's health month: new illnesses, ones that ended, ones that got worse, and what
    /// the body and mood paid for it.
    HealthMonthly { id: ResidentId, new: Vec<crate::model::Condition>, ended: Vec<String>, worsened: Vec<String>, health_d: f32, mood_d: f32, energy_d: f32 },
    /// A work's month: progress, and takings once it is out. `quality` is set when it is finished.
    WorkMonthly { id: ResidentId, work: u32, income_minor: i64, finished_quality: Option<f32> },
    /// A group's month: some members spent time together (pairs grow closer), all enjoy it.
    GroupMonthly { group: u32, pairs: Vec<(ResidentId, ResidentId)> },
    God { targets: Vec<ResidentId>, ops: Vec<crate::model::GodOp>, note: String },
}

impl Event {
    /// Keep existing non-alias formats untouched; either side claiming a private
    /// alias must agree. Never include the private payload in the error text.
    pub fn check_alias_row(&self, stored: &str) -> anyhow::Result<()> {
        anyhow::ensure!(matches!(self, Event::PrivateAlias { .. }) == (stored == "private_alias"), "inconsistent private event type");
        Ok(())
    }

    pub fn kind(&self) -> &'static str {
        match self {
            Event::PrivateAlias { .. } => "private_alias",
            Event::WorldCreated { .. } => "world_created",
            Event::Born { .. } => "born",
            Event::Reflected { .. } => "reflected",
            Event::ActionResolved { .. } => "action_resolved",
            Event::Payday { .. } => "payday",
            Event::LivingCosts { .. } => "living_costs",
            Event::Effects { .. } => "effects",
            Event::Distress { .. } => "distress",
            Event::CaseDecided { .. } => "case_decided",
            Event::StatusLost { .. } => "status_lost",
            Event::Consumption { .. } => "consumption",
            Event::BusinessMonthly { .. } => "business_monthly",
            Event::BusinessClosed { .. } => "business_closed",
            Event::CreatorIncome { .. } => "creator_income",
            Event::Died { .. } => "died",
            Event::Bequest { .. } => "bequest",
            Event::Reseeded { .. } => "reseeded",
            Event::God { .. } => "god",
            Event::Portrait { .. } => "portrait",
            Event::Quotes { .. } => "quotes",
            Event::CoupleMonth { .. } => "couple_month",
            Event::BankMonthly { .. } => "bank_monthly",
            Event::ChildCosts { .. } => "child_costs",
            Event::HealthMonthly { .. } => "health_monthly",
            Event::WorkMonthly { .. } => "work_monthly",
            Event::GroupMonthly { .. } => "group_monthly",
            Event::Estate { .. } => "estate",
            Event::StudyMonthly { .. } => "study_monthly",
            Event::Defaulted { .. } => "defaulted",
        }
    }

    pub fn subject(&self) -> Option<ResidentId> {
        match self {
            Event::Born { id, .. }
            | Event::Reflected { id, .. }
            | Event::ActionResolved { id, .. }
            | Event::Payday { id, .. }
            | Event::LivingCosts { id, .. }
            | Event::Effects { id, .. }
            | Event::Distress { id }
            | Event::CreatorIncome { id, .. }
            | Event::Consumption { id, .. }
            | Event::CaseDecided { id, .. }
            | Event::StatusLost { id, .. }
            | Event::Portrait { id, .. }
            | Event::BankMonthly { id, .. }
            | Event::ChildCosts { id, .. }
            | Event::HealthMonthly { id, .. }
            | Event::WorkMonthly { id, .. }
            | Event::StudyMonthly { id, .. }
            | Event::Defaulted { id }
            | Event::Died { id, .. }
            | Event::Bequest { to: id, .. } => Some(*id),
            Event::BusinessMonthly { .. } | Event::BusinessClosed { .. } | Event::Quotes { .. } | Event::CoupleMonth { .. } | Event::Estate { .. } | Event::GroupMonthly { .. } => None,
            Event::PrivateAlias { .. } | Event::WorldCreated { .. } | Event::Reseeded { .. } | Event::God { .. } => None,
        }
    }
}
