//! Private previews for a local R6 operator, never a public resident feed.
//! Writes, if available, are accepted only by the existing builder API.
use super::*;
use aiworld_core::templates::{self, Decline, Goal, Mode};

pub(super) fn enabled() -> bool {
    std::env::var("AIWORLD_TEMPLATES").as_deref() == Ok("1")
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Preview {
    world_id: String,
    goals: Vec<Goal>,
}
fn stale() -> ApiError {
    ApiError(
        StatusCode::CONFLICT,
        "Мир изменился. Остановите ход и повторите.".into(),
    )
}
pub(super) async fn preview(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(v): Json<Preview>,
) -> Result<Response, ApiError> {
    if !enabled() || s.world_id.is_none() {
        return Err(ApiError(
            StatusCode::NOT_FOUND,
            "Мастерская отключена".into(),
        ));
    }
    if s.world_id.as_ref() != Some(&v.world_id) || s.is_running() {
        return Err(stale());
    }
    let actor = headers
        .get("x-builder-actor")
        .and_then(|h| h.to_str().ok()?.parse::<u32>().ok())
        .filter(|&actor| actor > 0 && headers.get("x-aiworld").is_some_and(|h| h == "1"))
        .ok_or_else(|| ApiError(StatusCode::FORBIDDEN, "Не выбран житель".into()))?;
    let revision = s.db(events_db::last_seq).await?;
    let data=s.query(Box::new(move|sim|{
        if sim.store.meta_get("studio").map_err(|_|(StatusCode::CONFLICT,"Нет доступа к профилю".into()))?.as_deref()==Some("pending"){
            return Err((StatusCode::CONFLICT,"Сначала завершите создание мира".into()));
        }
        let proposal=templates::propose(&sim.world,actor,Mode::WithCards,&v.goals)
            .map_err(|e| match e {
                Decline::InvalidCombination=>(StatusCode::BAD_REQUEST,"Выберите разные разделы".into()),
                Decline::NoLanguage=>(StatusCode::UNPROCESSABLE_ENTITY,"Нет поддерживаемого языка".into()),
                _=>(StatusCode::NOT_FOUND,"Для этого жителя нет предложения".into())
            })?;
        Ok(json!({"world_id":v.world_id,"actor":actor,"minute":sim.world.now.0,"revision":revision,"proposal":proposal}))
    })).await?;
    if s.is_running() || revision != s.db(events_db::last_seq).await? {
        return Err(stale());
    }
    Ok(([(header::CACHE_CONTROL, "private, no-store")], Json(data)).into_response())
}
