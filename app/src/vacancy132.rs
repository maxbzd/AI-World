//! Explicit local owner interventions on closed worlds. Public activity reads do not call this.
use crate::{
    api::{ApiErr, bad},
    app::{App, check_id},
};
use aiworld_core::vacancies::{self, Intent};
use axum::{
    Json,
    extract::{Path, State},
    http::StatusCode,
};
use std::sync::Arc;
pub async fn handle(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(i): Json<Intent>,
) -> Result<Json<serde_json::Value>, ApiErr> {
    check_id(&id).map_err(bad)?;
    let _gate = app.switch.lock().await;
    if !matches!(i, Intent::Status | Intent::View { .. })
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
            "Закройте этот мир и дождитесь его фоновых задач.".into(),
        ));
    }
    let db = app.world_db(&id);
    let v = tokio::task::spawn_blocking(move || vacancies::dispatch(&db, i))
        .await
        .map_err(bad)?
        .map_err(bad)?;
    Ok(Json(v))
}
