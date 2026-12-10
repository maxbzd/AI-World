//! Shared domain types: the vocabulary of the world.

use serde::{Deserialize, Serialize};

pub type ResidentId = u32;
pub type BusinessId = u32;
pub type PostId = u32;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Tier {
    Budget,
    Standard,
    Premium,
}

/// Where a number came from. Every price and wage carries this, so an experiment can always
/// tell measured reality from an estimate.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Provenance {
    Real,
    Derived,
    LlmProposed,
    Placeholder,
}

impl Provenance {
    /// Higher is less trustworthy.
    pub fn distrust(self) -> u8 {
        match self {
            Provenance::Real => 0,
            Provenance::Derived => 1,
            Provenance::LlmProposed => 2,
            Provenance::Placeholder => 3,
        }
    }

    pub fn worst(self, other: Provenance) -> Provenance {
        if other.distrust() > self.distrust() { other } else { self }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Sex {
    Female,
    Male,
}

/// Big Five, each 0..1.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Traits {
    pub openness: f32,
    pub conscientiousness: f32,
    pub extraversion: f32,
    pub agreeableness: f32,
    pub neuroticism: f32,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Body {
    pub health: f32,
    pub energy: f32,
    pub fitness: f32,
    pub appearance: f32,
    pub mood: f32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Stat {
    Health,
    Energy,
    Fitness,
    Appearance,
    Mood,
    Skill,
}

impl Stat {
    pub fn parse(s: &str) -> Option<Stat> {
        Some(match s {
            "health" => Stat::Health,
            "energy" => Stat::Energy,
            "fitness" => Stat::Fitness,
            "appearance" => Stat::Appearance,
            "mood" => Stat::Mood,
            "skill" => Stat::Skill,
            _ => return None,
        })
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Activity {
    Sleep,
    Exercise,
    Socialize,
    Relax,
    WorkExtra,
    Study,
    JobSearch,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WakeReason {
    Weekly,
    Distress,
    /// A message is waiting: the recipient is woken a few hours after it arrived.
    Message,
}

/// The few basic actions everything else is built from. A resident wants anything in free
/// text; the judge turns that into these.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Primitive {
    Buy { category: String, tier: Tier },
    SpendTime { activity: Activity, minutes: i64 },
    Move { to: String },
    Say { to: ResidentId, text: String },
    Transfer { to: ResidentId, amount_minor: i64 },
    /// A private message; reaches the recipient wherever they are.
    Message { to: ResidentId, text: String },
    /// A public post on the social network.
    Post { text: String, topic: String },
    Follow { who: ResidentId },
    /// Open a business. `archetype` names the closest kind (see business.toml); `pitch` is the idea.
    StartBusiness { name: String, archetype: String, pitch: String, capital_uah: f64 },
    SeekFunding { business: BusinessId, amount_uah: f64, equity_pct: f64 },
    Invest { business: BusinessId, amount_uah: f64 },
    Hire { business: BusinessId, person: ResidentId, wage_uah: f64 },
    Apply { business: BusinessId },
    Advertise { business: BusinessId, budget_uah: f64 },
    CloseBusiness { business: BusinessId },
    Noop,
}

/// A change to the world. Events carry deltas, so replaying the log needs no dice and no prices.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Delta {
    Cash { amount: i64 },
    Stat { stat: Stat, d: f32 },
    Relation { with: ResidentId, d: f32 },
    MoveTo { district: String },
    GainItem { category: String, tier: Tier, valid_days: i64 },
    SetJob { profession: Option<String>, wage_minor: i64 },
    /// The subject sends a private message to `to`.
    Message { to: ResidentId, text: String },
    /// The subject publishes a post; the engagement numbers were computed by code.
    Post { id: PostId, text: String, topic: String, likes: u32, comments: u32, new_followers: u32 },
    Follow { target: ResidentId },
    /// The subject founds a business. `fit` (0..1) is how well the idea suits the market, rated once.
    FoundBusiness {
        id: BusinessId,
        name: String,
        archetype: String,
        pitch: String,
        fit: f32,
        capital_minor: i64,
        district: String,
        target_staff: u32,
        wage_minor: i64,
    },
    BusinessCash { id: BusinessId, amount: i64 },
    BusinessMarketing { id: BusinessId, boost: f32 },
    /// What the business still asks from investors. `amount_minor <= 0` withdraws the ask.
    FundingAsk { id: BusinessId, amount_minor: i64, equity_pct: f32 },
    /// The subject gains an ownership share (a fraction, 0..1) of a business.
    Stake { business: BusinessId, pct: f32 },
    /// The subject becomes an employee of a business at a base-year monthly wage.
    Employ { business: BusinessId, wage_minor: i64 },
    CloseBiz { id: BusinessId },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct PriceInfo {
    pub category: String,
    pub tier: Tier,
    pub minor: i64,
    pub provenance: Provenance,
    pub confidence: f32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ResolvedAction {
    pub primitive: Primitive,
    /// The action was carried out (time and money were spent). Its outcome is in `note` and `effects`.
    pub ok: bool,
    pub note: String,
    pub minutes: i64,
    pub price: Option<PriceInfo>,
    pub effects: Vec<(ResidentId, Delta)>,
}

impl ResolvedAction {
    pub fn new(primitive: Primitive) -> Self {
        ResolvedAction { primitive, ok: false, note: String::new(), minutes: 0, price: None, effects: vec![] }
    }

    pub fn cash_delta_for(&self, who: ResidentId) -> i64 {
        self.effects
            .iter()
            .filter_map(|(r, d)| match d {
                Delta::Cash { amount } if *r == who => Some(*amount),
                _ => None,
            })
            .sum()
    }
}

pub fn clamp01(x: f32) -> f32 {
    x.clamp(0.0, 1.0)
}

pub fn clamp100(x: f32) -> f32 {
    x.clamp(0.0, 100.0)
}
