//! Change only the active matching world through its existing simulation thread.
//! Never accept an old save as a request to opt in.
use super::*;
use aiworld_core::relationships::Options;
use aiworld_server::ApiError;

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Change {
    expected: Options,
    next: Options,
}

pub(super) async fn read(State(app): S, Path(id): Path<String>) -> Result<Json<Value>, ApiError> {
    access(&app, id, None).await
}

pub(super) async fn change(
    State(app): S,
    Path(id): Path<String>,
    Json(body): Json<Change>,
) -> Result<Json<Value>, ApiError> {
    access(&app, id, Some(body)).await
}

async fn access(app: &App, id: String, change: Option<Change>) -> Result<Json<Value>, ApiError> {
    let _switch = app.switch.lock().await;
    let (_, _, state) = app
        .current_state()
        .filter(|c| c.0 == id && !c.2.is_running())
        .ok_or_else(|| {
            ApiError(
                StatusCode::CONFLICT,
                "Откройте нужный мир и дождитесь паузы".into(),
            )
        })?;
    let settings = state
        .query(Box::new(move |sim| {
            if let Some(Change { expected, next }) = change {
                sim.change_relationships(expected, next)
                    .map_err(|e| (StatusCode::CONFLICT, e.to_string()))?;
            }
            Ok(json!({"settings":sim.world.relationships.options}))
        }))
        .await?;
    Ok(Json(settings))
}
