//! Opt-in local game only. A world switch and a command are mutually exclusive;
//! reads as a resident (including private notes) require explicit God mode.
use crate::app::App;
use aiworld_core::wiki::{Access, Request, Source};
use axum::{
    Json,
    extract::State,
    http::{StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::Arc;

pub fn enabled() -> bool {
    std::env::var_os("AIWORLD_WIKI").is_some_and(|v| v == "1")
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Query {
    Check {
        world_id: String,
    },
    View {
        world_id: String,
        actor: Option<u32>,
        confirm_god: Option<bool>,
        article: Option<i64>,
        source: Option<Source>,
        before: Option<i64>,
    },
    Command {
        world_id: String,
        actor: u32,
        confirm_god: bool,
        request: Request,
    },
}

pub async fn route(State(app): State<Arc<App>>, Json(q): Json<Query>) -> Response {
    let response = handle(app, q).await;
    let mut r = match response {
        Ok(value) => Json(value).into_response(),
        Err(code) => (
            code,
            Json(json!({"error":"Энциклопедия недоступна. Проверьте мир и режим."})),
        )
            .into_response(),
    };
    r.headers_mut()
        .insert(header::CACHE_CONTROL, "no-store".parse().unwrap());
    r
}

async fn handle(app: Arc<App>, q: Query) -> Result<Value, StatusCode> {
    use StatusCode as S;
    if !enabled() {
        return Err(S::NOT_FOUND);
    }
    app.touch();
    let _guard = app.switch.lock().await;
    let (world, _, state) = app.current_state().ok_or(S::CONFLICT)?;
    let requested = match &q {
        Query::Check { world_id }
        | Query::View { world_id, .. }
        | Query::Command { world_id, .. } => world_id,
    };
    if state.is_running() || requested != &world {
        return Err(S::CONFLICT);
    }
    state
        .query(Box::new(move |sim| {
            let denied = || (S::FORBIDDEN, String::new());
            let stale = |_| (S::CONFLICT, String::new());
            match q {
                Query::Check { .. } => sim
                    .wiki_cursor()
                    .map(|(rev, now)| json!({"world_id":world, "revision":rev, "now_minute":now}))
                    .map_err(stale),
                Query::View {
                    actor,
                    confirm_god,
                    article,
                    source,
                    before,
                    ..
                } => {
                    let access = match (actor, confirm_god.unwrap_or(false)) {
                        (None, false) => Access::Observe(&world),
                        (Some(actor), true) => Access::God {
                            world_id: &world,
                            actor,
                        },
                        _ => return Err(denied()),
                    };
                    sim.wiki_view(access, article, source, before)
                        .map_err(stale)
                }
                Query::Command {
                    actor,
                    confirm_god: true,
                    request,
                    ..
                } => {
                    let access = Access::God {
                        world_id: &world,
                        actor,
                    };
                    sim.wiki_command(access, request)
                        .map(|r| json!(r))
                        .map_err(stale)
                }
                _ => Err(denied()),
            }
        }))
        .await
        .map_err(|e| e.0)
}
