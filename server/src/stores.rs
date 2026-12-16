//! Only the local, explicitly enabled, single-player R6 operator can act.
//! The custom headers are a cross-origin barrier, not multi-user credentials.
use super::*;
use aiworld_core::stores::{Access, Request};

pub(super) fn enabled() -> bool {
    std::env::var("AIWORLD_STORES").as_deref() == Ok("1")
}

fn host(s: &AppState, id: &str) -> Result<(), ApiError> {
    if !enabled() || s.world_id.is_none() {
        return Err(ApiError(StatusCode::NOT_FOUND, "Витрина отключена".into()));
    }
    if s.world_id.as_deref() != Some(id) || s.is_running() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Проверьте мир и дождитесь конца хода".into(),
        ));
    }
    Ok(())
}

fn actor(headers: &HeaderMap) -> Result<u32, ApiError> {
    headers
        .get("x-stores-actor")
        .and_then(|v| v.to_str().ok())
        .and_then(|s| s.parse::<u32>().ok())
        .filter(|id| *id > 0 && headers.get("x-aiworld").is_some_and(|v| v == "1"))
        .ok_or(ApiError(StatusCode::FORBIDDEN, "Нужен режим Бога".into()))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Scope {
    world_id: String,
}

fn private(v: Value) -> Response {
    ([(header::CACHE_CONTROL, "no-store, private")], Json(v)).into_response()
}

async fn list(s: AppState, world_id: String, who: Option<u32>) -> Result<Response, ApiError> {
    host(&s, &world_id)?;
    let v = s
        .query(Box::new(move |sim| {
            let access = match who {
                None => Access::Observe {
                    world_id: &world_id,
                },
                Some(actor) => Access::God {
                    world_id: &world_id,
                    actor,
                },
            };
            sim.stores_catalog(access)
                .map(|catalog| json!(catalog))
                .map_err(|_| (StatusCode::CONFLICT, "Мир или права изменились".into()))
        }))
        .await?;
    Ok(private(v))
}
pub(super) async fn read(
    State(s): State<AppState>,
    Query(scope): Query<Scope>,
) -> Result<Response, ApiError> {
    list(s, scope.world_id, None).await
}
pub(super) async fn desk(
    State(s): State<AppState>,
    h: HeaderMap,
    Json(scope): Json<Scope>,
) -> Result<Response, ApiError> {
    list(s, scope.world_id, Some(actor(&h)?)).await
}
pub(super) async fn write(
    State(s): State<AppState>,
    h: HeaderMap,
    Json(req): Json<Request>,
) -> Result<Response, ApiError> {
    host(&s, &req.world_id)?;
    let actor = actor(&h)?;
    let world_id = s.world_id.clone().expect("host validated");
    let v = s
        .query(Box::new(move |sim| {
            sim.stores_command(
                Access::God {
                    world_id: &world_id,
                    actor,
                },
                req,
            )
            .map(|out| json!(out))
            .map_err(|_| {
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "Запись не подтверждена".into(),
                )
            })
        }))
        .await?;
    Ok(private(v))
}
