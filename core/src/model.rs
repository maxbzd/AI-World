//! Shared domain types: the vocabulary of the world.

use crate::time::SimTime;
use serde::{Deserialize, Serialize};

pub type ResidentId = u32;
pub type BusinessId = u32;
pub type PostId = u32;

/// Liquidation arithmetic is a property of the event, not the binary replaying it.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Settlement {
    #[default]
    Legacy,
    LargestRemainderV1,
}

impl Settlement {
    pub fn is_legacy(&self) -> bool { *self == Self::Legacy }
}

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

/// A fictional occupation described by a title and a separate, simulated work pattern.
/// Catalogue professions need no extra occupation in old or new saves.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Occupation {
    pub field: String,
    pub schedule: WorkSchedule,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WorkSchedule {
    FullTime,
    PartTime,
    Shifts,
    Freelance,
}

impl WorkSchedule {
    pub fn minutes(self, day: SimTime) -> i64 {
        match self {
            Self::FullTime if day.weekday() < 5 => 480,
            Self::PartTime if day.weekday() < 5 => 240,
            // An illustrative 2-on / 2-off rotation, tied to the calendar.
            Self::Shifts if day.0.div_euclid(1440).rem_euclid(4) < 2 => 660,
            _ => 0,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Self::FullTime => "Полная занятость",
            Self::PartTime => "Неполный день",
            Self::Shifts => "Смены 2/2",
            Self::Freelance => "Заказы без оклада",
        }
    }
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
    Deadline,
    Distress,
    /// A message is waiting: the recipient is woken a few hours after it arrived.
    Message,
}

