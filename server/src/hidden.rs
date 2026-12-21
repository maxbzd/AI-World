//! Single-player host selects the viewpoint; a URL/request never grants a resident identity.
use super::{ApiError, AppState};
use aiworld_core::social::hidden::{self, Move, Record};
use axum::{
    Json,
    extract::{Query, State},
    http::{StatusCode, header},
    response::{Html, IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::atomic::{AtomicU64, Ordering};
#[derive(Clone)]
pub(super) struct Session {
    scope: String,
    actor: Option<u32>,
    enabled: bool,
}
impl Session {
    pub fn new() -> Self {
        static N: AtomicU64 = AtomicU64::new(1);
        let ts = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        Self {
            scope: format!(
                "{ts:x}-{:x}-{:x}",
                std::process::id(),
                N.fetch_add(1, Ordering::Relaxed)
            ),
            actor: std::env::var("AIWORLD_CLUB_HERO")
                .ok()
                .and_then(|s| s.parse().ok())
                .filter(|n| *n > 0),
            enabled: std::env::var("AIWORLD_CLUBS").as_deref() == Ok("1"),
        }
    }
}
fn out(v: Value) -> Response {
    ([(header::CACHE_CONTROL, "no-store")], Json(v)).into_response()
}
pub async fn screen() -> impl IntoResponse {
    (
        [(header::CACHE_CONTROL, "no-store")],
        Html(include_str!("hidden.html")),
    )
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Read {
    room: Option<u8>,
    q: Option<String>,
    world: Option<String>,
}
pub async fn read(State(s): State<AppState>, Query(p): Query<Read>) -> Result<Response, ApiError> {
    let session = s.clubs.clone();
    if !session.enabled {
        return Ok(out(json!({"enabled":false})));
    }
    // A bookmark is not a capability. A desktop save has a host-provided stable ID;
    // an anonymous standalone instance can promise only a session-scoped link.
    let link_scope = s
        .world_id
        .as_deref()
        .map(|id| format!("save:{id}"))
        .unwrap_or_else(|| format!("session:{}", session.scope));
    if p.world.as_ref().is_some_and(|world| world != &link_scope) {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Ссылка из другого мира или сеанса".into(),
        ));
    }
    let q = p.q.unwrap_or_default();
    if q.len() > 240 {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Слишком длинный запрос".into(),
        ));
    }
    Ok(out(s
        .query(Box::new(move |sim| {
            if !sim.store.club_snapshot_current() {
                return Err((
                    StatusCode::CONFLICT,
                    "Мир изменён другим процессом. Переоткройте его".into(),
                ));
            }
            let mut v = hidden::view(&sim.world, session.actor, p.room, &q);
            v["enabled"] = json!(true);
            v["scope"] = json!(session.scope);
            v["link_scope"] = json!(link_scope);
            v["now"] = json!(sim.world.now.0);
            Ok(v)
        }))
        .await?))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Write {
    scope: String,
    step: u64,
    action: Move,
}
pub async fn write(State(s): State<AppState>, Json(p): Json<Write>) -> Result<Response, ApiError> {
    let c = &s.clubs;
    let Some(actor) = c.actor.filter(|_| c.enabled) else {
        return Err(ApiError(
            StatusCode::FORBIDDEN,
            "Наблюдение без вмешательства".into(),
        ));
    };
    if s.is_running() || c.scope != p.scope {
        return Err(ApiError(StatusCode::CONFLICT, "Обновите экран".into()));
    }
    Ok(out(s
        .query(Box::new(move |sim| {
            let applied = hidden::submit(
                sim,
                Record {
                    actor,
                    step: p.step,
                    action: p.action,
                },
            )
            .map_err(|e| (StatusCode::CONFLICT, e.to_string()))?;
            Ok(json!({"accepted":true,"applied":applied,"cost_minutes":0,"cost_minor":0}))
        }))
        .await?))
}
