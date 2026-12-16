//! Public R6 observer window, not a resident action or a copy of the dossier.
//! No message history, wallet, address book, private journal or URL fetch.
use super::{ApiError, AppState};
use aiworld_core::sim::Sim;
use axum::{
    Json,
    extract::State,
    http::{HeaderMap, StatusCode},
};
use serde_json::{Value, json};

mod addresses;

/// A second Desktop window may change saves while this tab is idle.
/// No saves listing, journal access, simulation command or clock tick.
pub(super) async fn scope(State(state): State<AppState>) -> Json<Value> {
    Json(json!({"world_id":state.world_id}))
}

pub(super) async fn catalog(
    State(state): State<AppState>,
    headers: HeaderMap,
) -> Result<Json<Value>, ApiError> {
    read(state, headers, None).await
}

/// The POST body is an address or a historical Link, not a command. Keep
/// addresses out of URL history. Resolution and projection use the same Sim.
pub(super) async fn resolve(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(query): Json<Value>,
) -> Result<Json<Value>, ApiError> {
    read(state, headers, Some(query)).await
}

async fn read(
    state: AppState,
    headers: HeaderMap,
    query: Option<Value>,
) -> Result<Json<Value>, ApiError> {
    let expected = headers.get("x-aiworld-world").and_then(|s| s.to_str().ok());
    let Some(scope) = state
        .world_id
        .clone()
        .filter(|id| !id.is_empty() && id.len() <= 96 && expected == Some(id.as_str()))
    else {
        return Err(ApiError(StatusCode::CONFLICT, "world changed".into()));
    };
    if state.is_running() {
        return Err(ApiError(StatusCode::SERVICE_UNAVAILABLE, "busy".into()));
    }
    Ok(Json(
        state
            .query(Box::new(move |sim| Ok(project(sim, &scope, query))))
            .await?,
    ))
}

fn project(sim: &Sim, scope: &str, query: Option<Value>) -> Value {
    let w = &sim.world;
    // Only native R6 public posts. A future gated platform needs its own
    // authorisation at read time; do not append its event stream here.
    let names: Vec<_> = w
        .residents
        .values()
        .filter(|r| r.alive && !r.name.trim().is_empty() && r.name.len() <= 1024)
        .map(|r| json!({"id":r.id, "name":r.name, "visibility":"public"}))
        .collect();
    let posts: Vec<_> = w
        .posts
        .iter()
        .rev()
        .filter(|p| p.at <= w.now && w.residents.get(&p.author).is_some_and(|r| r.alive))
        .take(60)
        .filter(|p| p.text.len() <= 65536 && p.topic.len() <= 1024)
        .map(|p| {
            json!({
                "id":p.id, "author":p.author, "text":p.text, "topic":p.topic,
                "created_minute":p.at.0, "date":p.at.date_string(),
                "version":1, "visibility":"public"
            })
        })
        .collect();
    json!({
        "world_id":scope, "now_minute":w.now.0, "seed":w.seed.to_string(),
        "names":names, "posts":posts, "format":1,
        "resolution":query.map(|q| addresses::resolve(sim, scope, q))
    })
}
