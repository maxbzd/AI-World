//! Manual studio selections do not reconfigure or run the weekly router.
use super::*;
use std::hash::{DefaultHasher, Hash, Hasher};

fn candidates(app: &App) -> Vec<llm::ProviderConfig> {
    let Ok(settings) = app.settings.read() else {
        return vec![];
    };
    if settings.mode != "models" {
        return vec![];
    }
    let mut seen = std::collections::HashSet::new();
    settings::effective(&app.providers(), &settings)
        .unwrap_or_default()
        .into_iter()
        // Do not route the manual writer through a custom chat alias.
        .filter(|m| {
            !m.base_url.to_ascii_lowercase().contains("sandbase.ai")
                && !m.model.trim().is_empty()
                && seen.insert((
                    m.base_url.clone(),
                    m.model.clone(),
                    settings::split_slot(&m.api_key_env).0,
                ))
        })
        .collect()
}

// An opaque revision token, not authorization: selection is resolved afresh
// against enabled models and credentials. Never expose URLs or key data.
fn token(m: &llm::ProviderConfig) -> String {
    let mut h = DefaultHasher::new();
    (&m.name, &m.model, &m.base_url, m.paid).hash(&mut h);
    format!("{:016x}", h.finish())
}

fn requires_consent(m: &llm::ProviderConfig) -> bool {
    m.paid
        || (m.api_key_env.starts_with("CUSTOM_")
            && !["http://127.0.0.1:", "http://localhost:", "http://[::1]:"]
                .iter()
                .any(|pre| {
                    m.base_url.starts_with(pre)
                        && m.base_url[pre.len()..]
                            .split('/')
                            .next()
                            .is_some_and(|s| s.parse::<u16>().is_ok())
                }))
}

pub(super) fn list(app: &App) -> Value {
    Value::Array(
        candidates(app)
            .iter()
            .map(|m| {
                json!({
                    "id":token(m), "name":m.name, "model":m.model, "paid":m.paid,
                    "confirm":requires_consent(m)
                })
            })
            .collect(),
    )
}

pub(super) fn select(
    app: &App,
    id: Option<&str>,
    consent: bool,
) -> Result<llm::ProviderConfig, ApiError> {
    // Only old clients can omit the id. They cannot consent to a paid model.
    let mut available = candidates(app).into_iter();
    let found = match id {
        Some(id) => available.find(|m| token(m) == id),
        None => available.next(),
    };
    let Some(m) = found else {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Модель недоступна. Проверьте выбор и ключ в настройках. Обращений: 0.".into(),
        ));
    };
    if requires_consent(&m) && (id.is_none() || !consent) {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            format!("{}: подтвердите возможную оплату. Обращений: 0.", m.name),
        ));
    }
    Ok(m)
}

pub(super) struct Attempt {
    pub model: String,
    pub calls: u64,
}

impl Attempt {
    fn label(&self) -> String {
        format!("{} · обращений: {}", self.model, self.calls)
    }

    pub fn error(&self, (code, reason): Error) -> Error {
        (code, format!("{} · {reason}", self.label()))
    }

    pub fn result(self, mut draft: Value) -> Value {
        draft["model"] = json!(self.model);
        draft["calls"] = json!(self.calls);
        draft
    }

    pub fn run(
        mut cfg: llm::ProviderConfig,
        dir: &std::path::Path,
        ask: impl FnOnce(&Pack, &llm::OpenAiCompat) -> anyhow::Result<Value>,
    ) -> Result<(Value, Self), ApiError> {
        let mut attempt = Self {
            model: if cfg.name == cfg.model {
                cfg.name.clone()
            } else {
                format!("{} · {}", cfg.name, cfg.model)
            },
            calls: 0,
        };
        // Manual requests are one-at-a-time, never a provider fallback chain.
        cfg.allow_lookup = false;
        let response = (|| {
            let pack = Pack::load(dir)?;
            let client = llm::OpenAiCompat::studio(cfg, &llm::WorldMenu::from_pack(&pack))?;
            let result = ask(&pack, &client);
            attempt.calls = client.studio_calls();
            result
        })();
        match response {
            Ok(value) => Ok((value, attempt)),
            Err(e) => {
                // Never display a provider body, which can contain a credential.
                let raw = e.to_string();
                if let Some(reason) = e.downcast_ref::<studio_model::verified::Dispute>() {
                    return Err(ApiError(
                        StatusCode::BAD_GATEWAY,
                        format!("{} · Черновик не изменён. {reason}", attempt.label()),
                    ));
                }
                let reason =
                    if raw.contains("HTTP 429") || raw.contains("quota") || raw.contains("лимит")
                    {
                        "Лимит запросов исчерпан."
                    } else if raw.contains("HTTP 401")
                        || raw.contains("HTTP 403")
                        || raw.contains("API key")
                    {
                        "Проверьте ключ и доступ."
                    } else if raw.contains("unexpected model") {
                        "Сервис указал другую модель."
                    } else if raw.contains("unfinished answer") {
                        "Модель не завершила ответ."
                    } else if raw.contains("network error") || raw.contains("HTTP ") {
                        "Ошибка сети или сервиса."
                    } else if raw.contains("studio: incomplete fill") {
                        "Дозаполнение не соответствует списку пропусков."
                    } else {
                        "Модель не вернула читаемый JSON."
                    };
                Err(ApiError(
                    StatusCode::BAD_GATEWAY,
                    format!("{} · Черновик не изменён. {reason}", attempt.label()),
                ))
            }
        }
    }
}
