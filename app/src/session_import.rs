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
            .layer(DefaultBodyLimit::max(640 * 1024))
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
    let models = settings::catalogue(&app.providers()).unwrap_or_default();
    let services: Vec<_> = settings::SERVICES
        .iter()
        .map(|info| {
            let available: Vec<_> = models
                .iter()
                .filter(|m| {
                    m.api_key_env == info.env
                        && !m.model.is_empty()
                        && (!m.paid || (info.id == "Mistral" && m.name == "mistral-small-4"))
                })
                .map(|m| m.title.as_deref().unwrap_or(&m.model))
                .collect();
            json!({"id":info.id, "title":info.title, "tier":info.tier, "note":info.note,
               "url":info.url, "models":available})
        })
        .collect();
    Json(
        json!({"count": app.settings.read().unwrap().keys.len(), "limit": settings::MAX_KEYS,
                "services":services}),
    )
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
        if matches!(
            service.as_str(),
            "cloudflare_account_id" | "mistral_credits"
        ) {
            continue;
        }
        let info = settings::SERVICES
            .iter()
            .find(|info| info.id == service)
            .ok_or_else(invalid)?;
        let base = info.env;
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
    if patch["keys"].get("CLOUDFLARE_API_KEY").is_some() {
        let id = body["cloudflare_account_id"]
            .as_str()
            .ok_or_else(invalid)?
            .trim();
        if !settings::valid_account(id) {
            return Err(invalid());
        }
        patch["cloudflare_account_id"] = json!(id);
    }
    if patch["keys"].get("MISTRAL_API_KEY").is_some() != (body["mistral_credits"] == true) {
        return Err(invalid());
    }
    Ok(patch)
}

async fn import(
    State(app): State<Arc<App>>,
    body: Result<Json<Value>, JsonRejection>,
) -> Result<Json<Value>, Error> {
    let Json(body) = body.map_err(|_| invalid())?;
    let patch = batch(&body)?;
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
    // Commit only if every supplied service has an eligible model in this installation.
    let mut next = s.clone();
    settings::apply_patch(&mut next, &patch).map_err(|_| invalid())?;
    next.mistral_credits = body["mistral_credits"] == true;
    let models = settings::effective(&app.providers(), &next).map_err(|_| invalid())?;
    if next.keys.keys().any(|slot| {
        !models
            .iter()
            .any(|m| &m.api_key_env == slot && !m.model.is_empty())
    }) {
        return Err(invalid());
    }
    *s = next;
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
    fn credits_only_enable_the_direct_mistral_model() {
        let providers = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../providers.toml");
        let patch = batch(&json!({"Mistral":["one"],"mistral_credits":true,
            "Cloudflare":["two"],"cloudflare_account_id":"0123456789abcdef0123456789abcdef",
            "Vercel":["three"],"Cerebras":["four"],"CrowLLM":["five"],"Pollinations":["six"]}))
        .unwrap();
        let mut s = settings::Settings::default();
        settings::apply_patch(&mut s, &patch).unwrap();
        assert!(
            settings::effective(&providers, &s)
                .unwrap()
                .iter()
                .all(|m| !m.paid)
        );
        s.mistral_credits = true;
        let active = settings::effective(&providers, &s).unwrap();
        let paid: Vec<_> = active
            .iter()
            .filter(|m| m.paid)
            .map(|m| m.name.as_str())
            .collect();
        assert_eq!(paid, ["mistral-small-4"]);
        assert!(
            !serde_json::to_value(&s)
                .unwrap()
                .as_object()
                .unwrap()
                .contains_key("mistral_credits")
        );
        assert!(active.iter().any(|m| m.base_url == "https://api.cloudflare.com/client/v4/accounts/0123456789abcdef0123456789abcdef/ai/v1" && !m.json_mode));
        assert!(
            active
                .iter()
                .any(|m| m.model == "mistral/mistral-small" && m.output_cap == Some(4000))
        );
        assert_eq!(
            active
                .iter()
                .filter(|m| m.model.contains("mistral"))
                .count(),
            4
        );
        assert!(active.iter().any(|m| m.api_key_env == "CEREBRAS_API_KEY"));
        settings::apply_patch(&mut s, &json!({"keys":{"MISTRAL_API_KEY":"replacement"}})).unwrap();
        assert!(!s.mistral_credits);
    }

    #[test]
    fn strict_batch() {
        for input in [
            json!({}),
            json!({"Groq":[""]}),
            json!({"paid_ok":true}),
            json!({"Mistral":["no-consent"]}),
            json!({"Groq":["example"],"mistral_credits":true}),
            json!({"Cloudflare":["missing"]}),
            json!({"Cloudflare":["bad"],"cloudflare_account_id":"not-an-id"}),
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
