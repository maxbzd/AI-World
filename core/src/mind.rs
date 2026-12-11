//! The boundary between the deterministic world and whatever does the thinking.
//!
//! A `Mind` is a language model (or a stand-in). It never sees prices it could invent or dice it
//! could roll; it reads a `ResidentView` and returns words or choices. `Brain` wraps a mind with a
//! persistent cache: every call is stored by a hash of its request, so a finished world can be
//! replayed with zero model calls, and an identical question is never paid for twice.

use crate::model::*;
use crate::rng::fnv1a;
use crate::store::Store;
use anyhow::{Result, bail};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct NearbyView {
    pub id: ResidentId,
    pub name: String,
    pub closeness: f32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct InboxView {
    pub from_id: ResidentId,
    pub from: String,
    pub text: String,
    pub date: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct PostView {
    pub author_id: ResidentId,
    pub author: String,
    pub text: String,
    pub likes: u32,
    pub date: String,
    /// Shown because it is popular, not because the resident follows the author.
    pub trending: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct BusinessView {
    pub id: BusinessId,
    pub name: String,
    pub archetype: String,
    pub cash_uah: f64,
    pub employees: usize,
    pub target_staff: u32,
    pub revenue_last_uah: f64,
    pub profit_last_uah: f64,
    pub reputation: f32,
    pub months_open: u32,
    pub seeking_funding: bool,
    /// What a new hire typically earns here, UAH a month in 2019 money.
    pub typical_wage_uah: f64,
    pub products: Vec<ProductView>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ProductView {
    pub id: u32,
    pub name: String,
    /// Today's price in UAH.
    pub price_uah: f64,
    pub quality: f32,
}

/// A business a resident could buy from.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ShopView {
    pub id: BusinessId,
    pub name: String,
    pub archetype: String,
    pub district: String,
    pub reputation: f32,
    pub products: Vec<ProductView>,
}

/// A place the resident could go to, with what the law says about it for their passport today.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct DestinationView {
    pub city: String,
    pub name: String,
    pub country: String,
    /// Main language id of the country.
    pub language: String,
    /// citizen | permit | visitor | need_visa | closed | unknown
    pub entry: String,
    pub can_relocate: bool,
    /// Residence route ids open to this resident.
    pub routes: Vec<String>,
    pub summary: String,
}

/// What the resident had in front of them when they decided, which the judge needs to carry out a
/// wish like "reply to Ihor" or "travel to Warsaw": by the time the wish is resolved the mail counts
/// as read and the scheduler-built lists are not part of a freshly computed view.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct DecisionContext {
    pub inbox: Vec<InboxView>,
    pub destinations: Vec<DestinationView>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct OpeningView {
    pub id: BusinessId,
    pub name: String,
    pub archetype: String,
    pub wage_uah: f64,
    pub district: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct FundingView {
    pub id: BusinessId,
    pub name: String,
    pub archetype: String,
    pub owner: String,
    pub ask_uah: f64,
    pub equity_pct: f32,
    pub revenue_last_uah: f64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ResidentView {
    pub id: ResidentId,
    pub name: String,
    pub age: u32,
    pub date: String,
    pub district: String,
    pub cash_uah: f64,
    pub job: Option<String>,
    pub mood: f32,
    pub health: f32,
    pub energy: f32,
    pub fitness: f32,
    pub appearance: f32,
    pub skill: f32,
    pub sex: Sex,
    pub traits: Traits,
    pub diary: Vec<String>,
    pub nearby: Vec<NearbyView>,
    pub owns: Vec<String>,
    pub followers: u32,
    pub following: u32,
    /// Unread private messages, newest last.
    pub inbox: Vec<InboxView>,
    pub feed: Vec<PostView>,
    /// A business this resident owns.
    pub my_business: Option<BusinessView>,
    pub employer: Option<String>,
    /// Businesses that are hiring.
    pub openings: Vec<OpeningView>,
    /// Businesses asking for investment (shown to residents with money to spare).
    pub funding_asks: Vec<FundingView>,
    /// Places to buy from, closest and best first.
    pub shops: Vec<ShopView>,
    pub city: String,
    pub citizenship: String,
    pub languages: Vec<(String, f32)>,
    /// Status lines: permits, visas, applications, offers, trips.
    pub legal: Vec<String>,
    /// What the resident has found out about moving abroad.
    pub knowledge: Vec<String>,
    /// Other places to go (filled in by the scheduler, which knows the law).
    pub destinations: Vec<DestinationView>,
    /// A short first-person sketch of who this person is (empty before casting).
    #[serde(default)]
    pub essence: String,
    /// 0..100, from the portrait (0 before casting).
    #[serde(default)]
    pub intelligence: f32,
    /// Love life in a sentence (empty for children).
    #[serde(default)]
    pub relationship: String,
    /// Bank lines: deposit, loans, credit score, home.
    #[serde(default)]
    pub bank: Vec<String>,
    /// Education and job history lines.
    #[serde(default)]
    pub career: Vec<String>,
    /// Children, pregnancy, parents.
    #[serde(default)]
    pub family: Vec<String>,
    /// Illnesses and whether they are being treated.
    #[serde(default)]
    pub health_lines: Vec<String>,
    /// Criminal record and open (unsolved) crimes.
    #[serde(default)]
    pub law_lines: Vec<String>,
    /// The exchange, shown to people with money to invest: a few listed companies.
    #[serde(default)]
    pub market: Vec<String>,
    /// Creative works in the making or out.
    #[serde(default)]
    pub works: Vec<String>,
    /// What the real world is doing right now (quarantine, war).
    #[serde(default)]
    pub situation: Vec<String>,
    /// The person's groups and a few open ones to join.
    #[serde(default)]
    pub groups: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ReflectRequest {
    pub view: ResidentView,
    pub reason: WakeReason,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ReflectResponse {
    pub thought: String,
    /// Free-text things the resident wants to do now. At most three are acted on.
    pub intents: Vec<String>,
    /// Optional concrete actions for each intent (same index). When an intent has none, the
    /// judge asks the mind to decompose it separately.
    #[serde(default)]
    pub actions: Vec<Vec<Primitive>>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct DecomposeRequest {
    pub view: ResidentView,
    pub intent: String,
}

/// A wish nothing in the world's rules covers (write a novel, adopt a dog, go on a pilgrimage).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ImproviseRequest {
    pub view: ResidentView,
    pub wish: String,
}

/// What an arbiter says happens. Every number is a proposal that code clamps to what one wish can
/// plausibly do; the narration goes into the person's diary.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Improvisation {
    pub possible: bool,
    pub outcome: String,
    pub cost_uah: f64,
    pub income_uah: f64,
    pub hours: f64,
    pub mood: f32,
    pub energy: f32,
    pub health: f32,
    pub fitness: f32,
    pub appearance: f32,
    pub skill: f32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SocialRequest {
    pub view: ResidentView,
    pub to: ResidentId,
    pub text: String,
}

/// Counters a mind keeps about the calls it made (zero for local stand-ins).
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Usage {
    pub calls: u64,
    pub retries: u64,
    pub parse_failures: u64,
    pub errors: u64,
    pub prompt_tokens: u64,
    pub completion_tokens: u64,
    /// Replies where the provider said it served a different model than the one requested.
    pub substituted: u64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct BusinessRequest {
    pub view: ResidentView,
    pub name: String,
    pub archetype: String,
    pub pitch: String,
    pub capital_uah: f64,
}

pub trait Mind: Send + Sync {
    /// Identity used in the call cache: change the model, change the name.
    fn name(&self) -> &str;
    /// The resident reflects on their life and decides what to do.
    fn reflect(&self, req: &ReflectRequest) -> Result<ReflectResponse>;
    /// Turn a free-text wish into basic world actions.
    fn decompose(&self, req: &DecomposeRequest) -> Result<Vec<Primitive>>;
    /// Probability that a social move lands well. Money and time are decided by code.
    fn social(&self, req: &SocialRequest) -> Result<f64>;
    /// How well a business idea suits the market, 0..1. Only a rating: demand, costs and survival
    /// are computed by code from the archetype's numbers. Minds without an opinion answer 0.5.
    fn assess_business(&self, _req: &BusinessRequest) -> Result<f64> {
        Ok(0.5)
    }
    /// Decides what plausibly happens when a person tries something no rule covers. The default
    /// (and the mock) answer: a small, harmless pastime.
    fn improvise(&self, req: &ImproviseRequest) -> Result<Improvisation> {
        Ok(Improvisation { possible: true, outcome: format!("spent some time on it: {}", req.wish), hours: 2.0, mood: 1.0, ..Default::default() })
    }
    /// Writes the full portrait of a person. The default is the rule-based writer.
    fn create_character(&self, req: &crate::casting::CharacterRequest) -> Result<Portrait> {
        Ok(crate::casting::rule_based(req))
    }
    fn usage(&self) -> Option<Usage> {
        None
    }
    /// Whether answers are worth keeping in the call cache. A free, deterministic stand-in is
    /// recomputed instead: storing its calls would only fill the world file.
    fn cacheable(&self) -> bool {
        true
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CacheMode {
    /// Call the mind on a cache miss and remember the answer.
    Record,
    /// A cache miss is an error: the run must be reproducible from the log alone.
    Replay,
}

pub struct Brain {
    minds: Vec<Box<dyn Mind>>,
    mode: CacheMode,
    /// The strong model that writes characters (otherwise the first mind does).
    caster: Option<Box<dyn Mind>>,
}

impl Brain {
    pub fn new(mind: Box<dyn Mind>, mode: CacheMode) -> Self {
        Brain { minds: vec![mind], mode, caster: None }
    }

    /// Several minds share the population: resident `id` is served by mind `(id - 1) % n`,
    /// which makes "same person, different brain" experiments a matter of configuration.
    pub fn mixed(minds: Vec<Box<dyn Mind>>, mode: CacheMode) -> Self {
        assert!(!minds.is_empty(), "a brain needs at least one mind");
        Brain { minds, mode, caster: None }
    }

    fn mind_for(&self, resident: ResidentId) -> &dyn Mind {
        self.minds[(resident as usize).saturating_sub(1) % self.minds.len()].as_ref()
    }

    pub fn usage(&self) -> Vec<(String, Usage)> {
        self.minds.iter().filter_map(|m| m.usage().map(|u| (m.name().to_string(), u))).collect()
    }

    fn cached<Q: Serialize, R: Serialize + DeserializeOwned>(
        &self,
        store: &Store,
        resident: ResidentId,
        kind: &str,
        req: &Q,
        call: impl Fn(&dyn Mind) -> Result<R>,
    ) -> Result<R> {
        let mind = self.mind_for(resident);
        if !mind.cacheable() {
            return call(mind);
        }
        let req_json = serde_json::to_string(req)?;
        let key = format!("{:016x}", fnv1a(format!("{}\n{kind}\n{req_json}", mind.name()).as_bytes()));
        if let Some((stored_req, resp)) = store.llm_get(&key)? {
            if stored_req != req_json {
                bail!("model-call cache key collision for {kind} {key}");
            }
            return Ok(serde_json::from_str(&resp)?);
        }
        if self.mode == CacheMode::Replay {
            bail!("replay miss: {kind} {key} is not in the recorded model calls; request: {}", req_json.chars().take(6000).collect::<String>());
        }
        // A mind that keeps failing (rate limit, broken format) must not stop the whole world: the
        // others are tried in turn, and the answer is filed under the assigned mind's key too, so a
        // replay finds it.
        let (resp, served_by) = match call(mind) {
            Ok(r) => (r, mind.name().to_string()),
            Err(first) => {
                let mut out = None;
                for other in self.minds.iter().filter(|m| m.name() != mind.name()) {
                    if let Ok(r) = call(other.as_ref()) {
                        eprintln!("note: {} failed on {kind} for resident {resident} ({first:#}); answered by {}", mind.name(), other.name());
                        out = Some((r, other.name().to_string()));
                        break;
                    }
                }
                match out {
                    Some(x) => x,
                    None => return Err(first),
                }
            }
        };
        store.llm_put(&key, kind, &served_by, &req_json, &serde_json::to_string(&resp)?)?;
        Ok(resp)
    }

    pub fn reflect(&self, store: &Store, req: &ReflectRequest) -> Result<ReflectResponse> {
        self.cached(store, req.view.id, "reflect", req, |m| m.reflect(req))
    }

    pub fn decompose(&self, store: &Store, req: &DecomposeRequest) -> Result<Vec<Primitive>> {
        self.cached(store, req.view.id, "decompose", req, |m| m.decompose(req))
    }

    /// Chooses the model that writes characters.
    pub fn set_caster(&mut self, mind: Box<dyn Mind>) {
        self.caster = Some(mind);
    }

    pub fn create_character(&self, store: &Store, req: &crate::casting::CharacterRequest) -> Result<Portrait> {
        let mind: &dyn Mind = self.caster.as_deref().unwrap_or_else(|| self.minds[0].as_ref());
        let req_json = serde_json::to_string(req)?;
        let key = format!("{:016x}", fnv1a(format!("{}\ncharacter\n{req_json}", mind.name()).as_bytes()));
        if let Some((_, resp)) = store.llm_get(&key)? {
            return Ok(serde_json::from_str(&resp)?);
        }
        if self.mode == CacheMode::Replay {
            bail!("replay miss: character {key}");
        }
        let resp = mind.create_character(req)?;
        store.llm_put(&key, "character", mind.name(), &req_json, &serde_json::to_string(&resp)?)?;
        Ok(resp)
    }

    pub fn improvise(&self, store: &Store, req: &ImproviseRequest) -> Result<Improvisation> {
        self.cached(store, req.view.id, "improvise", req, |m| m.improvise(req))
    }

    pub fn assess_business(&self, store: &Store, req: &BusinessRequest) -> Result<f64> {
        self.cached(store, req.view.id, "assess_business", req, |m| m.assess_business(req))
    }

    pub fn social(&self, store: &Store, req: &SocialRequest) -> Result<f64> {
        self.cached(store, req.view.id, "social", req, |m| m.social(req))
    }
}
