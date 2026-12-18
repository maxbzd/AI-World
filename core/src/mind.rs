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
use std::collections::HashMap;
use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex};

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
    /// Subset for which the resident currently meets the requirements.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub eligible_routes: Vec<String>,
    #[serde(default)]
    pub has_offer: bool,
    pub summary: String,
}

/// What the resident had in front of them when they decided, which the judge needs to carry out a
/// wish like "reply to Ihor" or "travel to Warsaw": by the time the wish is resolved the mail counts
/// as read and the scheduler-built lists are not part of a freshly computed view.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct DecisionContext {
    pub inbox: Vec<InboxView>,
    pub destinations: Vec<DestinationView>,
    #[serde(default)]
    pub move_plan: Option<MovePlanView>,
    #[serde(default)]
    pub finance: Vec<String>,
}

/// A decided move and what to do about it next. `action` is the step as an action the resident can
/// simply take; `None` means waiting (for a decision, for the money) or nothing more to do.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct MovePlanView {
    pub city: String,
    pub name: String,
    pub text: String,
    pub action: Option<Primitive>,
    /// The way is shut (the border is closed to this person): the plan should be dropped.
    #[serde(default)]
    pub hopeless: bool,
}

/// Someone the resident knows or lives next to, with enough said about them to decide on.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct PersonView {
    pub id: ResidentId,
    pub name: String,
    pub age: u32,
    pub job: Option<String>,
    pub district: String,
    pub closeness: f32,
    /// How the two know each other and when they last spoke, in words.
    pub note: String,
}