/// The few basic actions everything else is built from. A resident wants anything in free
/// text; the judge turns that into these.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Primitive {
    Leisure { #[serde(flatten)] choice: crate::life::Choice },
    Society {
        #[serde(flatten)]
        action: crate::society::Action,
    },
    Initiative { action: crate::initiatives::Action },
    Discovery { action: crate::discovery::Action },
    Collaborate {
        with: ResidentId,
        title: String,
        brief: String,
    },
    ProjectReply {
        project: u32,
        accept: bool,
    },
    Contribute {
        project: u32,
        entry: String,
        minutes: u32,
    },
    StopProject {
        project: u32,
    },
    Plan {
        goal: String,
        next: String,
        days: u32,
        to: Option<ResidentId>,
    },
    Review {
        id: u32,
        update: String,
        next: Option<String>,
        #[serde(default)]
        days: u32,
    },
    /// `seller` names a business to buy from; without it the buyer is routed by the market.
    Buy {
        category: String,
        tier: Tier,
        #[serde(default)]
        seller: Option<BusinessId>,
    },
    SpendTime { activity: Activity, minutes: i64 },
    Move { to: String },
    Say { to: ResidentId, text: String },
    /// Go and see a person in the flesh (a coffee, a walk, a visit): travel, time together, a
    /// chance they are not there. `place` is where, in the resident's words.
    Meet { who: ResidentId, place: String },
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
    /// Start selling a new product. `category` is a hint (a taxonomy id or just a common name);
    /// `price_uah <= 0` means the going market price; `quality` is 0..1 (0.5 = standard).
    AddProduct { business: BusinessId, name: String, category: String, price_uah: f64, quality: f64 },
    /// `product` is the product's name or number.
    SetPrice { business: BusinessId, product: String, price_uah: f64 },
    /// Find out the real rules for moving to a country (entry, work, residence routes).
    Research { country: String },
    /// A trip of some days to a city.
    Travel { city: String, days: i64 },
    ApplyVisa { country: String },
    /// Apply for a residence route (an id from the research notes) to live in its country.
    ApplyResidence { path: String },
    /// Look for an employer abroad; success gives a job offer that residence routes may require.
    SeekForeignJob { country: String },
    /// Move to a city to live. Needs the right to be there.
    Relocate { city: String },
    /// Decide to move to a city: from then on the world shows the next step each week (language,
    /// visa, job offer, savings, the move itself) until the move is done or dropped.
    PlanMove { city: String },
    DropMovePlan,
    StudyLanguage { language: String, minutes: i64 },
    ApplyCitizenship { country: String },
    /// Ask someone out. Both must be single adults; the outcome is rolled by code.
    Date { who: ResidentId },
    /// Propose marriage to the partner of at least a few months.
    Propose { who: ResidentId },
    /// End the relationship or marriage.
    Breakup,
    /// Found a club or community around a topic (book club, football, startups, church...).
    CreateGroup { name: String, topic: String },
    JoinGroup { group: u32 },
    LeaveGroup { group: u32 },
    /// Start a creative work: poem | song | painting | album | book | app | game | film.
    CreateWork { work: String, title: String },
    /// Give someone a present (an ordinary item from the catalog, bought for them).
    Gift { to: ResidentId, category: String, tier: Tier },
    /// Host an event (party, dinner, wedding, picnic...) for guests with a budget; who comes is
    /// rolled by code from how close they are.
    HostEvent { event: String, guests: Vec<ResidentId>, budget_uah: f64 },
    /// Buy shares of a listed company with up to `amount_uah`.
    BuyShares { business: BusinessId, amount_uah: f64 },
    /// Sell `shares` shares (at most what is held).
    SellShares { business: BusinessId, shares: u32 },
    /// The owner sells `pct` percent of the company to the public: money goes to the company.
    ListCompany { business: BusinessId, pct: f64 },
    /// Break the law: theft | fraud | drugs | violence. A victim may be named. The outcome (success,
    /// arrest, sentence) is rolled by code.
    Crime { crime: String, victim: Option<ResidentId> },
    /// See a doctor: every condition is treated this month, as far as the money goes.
    SeeDoctor,
    /// Say what the person wants about children: true to try, false to avoid.
    PlanFamily { want: bool },
    /// Leave the current job.
    Quit,
    /// Ask the employer for a raise.
    AskRaise,
    /// Look for work in a different profession (needs the education it asks for).
    ChangeProfession { profession: String },
    /// Enrol in education: course | vocational | bachelor | master | phd.
    Enroll { program: String },
    /// Stop studying without a diploma.
    DropOut,
    /// Borrow from the bank for `months`; the bank decides by income, payments already running and credit history.
    Borrow { amount_uah: f64, months: u32, purpose: String },
    /// Pay back loans early (the oldest first).
    Repay { amount_uah: f64 },
    /// Put money on a deposit that earns interest.
    Deposit { amount_uah: f64 },
    Withdraw { amount_uah: f64 },
    /// Buy a flat in a district (down payment from cash, a mortgage for the rest if needed).
    BuyHome { district: String },
    SellHome,
    /// Buy more real estate: a second flat, a house, a cottage, a plot (what: flat | flat2 | house | dacha | land) in a district of the city where the person lives.
    BuyProperty { what: String, district: String },
    SellProperty { id: u32 },
    /// Let a property to tenants, or stop letting it.
    RentOut { id: u32 },
    EndRent { id: u32 },
    /// Live in a property the person owns instead of the current home (the current home, if owned, becomes a property).
    MoveInto { id: u32 },
    /// Buy a car (class: mini | compact | family | premium | van), new or used; on credit if the cash is short.
    BuyCar { class: String, used: bool },
    SellCar { id: u32 },
    /// Anything else a person might try: the arbiter says what plausibly happens, code bounds it.
    Improvise { wish: String },
    Noop,
}

/// Where a person stands in love and family life.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Marital {
    #[default]
    Single,
    Dating,
    Married,
    Divorced,
    Widowed,
}

impl Marital {
    pub fn paired(self) -> bool {
        matches!(self, Marital::Dating | Marital::Married)
    }

    pub fn ru(self) -> &'static str {
        match self {
            Marital::Single => "не в отношениях",
            Marital::Dating => "в отношениях",
            Marital::Married => "в браке",
            Marital::Divorced => "в разводе",
            Marital::Widowed => "вдова/вдовец",
        }
    }
}

