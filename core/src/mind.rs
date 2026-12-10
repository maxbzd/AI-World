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

pub trait Mind: Send + Sync {
    /// Identity used in the call cache: change the model, change the name.
    fn name(&self) -> &str;
    /// The resident reflects on their life and decides what to do.
    fn reflect(&self, req: &ReflectRequest) -> Result<ReflectResponse>;
    /// Turn a free-text wish into basic world actions.
    fn decompose(&self, req: &DecomposeRequest) -> Result<Vec<Primitive>>;
    /// Probability that a social move lands well. Money and time are decided by code.
    fn social(&self, req: &SocialRequest) -> Result<f64>;
    fn usage(&self) -> Option<Usage> {
        None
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
}

impl Brain {
    pub fn new(mind: Box<dyn Mind>, mode: CacheMode) -> Self {
        Brain { minds: vec![mind], mode }
    }

    /// Several minds share the population: resident `id` is served by mind `(id - 1) % n`,
    /// which makes "same person, different brain" experiments a matter of configuration.
    pub fn mixed(minds: Vec<Box<dyn Mind>>, mode: CacheMode) -> Self {
        assert!(!minds.is_empty(), "a brain needs at least one mind");
        Brain { minds, mode }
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
        call: impl FnOnce(&dyn Mind) -> Result<R>,
    ) -> Result<R> {
        let mind = self.mind_for(resident);
        let req_json = serde_json::to_string(req)?;
        let key = format!("{:016x}", fnv1a(format!("{}\n{kind}\n{req_json}", mind.name()).as_bytes()));
        if let Some((stored_req, resp)) = store.llm_get(&key)? {
            if stored_req != req_json {
                bail!("model-call cache key collision for {kind} {key}");
            }
            return Ok(serde_json::from_str(&resp)?);
        }
        if self.mode == CacheMode::Replay {
            bail!("replay miss: {kind} {key} is not in the recorded model calls");
        }
        let resp = call(mind)?;
        store.llm_put(&key, kind, mind.name(), &req_json, &serde_json::to_string(&resp)?)?;
        Ok(resp)
    }

    pub fn reflect(&self, store: &Store, req: &ReflectRequest) -> Result<ReflectResponse> {
        self.cached(store, req.view.id, "reflect", req, |m| m.reflect(req))
    }

    pub fn decompose(&self, store: &Store, req: &DecomposeRequest) -> Result<Vec<Primitive>> {
        self.cached(store, req.view.id, "decompose", req, |m| m.decompose(req))
    }

    pub fn social(&self, store: &Store, req: &SocialRequest) -> Result<f64> {
        self.cached(store, req.view.id, "social", req, |m| m.social(req))
    }
}