/// The recent private conversation with one person, oldest line first.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ThreadView {
    pub with_id: ResidentId,
    pub with: String,
    pub lines: Vec<String>,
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
pub struct DecisionOptions {
    pub can_ask_raise: bool,
    pub can_buy_home: bool,
    pub can_borrow_30k: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ResidentView {
    /// Known constraints at decision time. Execution still checks the current state independently.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub options: Option<DecisionOptions>,
    /// None: off. Empty: may ask. Non-empty: final pass with the results in recalled.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub lookup: Option<String>,
    #[serde(default)]
    pub society: crate::society::Perspective,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub initiatives: Vec<crate::initiatives::Card>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub sources: Vec<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub projects: Vec<crate::projects::Project>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub expecting: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub recalled: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub plans: Vec<crate::agenda::Plan>,
    pub id: ResidentId,
    pub name: String,
    pub age: u32,
    pub date: String,
    pub district: String,
    pub cash_uah: f64,
    pub job: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub occupation: Option<crate::model::Occupation>,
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
    /// The move this person has decided on, with the next step worked out by the world.
    #[serde(default)]
    pub move_plan: Option<MovePlanView>,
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
    /// Property and vehicles owned, one line each (with the ids the actions refer to).
    #[serde(default)]
    pub assets: Vec<String>,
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
    /// Pay, payday, regular costs, savings and debts in plain words (filled in by the scheduler).
    #[serde(default)]
    pub finance: Vec<String>,
    /// People worth knowing about: friends, recent contacts, the nearest neighbours.
    #[serde(default)]
    pub people: Vec<PersonView>,
    /// The last lines of the conversations that matter right now.
    #[serde(default)]
    pub threads: Vec<ThreadView>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ReflectRequest {
    pub view: ResidentView,
    pub reason: WakeReason,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ReflectResponse {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub lookup: Option<String>,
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
    /// A change of key alone does not make a different fallback model.
    fn fallback_identity(&self) -> (&str, &str) {
        ("", self.name())
    }
    fn allows_lookup(&self) -> bool {
        false
    }
    fn prefers(&self, _task: &str) -> bool {
        false
    }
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
    /// Structural property, not a health check. Override only if this mind can
    /// *never* launch a speculative call. Keep the conservative default for
    /// providers whose caching capabilities might change.
    fn never_prefetches(&self) -> bool { false }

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

/// The shared state of a `Brain`: what the background threads asking models ahead of time need.
pub struct BrainCore {
    minds: Vec<Box<dyn Mind>>,
    mode: CacheMode,
    /// The strong model that writes characters (otherwise the first mind does).
    caster: Option<Box<dyn Mind>>,
    /// Consecutive failures of each mind and how many calls were skipped while it was benched.
    fails: Vec<AtomicU32>,
    skips: Vec<AtomicU32>,
    /// Questions being asked ahead of their turn, by cache key.
    flights: Mutex<HashMap<String, Arc<Flight>>>,
    /// Questions asked ahead, and how many of those answers were used by the resident's own turn.
    spec_made: AtomicU64,
    spec_used: AtomicU64,
}

pub struct Brain {
    core: Arc<BrainCore>,
}

impl std::ops::Deref for Brain {
    type Target = BrainCore;
    fn deref(&self) -> &BrainCore {
        &self.core
    }
}

/// A mind that fails this many calls in a row is benched: its residents are answered by the other
/// minds, and it is tried again only on every `BENCH_PROBE_EVERY`-th call, so a model that answers
/// with empty text (or is out of quota) stops costing a full round of retries on every resident.
const BENCH_AFTER_FAILS: u32 = 6;
const BENCH_PROBE_EVERY: u32 = 20;

/// A reflection being asked of a model on a background thread, before its resident's turn.
struct Flight {
    req_json: String,
    /// (mind that answered, answer as JSON) or the reason it failed. `None` while still asking.
    done: Mutex<Option<std::result::Result<(String, String), String>>>,
    ready: Condvar,
}

fn call_key(mind: &str, kind: &str, req_json: &str) -> String {
    format!("{:016x}", fnv1a(format!("{mind}\n{kind}\n{req_json}").as_bytes()))
}

impl BrainCore {
    fn mind_index(&self, resident: ResidentId, kind: &str) -> usize {
        let slot = (resident as usize).saturating_sub(1);
        let candidates = || self.minds.iter().enumerate().filter(|(_, m)| m.prefers(kind));
        let n = candidates().count();
        if n == 0 {
            slot % self.minds.len()
        } else {
            candidates().nth(slot % n).unwrap().0
        }
    }
    fn mind_for(&self, resident: ResidentId, kind: &str) -> &dyn Mind {
        self.minds[self.mind_index(resident, kind)].as_ref()
    }

    /// Asks the resident's own mind; if it fails (rate limit, broken format) the others are tried in
    /// turn. Returns the answer and the name of the mind that gave it.
    fn call_with_fallback<R>(
        &self,
        resident: ResidentId,
        kind: &str,
        call: impl Fn(&dyn Mind) -> Result<R>,
    ) -> Result<(R, String)> {
        let idx = self.mind_index(resident, kind);
        let mind = self.minds[idx].as_ref();
        let benched = self.fails[idx].load(Ordering::Relaxed) >= BENCH_AFTER_FAILS && self.skips[idx].fetch_add(1, Ordering::Relaxed) % BENCH_PROBE_EVERY != 0;
        let first = if benched { Err(anyhow::anyhow!("benched after repeated failures")) } else { call(mind) };
        match first {
            Ok(r) => {
                self.fails[idx].store(0, Ordering::Relaxed);
                Ok((r, mind.name().to_string()))
            }
            Err(first) => {
                if !benched && self.fails[idx].fetch_add(1, Ordering::Relaxed) + 1 == BENCH_AFTER_FAILS {
                    eprintln!("note: {} failed {BENCH_AFTER_FAILS} calls in a row ({first:#}); the other minds answer for it, it is retried every {BENCH_PROBE_EVERY}th call", mind.name());
                }
                let mut tried = std::collections::HashSet::from([mind.fallback_identity()]);
                for other in self.minds.iter().filter(|m| tried.insert(m.fallback_identity())) {
                    if let Ok(r) = call(other.as_ref()) {
                        if !benched {
                            eprintln!("note: {} failed on {kind} for resident {resident} ({first:#}); answered by {}", mind.name(), other.name());
                        }
                        return Ok((r, other.name().to_string()));
                    }
                }
                Err(first)
            }
        }
    }
}

impl Brain {
    pub fn new(mind: Box<dyn Mind>, mode: CacheMode) -> Self {
        Self::mixed(vec![mind], mode)
    }

    /// Several minds share the population: resident `id` is served by mind `(id - 1) % n`,
    /// which makes "same person, different brain" experiments a matter of configuration.
    pub fn mixed(minds: Vec<Box<dyn Mind>>, mode: CacheMode) -> Self {
        assert!(!minds.is_empty(), "a brain needs at least one mind");
        let n = minds.len();
        Brain {
            core: Arc::new(BrainCore {
                minds,
                mode,
                caster: None,
                fails: (0..n).map(|_| AtomicU32::new(0)).collect(),
                skips: (0..n).map(|_| AtomicU32::new(0)).collect(),
                flights: Mutex::new(HashMap::new()),
                spec_made: AtomicU64::new(0),
                spec_used: AtomicU64::new(0),
            }),
        }
    }

    fn task(&self, reason: WakeReason) -> &'static str {
        let task = match reason {
            WakeReason::Weekly => "reflect",
            WakeReason::Message => "message",
            WakeReason::Deadline | WakeReason::Distress => "urgent",
        };
        if self.minds.iter().any(|m| m.prefers(task) || m.prefers("reflect")) {
            task
        } else {
            "reflect"
        }
    }

    pub(crate) fn no_speculative_work(&self) -> bool {
        self.mode == CacheMode::Replay || self.minds.iter().all(|m| m.never_prefetches())
    }

    pub fn allows_lookup(&self, id: ResidentId, reason: WakeReason) -> bool {
        self.mind_for(id, self.task(reason)).allows_lookup()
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
    ) -> Result<(R,String)> {
        let mind = self.mind_for(resident, kind);
        if !mind.cacheable() {
            return Ok((call(mind)?,mind.name().to_owned()));
        }
        let req_json = serde_json::to_string(req)?;
        let key = call_key(mind.name(), kind, &req_json);
        if let Some((stored_req, resp, served_by)) = store.llm_get_with_model(&key)? {
            if stored_req != req_json {
                bail!("model-call cache key collision for {kind} {key}");
            }
            return Ok((serde_json::from_str(&resp)?,served_by));
        }
        // The same question may already be on its way: wait for that answer instead of asking again.
        let flight = self.flights.lock().unwrap().remove(&key);
        if let Some(f) = flight {
            let mut done = f.done.lock().unwrap();
            while done.is_none() {
                done = f.ready.wait(done).unwrap();
            }
            if let Some(Ok((served_by, resp_json))) = done.take() {
                store.llm_put(&key, kind, &served_by, &req_json, &resp_json)?;
                self.spec_used.fetch_add(1, Ordering::Relaxed);
                return Ok((serde_json::from_str(&resp_json)?,served_by));
            }
        }
        if self.mode == CacheMode::Replay {
            bail!("replay miss: {kind} {key} is not in the recorded model calls; request: {}", req_json.chars().take(6000).collect::<String>());
        }
        // The answer is filed under the assigned mind's key even when another mind gave it, so a
        // replay finds it.
        let (resp, served_by) = self.call_with_fallback(resident, kind, call)?;
        store.llm_put(&key, kind, &served_by, &req_json, &serde_json::to_string(&resp)?)?;
        Ok((resp,served_by))
    }

    /// Starts asking a weekly reflection of its model on a background thread, so the answer is
    /// there (or on its way) when the resident's turn comes. Does nothing when the call is not
    /// cacheable, the world is replaying, or the question is already answered or on its way. The
    /// answer is filed under the exact request: a resident whose world changed in the meantime
    /// builds a different request, misses it, and is asked afresh, so asking ahead can waste a call
    /// but never changes what happens. Returns whether a question was started.
    pub fn start_reflect(&self, store: &Store, req: ReflectRequest) -> Result<bool> {
        if req.reason != WakeReason::Weekly {
            return Ok(false);
        }
        let resident = req.view.id;
        let mind = self.mind_for(resident, "reflect");
        if !mind.cacheable() || self.mode == CacheMode::Replay {
            return Ok(false);
        }
        let req_json = serde_json::to_string(&req)?;
        let key = call_key(mind.name(), "reflect", &req_json);
        if store.llm_get(&key)?.is_some() {
            return Ok(false);
        }
        let flight = Arc::new(Flight { req_json, done: Mutex::new(None), ready: Condvar::new() });
        {
            let mut flights = self.flights.lock().unwrap();
            if flights.contains_key(&key) {
                return Ok(false);
            }
            flights.insert(key, flight.clone());
        }
        self.spec_made.fetch_add(1, Ordering::Relaxed);
        let core = self.core.clone();
        std::thread::spawn(move || {
            let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                core.call_with_fallback(resident, "reflect", |m| m.reflect(&req)).and_then(|(resp, served_by)| Ok((served_by, serde_json::to_string(&resp)?))).map_err(|e| format!("{e:#}"))
            }))
            .unwrap_or_else(|_| Err("the call panicked".to_string()));
            *flight.done.lock().unwrap() = Some(outcome);
            flight.ready.notify_all();
        });
        Ok(true)
    }

