//! Local owner in God mode only. Reading a card never acts for a resident.
use crate::api::{ApiErr, bad};
use crate::app::{App, check_id};
use aiworld_core::connections161::{Input, handle};
use axum::{
    Json,
    extract::{Path, State},
    http::StatusCode,
};
use serde_json::Value;
use std::sync::Arc;
pub(crate) async fn route(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(input): Json<Input>,
) -> Result<Json<Value>, ApiErr> {
    check_id(&id).map_err(bad)?;
    let _switch = app.switch.lock().await;
    if matches!(input, Input::Apply { .. })
        && (app
            .current
            .read()
            .unwrap()
            .as_ref()
            .is_some_and(|w| w.id == id)
            || app
                .job
                .lock()
                .unwrap()
                .as_ref()
                .is_some_and(|j| !j.finished && j.world == id))
    {
        return Err(ApiErr(
            StatusCode::CONFLICT,
            "Закройте мир и дождитесь завершения расчётов".into(),
        ));
    }
    let db = app.world_db(&id);
    let pack = app.world_dir(&id).join("pack");
    let pack = if pack.is_dir() { pack } else { app.pack_src() };
    let v = tokio::task::spawn_blocking(move || handle(&db, &pack, input))
        .await
        .map_err(bad)?
        .map_err(bad)?;
    Ok(Json(v))
}
