//! Private, owner-operated desktop lab; the generic spectator server has no messenger API.
use crate::{
    api::{ApiErr, bad},
    app::{App, check_id},
};
use aiworld_core::messengers::{
    self,
    model::{Request, Service},
};
use axum::{
    Json,
    extract::{Path, State},
    http::StatusCode,
};
use serde::Deserialize;
use serde_json::Value;
use std::sync::Arc;

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Intent {
    Status,
    Enable,
    Disable,
    View {
        world_id: String,
        actor: u32,
        service: Service,
    },
    Act {
        request: Request,
    },
}

pub async fn handle(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(intent): Json<Intent>,
) -> Result<Json<Value>, ApiErr> {
    check_id(&id).map_err(bad)?;
    let _switch = app.switch.lock().await;
    let write = matches!(
        intent,
        Intent::Enable | Intent::Disable | Intent::Act { .. }
    );
    // The simulation holds an in-memory world. Never mutate behind an open simulation:
    // the owner explicitly closes it first and it will replay the new receipts on reopen.
    if write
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
            "Для изменения вернитесь в меню и закройте мир; дождитесь фоновых работ.".into(),
        ));
    }
    let db = app.world_db(&id);
    let v = tokio::task::spawn_blocking(move || match intent {
        Intent::Status => messengers::status(&db),
        Intent::Enable => messengers::switch(&db, true),
        Intent::Disable => messengers::switch(&db, false),
        Intent::View {
            world_id,
            actor,
            service,
        } => messengers::view(&db, &world_id, actor, service),
        Intent::Act { request } => messengers::act(&db, request),
    })
    .await
    .map_err(bad)?
    .map_err(bad)?;
    Ok(Json(v))
}