    /// Waits for every question still on its way and files the answers nobody asked for in the
    /// call cache: they were paid for, and a later run of the same world will find them.
    pub fn finish_flights(&self, store: &Store) -> Result<()> {
        let flights: Vec<(String, Arc<Flight>)> = self.flights.lock().unwrap().drain().collect();
        for (key, f) in flights {
            let mut done = f.done.lock().unwrap();
            while done.is_none() {
                done = f.ready.wait(done).unwrap();
            }
            if let Some(Ok((served_by, resp_json))) = done.take() {
                store.llm_put(&key, "reflect", &served_by, &f.req_json, &resp_json)?;
            }
        }
        Ok(())
    }

    /// (questions asked ahead, how many of the answers were used).
    pub fn spec_stats(&self) -> (u64, u64) {
        (self.spec_made.load(Ordering::Relaxed), self.spec_used.load(Ordering::Relaxed))
    }

    pub fn reflect(&self, store: &Store, req: &ReflectRequest) -> Result<ReflectResponse> {
        Ok(self.reflect_with_source(store,req)?.0)
    }

    pub fn reflect_with_source(&self, store: &Store, req: &ReflectRequest) -> Result<(ReflectResponse,String)> {
        self.cached(store, req.view.id, self.task(req.reason), req, |m| m.reflect(req))
    }

