//! Desktop-only adapter. A world switch drops the local operator's temporary
//! grant. No resident field in a query, URL or article can change identity.
use crate::app::App;
use aiworld_core::library::{Access, Request, Target};
use axum::{
    Json,
    extract::State,
    http::{HeaderMap, StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::Arc;

pub fn enabled() -> bool {
    std::env::var("AIWORLD_LIBRARY").as_deref() == Ok("1")
}

pub struct Grant {
    actor: u32,
    token: String,
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Query {
    Enter {
        world_id: String,
        resident: u32,
        confirm_god: bool,
    },
    Leave {
        world_id: String,
    },
    Check {
        world_id: String,
    },
    Shelf {
        world_id: String,
    },
    Open {
        world_id: String,
        target: Target,
    },
    Media {
        world_id: String,
        target: Target,
        revision: i64,
    },
    Command {
        world_id: String,
        request: Request,
    },
}

impl Query {
    fn world(&self) -> &str {
        match self {
            Self::Enter { world_id, .. }
            | Self::Leave { world_id }
            | Self::Check { world_id }
            | Self::Shelf { world_id }
            | Self::Open { world_id, .. }
            | Self::Media { world_id, .. }
            | Self::Command { world_id, .. } => world_id,
        }
    }
}

pub async fn route(
    State(app): State<Arc<App>>,
    headers: HeaderMap,
    Json(q): Json<Query>,
) -> Response {
    let result = dispatch(app, &headers, q).await;
    let mut response = match result {
        Ok(v) => Json(v).into_response(),
        Err(status) => (
            status,
            Json(json!({"error":"Библиотека недоступна. Проверьте открытый мир и права доступа."})),
        )
            .into_response(),
    };
    response
        .headers_mut()
        .insert(header::CACHE_CONTROL, "no-store".parse().unwrap());
    response
}

async fn dispatch(app: Arc<App>, headers: &HeaderMap, q: Query) -> Result<Value, StatusCode> {
    use StatusCode as S;
    if !enabled() {
        return Err(S::NOT_FOUND);
    }
    app.touch();
    let _switch = app.switch.lock().await;
    let (world, _, st) = app.current_state().ok_or(S::CONFLICT)?;
    if world != q.world() || st.is_running() {
        return Err(S::CONFLICT);
    }
    let supplied = headers.get("x-library-token");
    let actor = match supplied {
        None => None,
        Some(token) => {
            let active = app.current.read().map_err(|_| S::CONFLICT)?;
            let grant = active
                .as_ref()
                .and_then(|c| c.library.as_ref())
                .ok_or(S::FORBIDDEN)?;
            if grant.token.as_bytes() != token.as_bytes() {
                return Err(S::FORBIDDEN);
            }
            Some(grant.actor)
        }
    };
    let mut grant = None;
    if let Query::Enter {
        resident,
        confirm_god,
        ..
    } = &q
    {
        if !confirm_god {
            return Err(S::FORBIDDEN);
        }
        let mut bytes = [0; 24];
        getrandom::fill(&mut bytes).map_err(|_| S::INTERNAL_SERVER_ERROR)?;
        let token = bytes.iter().map(|x| format!("{x:02x}")).collect();
        grant = Some(Grant {
            actor: *resident,
            token,
        });
    }
    let enter = grant.is_some();
    let leave = matches!(q, Query::Leave { .. });
    if leave && actor.is_none() {
        return Err(S::FORBIDDEN);
    }
    let chosen = if leave {
        None
    } else {
        grant.as_ref().map(|g| g.actor).or(actor)
    };
    let mut result = st
        .query(Box::new(move |sim| {
            let access = chosen.map_or(Access::Observer(&world), |actor| Access::Player {
                world_id: &world,
                actor,
            });
            let rejected = |_| (S::CONFLICT, "unavailable".to_owned());
            if let Query::Command { request, .. } = q {
                return sim
                    .library_command(access, request)
                    .map(|r| json!(r))
                    .map_err(rejected);
            }
            sim.read_library(access, |s| match q {
                Query::Check { .. } => json!({"revision":s.revision(),"minute":s.minute()}),
                Query::Open { target, .. } => {
                    json!({"revision":s.revision(),"card":s.open(&target)})
                }
                Query::Media {
                    target, revision, ..
                } if revision == s.revision() => {
                    json!({"revision":s.revision(),"file":s.media(&target)})
                }
                Query::Media { .. } => json!({"revision":s.revision(),"file":null}),
                _ => s.snapshot(),
            })
            .map_err(rejected)
        }))
        .await
        .map_err(|err| err.0)?;
    if enter || leave {
        if let Some(ref g) = grant {
            result["token"] = json!(g.token);
        }
        app.current
            .write()
            .map_err(|_| S::CONFLICT)?
            .as_mut()
            .ok_or(S::CONFLICT)?
            .library = grant;
    }
    Ok(result)
}
