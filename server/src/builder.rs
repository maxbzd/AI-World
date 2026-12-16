//! Opt-in routes of a *single-user* local Desktop. Like R6 god mode,
//! the operator may explicitly select a resident. This is not remote auth.
use super::*;
use aiworld_core::builder::{Access, PageRef, Request};

pub(super) fn enabled() -> bool {
    std::env::var("AIWORLD_BUILDER").as_deref() == Ok("1")
}

fn host(s: &AppState, world: &str) -> Result<(), ApiError> {
    if !enabled() || s.world_id.is_none() {
        return Err(ApiError(StatusCode::NOT_FOUND, "Редактор отключён".into()));
    }
    if s.world_id.as_deref() != Some(world) || s.is_running() {
        return Err(conflict());
    }
    Ok(())
}
fn conflict() -> ApiError {
    ApiError(
        StatusCode::CONFLICT,
        "Проверьте открытый мир и обновите страницу".into(),
    )
}
fn operator(headers: &HeaderMap) -> Result<u32, ApiError> {
    let id = headers
        .get("x-builder-actor")
        .and_then(|h| h.to_str().ok())
        .and_then(|v| v.parse::<u32>().ok());
    id.filter(|_| headers.get("x-aiworld").is_some_and(|v| v == "1"))
        .ok_or_else(|| ApiError(StatusCode::FORBIDDEN, "Нужен выбор жителя".into()))
}
fn result(v: Value) -> Response {
    ([(header::CACHE_CONTROL, "private, no-store")], Json(v)).into_response()
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct View {
    world_id: String,
    after: Option<u64>,
    diary_owner: Option<u32>,
    site_id: Option<u64>,
    page_id: Option<u64>,
    version: Option<u64>,
}

async fn render(s: AppState, v: View, actor: Option<u32>) -> Result<Response, ApiError> {
    host(&s, &v.world_id)?;
    if v.diary_owner.is_some() && (actor.is_some() || v.page_id.is_some() || v.after.is_some())
        || v.page_id.is_some() && v.after.is_some()
        || actor.is_some() && (v.site_id.is_some() || v.version.is_some())
        || actor.is_none()
            && (v.page_id.is_some() != v.site_id.is_some()
                || (v.version.is_some() && v.page_id.is_none()))
    {
        return Err(ApiError(StatusCode::BAD_REQUEST, "Проверьте ссылку".into()));
    }
    let value = s
        .query(Box::new(move |sim| {
            let scope = Access::Enabled {
                world_id: &v.world_id,
                actor,
            };
            sim.read_builder(scope, |dir| {
                let data = match (actor, v.page_id, v.diary_owner) {
                    (_, _, Some(owner)) => json!(dir.diary(owner)),
                    (_, None, _) => json!(dir.list(v.after.unwrap_or(0), actor.is_some())),
                    (Some(_), Some(id), _) => json!(dir.workspace(id)),
                    (None, Some(page_id), _) => json!(dir.open(&PageRef {
                        world_id: v.world_id.clone(),
                        site_id: v.site_id.expect("validated site"),
                        page_id,
                        version: v.version,
                    })),
                };
                json!({
                    "world_id": v.world_id, "revision": dir.revision(),
                    "minute": dir.minute(), "data": data
                })
            })
            .map_err(|_| (StatusCode::CONFLICT, "Мир или доступ изменились".into()))
        }))
        .await?;
    Ok(result(value))
}
pub(super) async fn read(
    State(s): State<AppState>,
    Query(v): Query<View>,
) -> Result<Response, ApiError> {
    render(s, v, None).await
}
pub(super) async fn desk(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(v): Json<View>,
) -> Result<Response, ApiError> {
    render(s, v, Some(operator(&headers)?)).await
}
pub(super) async fn write(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(r): Json<Request>,
) -> Result<Response, ApiError> {
    host(&s, &r.world_id)?;
    let actor = operator(&headers)?;
    let world_id = s.world_id.clone().unwrap();
    let value = s
        .query(Box::new(move |sim| {
            let out = sim
                .builder_command(
                    Access::Enabled {
                        world_id: &world_id,
                        actor: Some(actor),
                    },
                    r,
                )
                .map_err(|_| {
                    (
                        StatusCode::INTERNAL_SERVER_ERROR,
                        "Нет подтверждения записи".into(),
                    )
                })?;
            Ok(json!(out))
        }))
        .await?;
    Ok(result(value))
}
