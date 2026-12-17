//! Local desktop only. Same X-AIWorld guard as the menu. Lock the selected
//! world across the entire command, not just while extracting its router.
use crate::app::App;
use aiworld_core::maps::{self, Request};
use aiworld_server::ApiError;
use axum::{Json, extract::State, http::StatusCode};
use serde::Deserialize;
use serde_json::Value;
use std::sync::Arc;

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Call {
    Check { world_id: String },
    View { world_id: String, city: String },
    Desk { world_id: String, business: u32 },
    Apply { request: Request },
}
pub async fn handle(
    State(app): State<Arc<App>>,
    Json(call): Json<Call>,
) -> Result<Json<Value>, ApiError> {
    if std::env::var("AIWORLD_MAPS").as_deref() != Ok("1") {
        return Err(ApiError(StatusCode::NOT_FOUND, "Карты выключены".into()));
    }
    let _guard = app.switch.lock().await;
    let conflict = || ApiError(StatusCode::CONFLICT, "Мир изменился или занят".into());
    let (id, _, state) = app.current_state().ok_or_else(conflict)?;
    let target = match &call {
        Call::Check { world_id } | Call::View { world_id, .. } | Call::Desk { world_id, .. } => {
            world_id
        }
        Call::Apply { request } => &request.world_id,
    };
    if target != &id || state.is_running() || crate::studio::pending(&state).await {
        return Err(conflict());
    }
    state
        .query(Box::new(move |sim| {
            match call {
                Call::Check { .. } => sim.store.map_revision().map(|revision| {
                    serde_json::json!({
                        "world_id":id, "revision":revision, "now_minute":sim.world.now.0
                    })
                }),
                Call::View { city, .. } => maps::snapshot(sim, &id, &city),
                Call::Desk { business, .. } => maps::desk(sim, &id, business),
                Call::Apply { request } => maps::execute(sim, &id, request),
            }
            .map_err(|e| (StatusCode::CONFLICT, e.to_string()))
        }))
        .await
        .map(Json)
}
