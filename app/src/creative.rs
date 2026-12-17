//! Local desktop only, selected synthetic save, explicit God-mode interventions.
use crate::app::App;
use aiworld_core::creative::{Access, Request};
use axum::{
    Json,
    extract::State,
    http::{HeaderMap, StatusCode as Status, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::Arc;

pub fn enabled() -> bool {
    std::env::var("AIWORLD_CREATIVE").as_deref() == Ok("1")
}
pub struct Grant {
    actor: u32,
    token: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Body {
    world_id: String,
    op: Op,
}

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Op {
    Read,
    Check,
    Enter { actor: u32, confirm_god: bool },
    Leave,
    Command { request: Request },
}

pub async fn route(State(app): State<Arc<App>>, h: HeaderMap, Json(body): Json<Body>) -> Response {
    let mut reply = match request(app, h, body).await {
        Ok(v) => Json(v).into_response(),
        Err(code) => (
            code,
            Json(json!({"error":"Портфолио недоступно. Откройте мир заново."})),
        )
            .into_response(),
    };
    reply
        .headers_mut()
        .insert(header::CACHE_CONTROL, "no-store".parse().unwrap());
    reply
}

async fn request(app: Arc<App>, h: HeaderMap, body: Body) -> Result<Value, Status> {
    if !enabled() {
        return Err(Status::NOT_FOUND);
    }
    app.touch();
    let _guard = app.switch.lock().await;
    let (world, _, state) = app.current_state().ok_or(Status::CONFLICT)?;
    if world != body.world_id || state.is_running() {
        return Err(Status::CONFLICT);
    }
    let mut actor = None;
    if let Some(token) = h.get("x-creative-token") {
        let current = app.current.read().map_err(|_| Status::CONFLICT)?;
        let grant = current
            .as_ref()
            .and_then(|c| c.creative.as_ref())
            .ok_or(Status::FORBIDDEN)?;
        if grant.token.as_bytes() != token.as_bytes() {
            return Err(Status::FORBIDDEN);
        }
        actor = Some(grant.actor);
    }
    let mut change = None;
    match &body.op {
        Op::Enter {
            actor: id,
            confirm_god: true,
        } => {
            let mut key = [0u8; 24];
            getrandom::fill(&mut key).map_err(|_| Status::INTERNAL_SERVER_ERROR)?;
            actor = Some(*id);
            change = Some(Some(Grant {
                actor: *id,
                token: key.iter().map(|b| format!("{b:02x}")).collect(),
            }));
        }
        Op::Enter { .. } => return Err(Status::FORBIDDEN),
        Op::Leave if actor.is_some() => {
            actor = None;
            change = Some(None);
        }
        Op::Leave => return Err(Status::FORBIDDEN),
        Op::Command { .. } if actor.is_none() => return Err(Status::FORBIDDEN),
        _ => {}
    }
    let mut result = state
        .query(Box::new(move |sim| {
            let access = actor.map_or(Access::Observer(&world), |a| Access::God {
                world_id: &world,
                actor: a,
            });
            let fail = |_| (Status::CONFLICT, "unavailable".to_string());
            match body.op {
                Op::Command { request } => sim
                    .creative_command(access, request)
                    .map(|r| json!(r))
                    .map_err(fail),
                op => sim
                    .creative_view(access, matches!(op, Op::Check))
                    .map_err(fail),
            }
        }))
        .await
        .map_err(|e| e.0)?;
    if let Some(grant) = change {
        if let Some(g) = &grant {
            result["token"] = json!(g.token)
        }
        app.current
            .write()
            .map_err(|_| Status::CONFLICT)?
            .as_mut()
            .ok_or(Status::CONFLICT)?
            .creative = grant;
    }
    Ok(result)
}
