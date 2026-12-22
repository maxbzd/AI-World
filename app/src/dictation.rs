//! One explicitly authorized, bounded recording per request. No files, URL
//! parameter for remote audio, retries, content logging or chat credentials.
use aiworld_server::ApiError;
use axum::{body::Bytes, http::StatusCode};
use serde::Deserialize;
use serde_json::Value;
use std::{sync::Mutex, time::Duration};
use ureq::tls::{RootCerts, TlsConfig};

pub const SLOT: &str = "DEEPGRAM_API_KEY";
pub const LIMIT: usize = 4 * 1024 * 1024;
const ENDPOINT: &str = "https://api.deepgram.com/v1/listen";

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Language {
    Ru,
    Uk,
    Multi,
}

impl Language {
    fn hints(self) -> &'static str {
        match self {
            Self::Ru => "language_hint=ru",
            Self::Uk => "language_hint=uk",
            Self::Multi => "language_hint=ru&language_hint=uk",
        }
    }
}

fn failure(status: StatusCode, reason: &str) -> ApiError {
    ApiError(status, format!("{reason} Можно продолжить с клавиатуры."))
}

pub fn transcribe(
    key: String,
    language: Language,
    format: String,
    audio: Bytes,
) -> Result<String, ApiError> {
    static BUSY: Mutex<()> = Mutex::new(());
    let _single = BUSY
        .try_lock()
        .map_err(|_| failure(StatusCode::TOO_MANY_REQUESTS, "Уже идёт распознавание."))?;
    exchange(
        ENDPOINT,
        &key,
        language,
        &format,
        &audio,
        Duration::from_secs(45),
    )
}

fn exchange(
    endpoint: &str,
    key: &str,
    language: Language,
    format: &str,
    audio: &[u8],
    timeout: Duration,
) -> Result<String, ApiError> {
    if key.is_empty() {
        return Err(failure(
            StatusCode::BAD_REQUEST,
            "Добавьте ключ Deepgram в настройках.",
        ));
    }
    let header = match format {
        "audio/webm" => &b"\x1aE\xdf\xa3"[..],
        "audio/ogg" => &b"OggS"[..],
        _ => {
            return Err(failure(
                StatusCode::UNSUPPORTED_MEDIA_TYPE,
                "Нужна запись WebM или Ogg.",
            ));
        }
    };
    if audio.len() > LIMIT || audio.len() <= header.len() || !audio.starts_with(header) {
        return Err(failure(
            StatusCode::BAD_REQUEST,
            "Проверьте формат и длину записи.",
        ));
    }
    let client = ureq::Agent::config_builder()
        .tls_config(
            TlsConfig::builder()
                .root_certs(RootCerts::PlatformVerifier)
                .build(),
        )
        .timeout_global(Some(timeout))
        .max_redirects(0)
        .http_status_as_error(false)
        .build()
        .new_agent();
    // Containers carry their encoding and sample rate. Deepgram's Nova-3
    // language hints bias, rather than restrict, multilingual recognition.
    let url = format!(
        "{endpoint}?model=nova-3&language=multi&{}&smart_format=true&mip_opt_out=true",
        language.hints()
    );
    let mut response = client
        .post(url)
        .header("Authorization", format!("Token {key}"))
        .header("Content-Type", format)
        .send(audio)
        .map_err(|_| {
            failure(
                StatusCode::BAD_GATEWAY,
                "Deepgram не ответил. Проверьте сеть.",
            )
        })?;
    match response.status().as_u16() {
        200 => (),
        401 | 403 => {
            return Err(failure(
                StatusCode::BAD_GATEWAY,
                "Проверьте ключ и доступ Deepgram.",
            ));
        }
        402 => {
            return Err(failure(
                StatusCode::BAD_GATEWAY,
                "Недоступен тариф Deepgram.",
            ));
        }
        429 => {
            return Err(failure(
                StatusCode::TOO_MANY_REQUESTS,
                "Превышен лимит Deepgram.",
            ));
        }
        _ => {
            return Err(failure(
                StatusCode::BAD_GATEWAY,
                "Deepgram отклонил запись.",
            ));
        }
    }
    let invalid = || {
        failure(
            StatusCode::BAD_GATEWAY,
            "Не удалось прочитать ответ Deepgram.",
        )
    };
    let raw = response
        .body_mut()
        .with_config()
        .limit(512 * 1024)
        .read_to_string()
        .map_err(|_| invalid())?;
    let payload: Value = serde_json::from_str(&raw).map_err(|_| invalid())?;
    let text = payload
        .pointer("/results/channels/0/alternatives/0/transcript")
        .and_then(Value::as_str)
        .ok_or_else(invalid)?
        .trim();
    if text.is_empty() {
        return Err(failure(
            StatusCode::UNPROCESSABLE_ENTITY,
            "Речь не обнаружена.",
        ));
    }
    if text.encode_utf16().count() > 6000
        || text.contains(key)
        || text.chars().any(|c| {
            (c.is_control() && !c.is_whitespace())
                || matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}')
        })
    {
        return Err(invalid());
    }
    Ok(text.to_owned())
}

#[cfg(test)]
mod tests;
