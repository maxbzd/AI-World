//! Optional first-run settings page for an owner-authenticated Codex preview.
//! No forwarding to the desktop API. Only one batch, before opening the world.
use crate::{app::App, settings};
use axum::{
    Json, Router,
    extract::{DefaultBodyLimit, Request, State, rejection::JsonRejection},
    http::{StatusCode, header},
    middleware::{self, Next},
    response::{Html, Response},
    routing::get,
};
use serde_json::{Value, json};
use std::{collections::HashSet, sync::Arc};

pub struct Preview {
    pub port: u16,
    origin: String,
}

impl Preview {
    pub fn parse(url: &str, session: bool) -> Option<Self> {
        let origin = url.strip_suffix('/').unwrap_or(url);
        let (id, port) = origin
            .strip_prefix("https://")?
            .strip_suffix("--preview.chatgpt.site")?
            .split_once("--")?;
        if !session
            || id.is_empty()
            || !id.bytes().all(|b| b.is_ascii_alphanumeric())
            || !port.bytes().all(|b| b.is_ascii_digit())
        {
            return None;
        }
        let port = port.parse().ok()?;
        (port >= 1024).then(|| Self {
            port,
            origin: origin.into(),
        })
    }

    pub fn router(self, app: Arc<App>) -> Router {
        Router::new()
            .route(
                "/",
                get(|| async { Html(include_str!("session_import.html")) }),
            )
            .route(
                "/import.js",
                get(|| async {
                    (
                        [(header::CONTENT_TYPE, "text/javascript; charset=utf-8")],
                        include_str!("session_import.js"),
                    )
                }),
            )
            .route("/session", get(status).post(import))
            .layer(DefaultBodyLimit::max(192 * 1024))
            .layer(middleware::from_fn_with_state(self.origin, guard))
            .with_state(app)
    }
}

async fn guard(
    State(origin): State<String>,
    req: Request,
    next: Next,
) -> Result<Response, StatusCode> {
    if req.method() == "POST"
        && (!req
            .headers()
            .get(header::ORIGIN)
            .is_some_and(|h| h == origin.as_str())
            || !req.headers().get("x-aiworld").is_some_and(|h| h == "1"))
    {
        return Err(StatusCode::FORBIDDEN);
    }
    let mut res = next.run(req).await;
    let h = res.headers_mut();
    h.insert(header::CACHE_CONTROL, "no-store".parse().unwrap());
    h.insert(header::REFERRER_POLICY, "no-referrer".parse().unwrap());
    h.insert(header::X_CONTENT_TYPE_OPTIONS, "nosniff".parse().unwrap());
    h.insert(header::CONTENT_SECURITY_POLICY, "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'".parse().unwrap());
    Ok(res)
}

async fn status(State(app): State<Arc<App>>) -> Json<Value> {
    app.touch();
    Json(json!({"count": app.settings.read().unwrap().keys.len(), "limit": settings::MAX_KEYS}))
}

type Error = (StatusCode, Json<Value>);

fn invalid() -> Error {
    (
        StatusCode::BAD_REQUEST,
        Json(json!({"error":"Проверьте сервисы, количество и формат ключей."})),
    )
}

fn batch(body: &Value) -> Result<Value, Error> {
    let mut patch = json!({"keys": {}});
    let mut seen = HashSet::new();
    for (service, lines) in body.as_object().ok_or_else(invalid)? {
        let base = match service.as_str() {
            "Groq" => "GROQ_API_KEY",
            "Google" => "GOOGLE_API_KEY",
            "Cohere" => "COHERE_API_KEY",
            "OpenRouter" => "OPENROUTER_API_KEY",
            _ => return Err(invalid()),
        };
        let mut n = 0;
        for value in lines.as_array().ok_or_else(invalid)? {
            let key = value.as_str().ok_or_else(invalid)?.trim();
            if key.is_empty() {
                continue;
            }
            if !seen.insert(key) {
                return Err(invalid());
            }
            n += 1;
            if n > settings::MAX_KEYS {
                return Err(invalid());
            }
            patch["keys"][settings::slot_name(base, n)] = json!(key);
        }
    }
    if seen.is_empty() {
        return Err(invalid());
    }
    Ok(patch)
}

async fn import(
    State(app): State<Arc<App>>,
    body: Result<Json<Value>, JsonRejection>,
) -> Result<Json<Value>, Error> {
    let patch = batch(&body.map_err(|_| invalid())?.0)?;
    let _guard = app.switch.lock().await;
    let mut s = app.settings.write().unwrap();
    if !app.session_settings
        || !s.keys.is_empty()
        || s.paid_ok
        || s.mode != "models"
        || !s.custom.is_empty()
        || app.current_state().is_some()
    {
        return Err((
            StatusCode::CONFLICT,
            Json(json!({"error":"Импорт в этот сеанс уже закрыт."})),
        ));
    }
    settings::apply_patch(&mut s, &patch).map_err(|_| invalid())?;
    aiworld_core::llm::set_api_keys(s.keys.clone());
    app.touch();
    Ok(Json(json!({"count":s.keys.len()})))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_private_preview_in_session_mode() {
        let url = "https://abc123--3000--preview.chatgpt.site/";
        assert_eq!(Preview::parse(url, true).unwrap().port, 3000);
        assert!(Preview::parse(url, false).is_none());
        for bad in [
            url.replace("https:", "http:"),
            url.replace("3000", "0"),
            url.replace("abc123", "a/b"),
            format!("{url}extra"),
        ] {
            assert!(Preview::parse(&bad, true).is_none());
        }
    }

    #[test]
    fn strict_batch() {
        for input in [
            json!({}),
            json!({"Groq":[""]}),
            json!({"paid_ok":true}),
            json!({"Google":["same"],"Groq":["same"]}),
            json!({"Cohere":[false]}),
        ] {
            assert!(batch(&input).is_err());
        }
        let mut list: Vec<_> = (0..50).map(|n| format!("test-{n}")).collect();
        let patch =
            batch(&json!({"Groq":list,"Google":["a"],"OpenRouter":["b"],"Cohere":["c"]})).unwrap();
        assert_eq!(patch["keys"]["GROQ_API_KEY_50"], "test-49");
        assert_eq!(patch["keys"]["GOOGLE_API_KEY"], "a");
        list.push("extra".into());
        assert!(batch(&json!({"Groq":list})).is_err());
    }
}