    pub fn decompose(&self, store: &Store, req: &DecomposeRequest) -> Result<Vec<Primitive>> {
        Ok(self.cached(store, req.view.id, "decompose", req, |m| m.decompose(req))?.0)
    }

    /// Chooses the model that writes characters.
    pub fn set_caster(&mut self, mind: Box<dyn Mind>) {
        Arc::get_mut(&mut self.core).expect("the caster is chosen before the brain is shared").caster = Some(mind);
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
        Ok(self.cached(store, req.view.id, "improvise", req, |m| m.improvise(req))?.0)
    }

    pub fn assess_business(&self, store: &Store, req: &BusinessRequest) -> Result<f64> {
        Ok(self.cached(store, req.view.id, "assess_business", req, |m| m.assess_business(req))?.0)
    }

    pub fn social(&self, store: &Store, req: &SocialRequest) -> Result<f64> {
        Ok(self.cached(store, req.view.id, "social", req, |m| m.social(req))?.0)
    }
}

/// A made-up resident for a test question: checks that a key and a model work, and how fast.
pub fn sample_view() -> ResidentView {
    ResidentView {
        options: None,
        lookup: None,
        society: Default::default(),
        initiatives: vec![],
        sources: vec![],
        projects: vec![],
        expecting: vec![],
        recalled: vec![],
        plans: vec![],
        id: 1,
        name: "Olena Moroz".into(),
        age: 34,
        date: "2019-03-12".into(),
        district: "podilskyi".into(),
        cash_uah: 8400.0,
        job: Some("teacher".into()),
        occupation: None,
        mood: 42.0,
        health: 78.0,
        energy: 51.0,
        fitness: 33.0,
        appearance: 48.0,
        skill: 30.0,
        sex: Sex::Female,
        traits: Traits { openness: 0.7, conscientiousness: 0.4, extraversion: 0.3, agreeableness: 0.6, neuroticism: 0.7 },
        diary: vec!["2019-03-05: I wanted to 'go work out' -> trained 1.5h without a gym".into(), "2019-03-08: I wanted to 'get a haircut' -> could not afford haircut (363 UAH)".into()],
        nearby: vec![NearbyView { id: 7, name: "Ihor Kovalenko".into(), closeness: 0.2 }],
        owns: vec![],
        followers: 12,
        following: 3,
        inbox: vec![InboxView { from_id: 7, from: "Ihor Kovalenko".into(), text: "Hi Olena, are you free for coffee on Saturday?".into(), date: "2019-03-11".into() }],
        feed: vec![],
        my_business: None,
        employer: None,
        openings: vec![],
        funding_asks: vec![],
        shops: vec![],
        city: "kyiv".into(),
        citizenship: "UA".into(),
        languages: vec![("uk".into(), 1.0), ("en".into(), 0.4)],
        legal: vec!["Citizen of UA; lives in kyiv.".into()],
        knowledge: vec![],
        destinations: vec![],
        move_plan: None,
        essence: String::new(),
        intelligence: 0.0,
        relationship: String::new(),
        bank: vec![],
        assets: vec![],
        career: vec![],
        family: vec![],
        health_lines: vec![],
        law_lines: vec![],
        market: vec![],
        works: vec![],
        situation: vec![],
        groups: vec![],
        finance: vec!["Income: about 7000 UAH a month after tax from your employer (or pension); next payday 2019-03-15.".into(), "Regular costs: about 9500 UAH a month for housing (you rent) and food, charged on the 1st.".into()],
        people: vec![],
        threads: vec![],
    }

}