/// A change to the world. Events carry deltas, so replaying the log needs no dice and no prices.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Delta {
    Pilot { business: BusinessId, record: Box<crate::business::pilot::Record> },
    Initiative { record: Box<crate::initiatives::Record> },
    Discovery { event: Box<crate::discovery::Event> },
    Life { record: Box<crate::life::Change> },
    Cash { amount: i64 },
    Stat { stat: Stat, d: f32 },
    Relation { with: ResidentId, d: f32 },
    MoveTo { district: String },
    GainItem { category: String, tier: Tier, valid_days: i64 },
    SetJob { profession: Option<String>, wage_minor: i64 },
    /// The subject sends a private message to `to`.
    Message { to: ResidentId, text: String },
    /// A line for the subject's diary about something that happened to them (a visit, a stood-up date).
    Remember { text: String },
    Parent { parent: ResidentId, mother: bool },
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
        #[serde(default)]
        city: String,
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
    CloseBiz { id: BusinessId, #[serde(default, skip_serializing_if = "Settlement::is_legacy")] settlement: Settlement },
    /// A business starts selling a product; the price is in base-year kopiykas.
    AddProduct { business: BusinessId, id: u32, name: String, category: String, price_minor: i64, quality: f32 },
    SetPrice { business: BusinessId, product: u32, price_minor: i64 },
    /// A customer paid a business (the customer's cash is a separate Cash delta).
    Sale { business: BusinessId, amount_minor: i64 },
    /// The subject moves to live in a city (a district id of that city); work and home are left behind.
    MoveCity { city: String, district: String },
    /// Sets or clears the plan to move to a city (a city id).
    MovePlan { city: Option<String> },
    /// A temporary stay away from home.
    Trip { city: String, until: SimTime },
    FileCase { case: Case },
    Learned { note: String },
    Language { lang: String, d: f32 },
    GrantOffer { country: String, until: SimTime, wage_factor: f32 },
    /// Until when the subject may stay in the country they are in as a visitor (None: no limit).
    VisitorUntil { until: Option<SimTime> },
    /// The subject and `with` become a couple (status Dating or Married); applied to both.
    Couple { with: ResidentId, status: Marital },
    /// The subject and `with` part (Single, or Divorced if they were married); applied to both.
    Uncouple { with: ResidentId },
    /// The subject starts a work (it takes `months_left` months).
    StartWork { work: Work },
    /// The share of a company held by the public (the exchange's float) changes by `d_pct`
    /// (a fraction); negative when the public sells to people.
    Float { business: BusinessId, d_pct: f32 },
    /// The subject founds a group (id given by the judge).
    GroupCreate { id: u32, name: String, topic: String },
    GroupJoin { id: u32 },
    GroupLeave { id: u32 },
    /// The subject is called up: they leave their civilian life and serve.
    Mobilize,
    /// A crime goes unnoticed for now (it may come to light later).
    Unsolved { kind: String },
    /// A conviction: fine, prison (months), and whether it clears an earlier unsolved crime.
    Convict { kind: String, fine_minor: i64, prison_months: u32, from_unsolved: bool },
    /// Release from prison.
    Release,
    /// The conditions listed (by kind) are under treatment until `until`.
    Treated { kinds: Vec<String>, until: SimTime },
    /// The subject expects a child with `father`, due at `due`.
    Pregnant { due: SimTime, father: ResidentId },
    FamilyPlan { plan: FamilyPlan },
    /// A raise: the subject's pay becomes `wage_minor` (a business employer pays the new wage too).
    Raise { wage_minor: i64 },
    /// The subject leaves their job and is left without one.
    Quit,
    /// The subject starts a study programme.
    Enroll { study: Study },
    DropOut,
    /// The subject takes a loan (the money arrives as a separate Cash delta).
    TakeLoan { loan: Loan },
    /// Early repayment of a loan's principal (the cash leaves in a separate Cash delta).
    RepayLoan { id: u32, amount_minor: i64 },
    /// Money moves between cash and the deposit (positive: into the deposit).
    DepositMove { amount_minor: i64 },
    /// The subject owns a flat worth `value_minor` in a district; `owns: false` sells it.
    Home { owns: bool, value_minor: i64, district: String },
    PropertyAdd { prop: crate::assets::Property },
    PropertyDrop { id: u32 },
    PropertyRent { id: u32, rent_minor: i64, vacant_months: u32 },
    PropertyValue { id: u32, value_minor: i64 },
    /// The property becomes the person's home (and the home they had, if owned, becomes a property).
    MoveIntoProperty { id: u32 },
    VehicleAdd { v: crate::assets::Vehicle },
    VehicleDrop { id: u32 },
    VehicleUpdate { id: u32, value_minor: i64, km: u32, condition: f32, insured: bool },
}

/// A creative work, in progress (`published` is None) or out.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Work {
    pub id: u32,
    pub title: String,
    pub kind: String,
    pub quality: f32,
    pub months_left: u32,
    pub published: Option<SimTime>,
    pub income_minor: i64,
}

/// A conviction on a person's record.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Offence {
    pub kind: String,
    pub at: SimTime,
    pub fine_minor: i64,
    pub prison_months: u32,
}

/// An illness or lasting condition.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Condition {
    pub kind: String,
    /// 1 mild, 2 moderate, 3 severe
    pub severity: u8,
    pub since: SimTime,
    pub chronic: bool,
    pub treated_until: Option<SimTime>,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FamilyPlan {
    #[default]
    Neutral,
    Want,
    Avoid,
}

