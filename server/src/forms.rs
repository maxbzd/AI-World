//! God mode is local intervention, not authentication for a public service.
use super::*;
use aiworld_core::forms::{Access, Command, Filter};

pub(super) fn enabled() -> bool {
    std::env::var("AIWORLD_FORMS").as_deref() == Ok("1")
}

// The joint host must point this seam at the real editor switch.
fn linked_enabled() -> bool {
    false
}

fn access(world_id: &str, actor: Option<u32>) -> Access<'_> {
    if linked_enabled() {
        Access::Session { world_id, actor }
    } else {
        Access::Standalone { world_id, actor }
    }
}

fn session(s: &AppState, requested: &str) -> Result<String, ApiError> {
    if !enabled() || s.world_id.is_none() {
        return Err(ApiError(StatusCode::NOT_FOUND, "Формы выключены".into()));
    }
    if s.world_id.as_deref() != Some(requested) || s.is_running() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Проверьте мир и остановите ход".into(),
        ));
    }
    Ok(requested.to_owned())
}
fn operator(headers: &HeaderMap) -> Result<u32, ApiError> {
    let id = headers
        .get("x-form-actor")
        .and_then(|h| h.to_str().ok()?.parse().ok());
    id.filter(|_| headers.get("x-aiworld").is_some_and(|h| h == "1"))
        .ok_or_else(|| {
            ApiError(
                StatusCode::FORBIDDEN,
                "Выберите жителя в режиме Бога".into(),
            )
        })
}
fn reply(value: Value) -> Response {
    ([(header::CACHE_CONTROL, "private, no-store")], Json(value)).into_response()
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Browse {
    world_id: String,
    page_id: Option<u64>,
    version: Option<u64>,
    after_page: Option<u64>,
    before_entry: Option<i64>,
    source_seq: Option<i64>,
}
async fn fetch(s: AppState, b: Browse, actor: Option<u32>) -> Result<Response, ApiError> {
    let id = session(&s, &b.world_id)?;
    let q = Filter {
        page_id: b.page_id,
        version: b.version,
        after_page: b.after_page,
        before_entry: b.before_entry,
        source_seq: b.source_seq,
    };
    let data = s
        .query(Box::new(move |sim| {
            sim.forms_view(access(&id, actor), q)
                .map(|v| json!(v))
                .map_err(|_| (StatusCode::CONFLICT, "Мир или доступ изменились".into()))
        }))
        .await?;
    Ok(reply(data))
}
pub(super) async fn browse(
    State(s): State<AppState>,
    Query(b): Query<Browse>,
) -> Result<Response, ApiError> {
    fetch(s, b, None).await
}
pub(super) async fn desk(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(b): Json<Browse>,
) -> Result<Response, ApiError> {
    fetch(s, b, Some(operator(&headers)?)).await
}
pub(super) async fn commit(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(c): Json<Command>,
) -> Result<Response, ApiError> {
    let id = session(&s, &c.world_id)?;
    let actor = Some(operator(&headers)?);
    let data = s
        .query(Box::new(move |sim| {
            sim.forms_command(access(&id, actor), c)
                .map(|out| json!(out))
                .map_err(|_| {
                    (
                        StatusCode::INTERNAL_SERVER_ERROR,
                        "Запись не подтверждена".into(),
                    )
                })
        }))
        .await?;
    Ok(reply(data))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct AttachQuery {
    source: aiworld_core::forms::Target,
}

pub(super) async fn attachment_options(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(q): Json<AttachQuery>,
) -> Result<Response, ApiError> {
    if !linked_enabled() {
        return Err(ApiError(
            StatusCode::NOT_FOUND,
            "Прикрепление отключено".into(),
        ));
    }
    let id = session(&s, &q.source.world_id)?;
    let actor = Some(operator(&headers)?);
    let data = s
        .query(Box::new(move |sim| {
            sim.forms_attachment_options(access(&id, actor), q.source)
                .map(|v| json!(v))
                .map_err(|_| (StatusCode::CONFLICT, "Мир или доступ изменились".into()))
        }))
        .await?;
    Ok(reply(data))
}
