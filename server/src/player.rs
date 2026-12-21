//! Local single-owner R6 host: a mode switch changes only an in-memory session.
//! An older tab and every capability issued by a previous server/world are revoked.
use super::*;
use aiworld_core::sim::player::Action;
use serde::Deserialize;
use std::sync::Arc;
use tokio::sync::Mutex;

#[derive(Clone)]
pub(super) struct Session {
    world: String,
    active: Arc<Mutex<Option<String>>>,
}
impl Session {
    pub(super) fn new(host: Option<&str>) -> anyhow::Result<Self> {
        // Desktop uses its canonical save id, exactly like #101. Standalone servers have no
        // save id; reject stale requests with a fresh per-open scope rather than using a seed.
        let world = match host.filter(|s| !s.is_empty()) {
            Some(id) => id.to_owned(),
            None => nonce()?,
        };
        Ok(Self {
            world,
            active: Default::default(),
        })
    }
}
fn nonce() -> anyhow::Result<String> {
    Ok(rusqlite::Connection::open_in_memory()?.query_row(
        "SELECT lower(hex(randomblob(24)))",
        [],
        |r| r.get(0),
    )?)
}
fn enabled() -> Result<(), ApiError> {
    if std::env::var_os("AIWORLD_DISABLE_PLAYER").is_some() {
        Err(ApiError(
            StatusCode::NOT_FOUND,
            "Режим героя отключён".into(),
        ))
    } else {
        Ok(())
    }
}
fn origin(headers: &HeaderMap) -> Result<(), ApiError> {
    enabled()?;
    if headers.get(header::ORIGIN).is_some_and(|v| {
        !v.to_str().is_ok_and(|o| {
            super::origin_allowed(o)
                && o.strip_prefix("http://")
                    == headers.get(header::HOST).and_then(|h| h.to_str().ok())
        })
    }) {
        return Err(ApiError(
            StatusCode::FORBIDDEN,
            "Недопустимый источник".into(),
        ));
    }
    Ok(())
}
fn token(h: &HeaderMap) -> Option<&str> {
    h.get("x-aiworld-player")
        .and_then(|v| v.to_str().ok())
        .filter(|v| v.len() == 48)
}
fn no_store(v: Value) -> Response {
    ([(header::CACHE_CONTROL, "no-store")], Json(v)).into_response()
}
pub(super) async fn view(State(s): State<AppState>, h: HeaderMap) -> Result<Response, ApiError> {
    origin(&h)?;
    let guard = s.player.active.lock().await;
    let private = guard.is_some() && guard.as_deref() == token(&h);
    let mut v = s
        .query(Box::new(move |sim| {
            sim.player_view(private).map_err(|_| {
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "Не удалось прочитать профиль".into(),
                )
            })
        }))
        .await?;
    v["world_id"] = json!(s.player.world);
    v["mode"] = json!(if private { "player" } else { "observer" });
    Ok(no_store(v))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Mode {
    world_id: String,
    mode: String,
}
pub(super) async fn mode(
    State(s): State<AppState>,
    h: HeaderMap,
    Json(m): Json<Mode>,
) -> Result<Response, ApiError> {
    origin(&h)?;
    if m.world_id != s.player.world {
        return Err(ApiError(StatusCode::CONFLICT, "Мир сменился".into()));
    }
    let mut g = s.player.active.lock().await;
    match m.mode.as_str() {
        "player" => {
            let n = nonce().map_err(internal)?;
            *g = Some(n.clone());
            Ok(no_store(json!({"mode":"player","token":n})))
        }
        "observer" | "god" => {
            if g.as_deref() == token(&h) {
                *g = None;
            }
            Ok(no_store(json!({"mode":m.mode})))
        }
        _ => Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Неизвестный режим".into(),
        )),
    }
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Intent {
    world_id: String,
    request_id: String,
    expected_revision: i64,
    minute: i64,
    action: Action,
}
pub(super) async fn act(
    State(s): State<AppState>,
    h: HeaderMap,
    Json(i): Json<Intent>,
) -> Result<Response, ApiError> {
    origin(&h)?;
    let g = s.player.active.lock().await;
    if g.is_none() || g.as_deref() != token(&h) {
        return Err(ApiError(
            StatusCode::FORBIDDEN,
            "Нужен явный режим героя".into(),
        ));
    }
    if i.world_id != s.player.world || s.is_running() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Мир занят или сменился".into(),
        ));
    }
    let v = s
        .query(Box::new(move |sim| {
            sim.player_apply(&i.request_id, i.expected_revision, i.minute, i.action)
                .map_err(|e| (StatusCode::CONFLICT, e.to_string()))
        }))
        .await?;
    Ok(no_store(v))
}
#[derive(Deserialize)]
pub(super) struct SiteQuery {
    world_id: String,
}
pub(super) async fn site(
    State(s): State<AppState>,
    UrlPath(id): UrlPath<u32>,
    Query(q): Query<SiteQuery>,
    h: HeaderMap,
) -> Result<Response, ApiError> {
    origin(&h)?;
    if q.world_id != s.player.world {
        return Err(ApiError(StatusCode::CONFLICT, "Мир сменился".into()));
    }
    Ok(no_store(
        s.query(Box::new(move |sim| {
            sim.player_site(id)
                .map_err(|_| {
                    (
                        StatusCode::INTERNAL_SERVER_ERROR,
                        "Не удалось прочитать страницу".into(),
                    )
                })?
                .ok_or_else(|| (StatusCode::NOT_FOUND, "Страница не найдена".into()))
        }))
        .await?,
    ))
}

pub(super) async fn receipt(
    State(s): State<AppState>,
    UrlPath(id): UrlPath<String>,
    Query(q): Query<SiteQuery>,
    h: HeaderMap,
) -> Result<Response, ApiError> {
    origin(&h)?;
    let g = s.player.active.lock().await;
    if g.is_none() || g.as_deref() != token(&h) {
        return Err(ApiError(
            StatusCode::FORBIDDEN,
            "Нужен явный режим героя".into(),
        ));
    }
    if q.world_id != s.player.world {
        return Err(ApiError(StatusCode::CONFLICT, "Мир сменился".into()));
    }
    Ok(no_store(
        s.query(Box::new(move |sim| {
            sim.player_receipt(&id)
                .map(|v| json!({"receipt":v}))
                .map_err(|_| (StatusCode::BAD_REQUEST, "Некорректная квитанция".into()))
        }))
        .await?,
    ))
}
