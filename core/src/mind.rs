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

pub trait Mind {
    fn name(&self) -> &str;
    /// The resident reflects on their life and decides what to do.
    fn reflect(&self, req: &ReflectRequest) -> ReflectResponse;
    /// Turn a free-text wish into basic world actions.
    fn decompose(&self, req: &DecomposeRequest) -> Vec<Primitive>;
    /// Probability that a social move lands well. The only open-ended judgement the model makes;
    /// money and time are decided by code.
    fn social(&self, req: &SocialRequest) -> f64;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CacheMode {
    /// Call the mind on a cache miss and remember the answer.
    Record,
    /// A cache miss is an error: the run must be reproducible from the log alone.
    Replay,
}

pub struct Brain {
    mind: Box<dyn Mind>,
    mode: CacheMode,
}

impl Brain {
    pub fn new(mind: Box<dyn Mind>, mode: CacheMode) -> Self {
        Brain { mind, mode }
    }

    fn cached<Q: Serialize, R: Serialize + DeserializeOwned>(
        &self,
        store: &Store,
        kind: &str,
        req: &Q,
        call: impl FnOnce(&dyn Mind) -> R,
    ) -> Result<R> {
        let req_json = serde_json::to_string(req)?;
        let key = format!("{:016x}", fnv1a(format!("{kind}\n{req_json}").as_bytes()));
        if let Some((stored_req, resp)) = store.llm_get(&key)? {
            if stored_req != req_json {
                bail!("model-call cache key collision for {kind} {key}");
            }
            return Ok(serde_json::from_str(&resp)?);
        }
        if self.mode == CacheMode::Replay {
            bail!("replay miss: {kind} {key} is not in the recorded model calls");
        }
        let resp = call(self.mind.as_ref());
        store.llm_put(&key, kind, self.mind.name(), &req_json, &serde_json::to_string(&resp)?)?;
        Ok(resp)
    }

    pub fn reflect(&self, store: &Store, req: &ReflectRequest) -> Result<ReflectResponse> {
        self.cached(store, "reflect", req, |m| m.reflect(req))
    }

    pub fn decompose(&self, store: &Store, req: &DecomposeRequest) -> Result<Vec<Primitive>> {
        self.cached(store, "decompose", req, |m| m.decompose(req))
    }

    pub fn social(&self, store: &Store, req: &SocialRequest) -> Result<f64> {
        self.cached(store, "social", req, |m| m.social(req))
    }
}
