//! Bounded, read-only public R6 snapshot for the local search tab.
//! No query crosses the client boundary. No resident actions or durable index.
use super::{ApiError, AppState, events_db};
use aiworld_core::{sim::Sim, world::PostRec};
use axum::{
    Json,
    extract::State,
    http::{HeaderMap, StatusCode, header},
    response::{IntoResponse, Response},
};
use serde_json::{Value, json};
use std::collections::BTreeSet;

mod source;
#[cfg(test)]
mod tests;

pub(super) fn enabled() -> bool {
    std::env::var("AIWORLD_SEARCH109").as_deref() == Ok("1")
}

fn conflict() -> ApiError {
    ApiError(StatusCode::CONFLICT, "Search snapshot unavailable".into())
}

fn check(state: &AppState, headers: HeaderMap) -> Result<String, ApiError> {
    if !enabled() {
        return Err(ApiError(StatusCode::NOT_FOUND, "Search is off".into()));
    }
    if state.is_running() {
        return Err(ApiError(StatusCode::SERVICE_UNAVAILABLE, "Busy".into()));
    }
    let expected = headers.get("x-aiworld-world").and_then(|s| s.to_str().ok());
    state
        .world_id
        .clone()
        .filter(|w| !w.is_empty() && w.len() <= 96 && Some(w.as_str()) == expected)
        .ok_or_else(conflict)
}

fn response(value: Value) -> Response {
    ([(header::CACHE_CONTROL, "no-store")], Json(value)).into_response()
}

pub(super) async fn scope(State(s): State<AppState>, h: HeaderMap) -> Result<Response, ApiError> {
    let world = check(&s, h)?;
    let revision = s.db(events_db::last_seq).await?;
    Ok(response(json!({"world_id":world,"revision":revision})))
}

pub(super) async fn catalog(State(s): State<AppState>, h: HeaderMap) -> Result<Response, ApiError> {
    let world = check(&s, h)?;
    let result = s
        .query(Box::new(move |sim| {
            project(sim, &world).ok_or((StatusCode::CONFLICT, "Search unavailable".into()))
        }))
        .await?;
    if s.is_running() || result["revision"].as_i64() != Some(s.db(events_db::last_seq).await?) {
        return Err(conflict());
    }
    Ok(response(result))
}

// Legacy public R6 *only*. A gated platform requires its own Find+Open adapter;
// never append raw events, account records or feeds here.
fn project(sim: &Sim, world: &str) -> Option<Value> {
    let w = &sim.world;
    if w.residents.values().any(|r| r.real)
        || sim.store.meta_get("studio").ok()?.as_deref() == Some("pending")
        || sim.store.meta_get("now").ok()? != Some(w.now.0.to_string())
    {
        return None;
    }
    let mut revision = 0i64;
    for (kind, n) in sim.store.event_counts().ok()? {
        if matches!(kind.as_str(), "social_v7" | "reaction_v7" | "boundary_v7") {
            return None;
        }
        revision = revision.checked_add(n)?;
    }
    if !(1..=9_007_199_254_740_991).contains(&revision) {
        return None;
    }
    let mut unique = BTreeSet::new();
    if w.posts.iter().any(|p| p.id == 0 || !unique.insert(p.id)) {
        return None;
    }

    // Same 60-post window as #101; use the original author ID, not the byline.
    let posts: Vec<&PostRec> = w
        .posts
        .iter()
        .rev()
        .filter(|p| p.at <= w.now && w.residents.get(&p.author).is_some_and(|r| r.alive))
        .take(60)
        .collect();
    let seqs = source::confirm(sim, world, revision, &posts)?;
    let mut documents = Vec::new();
    let mut bytes = 0;
    for p in posts {
        let r = w.residents.get(&p.author)?;
        if p.at.0 < 0
            || r.id != p.author
            || r.id == 0
            || r.name.trim().is_empty()
            || r.name.len() > 1024
            || p.text.len() > 65536
            || p.topic.len() > 1024
        {
            return None;
        }
        bytes += r.name.len() + p.text.len() + p.topic.len();
        if bytes > 512 * 1024 {
            return None;
        }
        let seq = *seqs.get(&p.id)?;
        if !(1..=revision).contains(&seq) {
            return None;
        }
        documents.push(json!({
            "target":{"world_id":world,"kind":"post","id":p.id,"version":1,"app_id":8},
            "author":r.id,"name":r.name,"title":p.topic,"text":p.text,
            "published_minute":p.at.0,"source_seq":seq,"expires_minute":null,
            "visibility":"public","public_context":true,"status":"live","listed":true
        }));
    }
    Some(
        json!({"world_id":world,"revision":revision,"now_minute":w.now.0,
        "source":source::NAME,"documents":documents}),
    )
}