/// A study programme in progress.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Study {
    pub program: String,
    pub level: u8,
    pub months_left: u32,
    /// Tuition per month, in base-year kopiykas (the world's prices rise with inflation).
    pub tuition_month_minor: i64,
    pub skill_bonus: f32,
}

/// A loan. `principal_minor` is what is still owed.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Loan {
    pub id: u32,
    /// consumer | mortgage
    pub kind: String,
    pub principal_minor: i64,
    pub apr: f32,
    pub payment_minor: i64,
    pub months_left: u32,
    pub missed: u32,
}

/// An application waiting for a decision.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Case {
    pub id: u32,
    /// visa | residence | citizenship
    pub kind: String,
    /// Residence route id, or the destination country for a visa.
    pub path: String,
    pub country: String,
    pub filed: SimTime,
    pub decide_at: SimTime,
    pub chance: f32,
    pub open: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Permit {
    pub country: String,
    pub path: String,
    pub kind: String,
    pub since: SimTime,
    pub until: SimTime,
    pub allows_work: bool,
    pub years_to_citizenship: f32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Visa {
    pub country: String,
    pub until: SimTime,
    pub stay_days: u32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ForeignOffer {
    pub country: String,
    pub until: SimTime,
    pub wage_factor: f32,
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub follow_origin: Option<crate::social::reading::Origin>,
    pub effects: Vec<(ResidentId, Delta)>,
}

impl ResolvedAction {
    pub fn new(primitive: Primitive) -> Self {
        ResolvedAction { primitive, ok: false, note: String::new(), minutes: 0, price: None, follow_origin: None, effects: vec![] }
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

/// Counters of a whole life, kept by the world as events are applied. Money is in nominal
/// kopiykas of the day it moved; the rankings and dossiers read them.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Lifetime {
    #[serde(default)]
    pub assets_bought: u32,
    #[serde(default)]
    pub assets_sold: u32,
    #[serde(default)]
    pub earned_wages: i64,
    pub earned_dividends: i64,
    pub earned_creator: i64,
    pub earned_business_payout: i64,
    pub spent_living: i64,
    pub spent_consumption: i64,
    pub messages_sent: u32,
    pub messages_received: u32,
    pub posts: u32,
    pub likes_received: u64,
    pub comments_received: u64,
    pub trips: u32,
    pub moves: u32,
    pub deportations: u32,
    pub cases_approved: u32,
    pub cases_refused: u32,
    pub businesses_founded: u32,
    pub reflections: u32,
    pub peak_cash: i64,
    pub peak_followers: u32,
    pub god_touches: u32,
    #[serde(default)]
    pub partners_total: u32,
    #[serde(default)]
    pub marriages: u32,
    #[serde(default)]
    pub breakups: u32,
    #[serde(default)]
    pub crimes: u32,
    #[serde(default)]
    pub jail_days: u32,
    /// Times together over the whole life (counted by the monthly couple step).
    #[serde(default)]
    pub intimate_times: u32,
    #[serde(default)]
    pub last_intimacy: Option<SimTime>,
    #[serde(default)]
    pub loans_taken: u32,
    #[serde(default)]
    pub interest_paid: i64,
    #[serde(default)]
    pub interest_earned: i64,
    #[serde(default)]
    pub defaults: u32,
}

/// What the player, as God, can do to a person. Every change goes through the event log, so it
/// replays, forks and survives like anything else that happens in the world.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub enum GodOp {
    SetCash { uah: f64 },
    AddCash { uah: f64 },
    /// health | energy | fitness | appearance | mood | skill, 0..100
    SetStat { stat: String, value: f32 },
    /// openness | conscientiousness | extraversion | agreeableness | neuroticism, 0..1
    SetTrait { name: String, value: f32 },
    SetJob { profession: Option<String>, wage_uah: f64 },
    MoveCity { city: String, district: String },
    SetCitizenship { country: String },
    GrantPermit { country: String, years: f64, allows_work: bool },
    ClearPermit,
    SetRelation { with: ResidentId, value: f32 },
    GiveItem { category: String, tier: Tier },
    SetFollowers { n: u32 },
    SetLanguage { lang: String, value: f32 },
    SetAge { years: u32 },
    SetOwnsHome { value: bool },
    Rename { name: String },
    Kill,
    Revive,
    /// An inner voice: the person finds the text among their thoughts and is woken to react.
    Whisper { text: String },
    Memory { text: String, #[serde(default)] replace: Option<usize> },
    Meeting { text: String },
    Stipend { uah: u32 },
    Shock { percent: u8 },
    Attention { weeks: u8 },
    Observe { enabled: bool },
}

impl GodOp {
    /// A short plain description for the diary and the event feed.
    pub fn describe(&self) -> String {
        match self {
            GodOp::SetCash { uah } => format!("my savings became {uah:.0} UAH"),
            GodOp::AddCash { uah } if *uah >= 0.0 => format!("I suddenly received {uah:.0} UAH"),
            GodOp::AddCash { uah } => format!("I suddenly lost {:.0} UAH", -uah),
            GodOp::SetStat { stat, value } => format!("my {stat} changed to {value:.0}"),
            GodOp::SetTrait { name, .. } => format!("my {name} changed"),
            GodOp::SetJob { profession, .. } => format!("my work became: {}", profession.clone().unwrap_or_else(|| "none".into())),
            GodOp::MoveCity { city, .. } => format!("I found myself in {city}"),
            GodOp::SetCitizenship { country } => format!("I became a citizen of {country}"),
            GodOp::GrantPermit { country, .. } => format!("I was given the right to live in {country}"),
            GodOp::ClearPermit => "my residence permit vanished".into(),
            GodOp::SetRelation { .. } => "a relationship changed".into(),
            GodOp::GiveItem { category, .. } => format!("I was given: {category}"),
            GodOp::SetFollowers { n } => format!("my audience became {n}"),
            GodOp::SetLanguage { lang, .. } => format!("my {lang} changed"),
            GodOp::SetAge { years } => format!("I turned {years}"),
            GodOp::SetOwnsHome { value } => if *value { "I got a home".into() } else { "I lost my home".into() },
            GodOp::Rename { name } => format!("I am now called {name}"),
            GodOp::Kill => "I died".into(),
            GodOp::Revive => "I came back to life".into(),
            GodOp::Meeting { text } => format!("Встреча: {text}"),
            GodOp::Stipend { uah } => format!("Ежемесячная выплата: {uah} ₴"),
            GodOp::Shock { percent } => format!("Потеряно {percent}% наличных"),
            GodOp::Memory { .. } => "I remembered something".into(),
            GodOp::Observe { .. } | GodOp::Attention { .. } => String::new(),
            GodOp::Whisper { .. } => "a voice spoke to me".into(),
        }
    }
}

// ---- portrait: the full description of a person, written once by a strong model -----------------

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Appearance {
    pub height_cm: f32,
    pub build: String,
    pub hair: String,
    pub eyes: String,
    pub skin: String,
    pub face: String,
    pub style: String,
    pub voice: String,
    pub distinguishing: String,
    /// 0..100, how striking the person looks. Feeds the body stat `appearance`.
    pub attractiveness: f32,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct MindProfile {
    /// 0..100. Lifts the person's work skill and how fast they learn.
    pub intelligence: f32,
    pub talents: Vec<String>,
    pub education: String,
    pub learning_style: String,
    pub way_of_thinking: String,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct PersonalityProfile {
    pub summary: String,
    pub temperament: String,
    pub values: Vec<String>,
    pub fears: Vec<String>,
    pub dreams: Vec<String>,
    pub flaws: Vec<String>,
    pub quirks: Vec<String>,
    pub humor: String,
    pub speech_style: String,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct History {
    pub childhood: String,
    pub family: String,
    pub education_path: String,
    pub career: String,
    pub turning_points: Vec<String>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct DailyLife {
    pub home: String,
    pub habits: Vec<String>,
    pub hobbies: Vec<String>,
    pub tastes: String,
    pub wardrobe: String,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct RelationshipsProfile {
    pub love_life: String,
    pub friends: String,
    pub family_members: Vec<String>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Goals {
    pub short_term: Vec<String>,
    pub long_term: Vec<String>,
}

/// Everything about who a person is. Written in Russian for the reader, except `essence`, a short
/// first-person sketch in English that goes into the prompts of the model playing the person.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Portrait {
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub memories: Vec<String>,
    pub headline: String,
    pub essence: String,
    pub biography: String,
    pub appearance: Appearance,
    pub mind: MindProfile,
    pub personality: PersonalityProfile,
    pub history: History,
    pub daily_life: DailyLife,
    pub relationships: RelationshipsProfile,
    pub secrets: Vec<String>,
    pub goals: Goals,
}
