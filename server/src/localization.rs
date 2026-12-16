//! An observer-only R6 surface. No inputs from private chats, timeline
//! reconstruction in the browser, other services, or alternate user text.
use crate::{ApiError, AppState};
use aiworld_core::{
    localization::{Language, Region, analyze},
    sim::Sim,
};
use axum::{
    extract::{Json, State},
    http::{StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeSet;

#[derive(Clone, Copy, PartialEq)]
pub(crate) enum Mode {
    Off,
    Original,
    Local,
}

pub(crate) fn mode() -> Mode {
    match std::env::var("AIWORLD_LOCALIZATION").as_deref() {
        Ok("local") => Mode::Local,
        Ok("original") => Mode::Original,
        _ => Mode::Off,
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Lookup {
    world_id: String,
    reader: Option<u32>,
    region: Option<Region>,
    language: Option<Filter>,
    #[serde(default)]
    query: String,
    translate: Option<Translate>,
}

#[derive(Clone, Copy, Debug, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Filter {
    Ru,
    Uk,
    Pl,
    Mixed,
    Unknown,
}

impl Filter {
    fn accepts(self, languages: &[Language]) -> bool {
        match self {
            Self::Mixed => languages.len() > 1,
            Self::Unknown => languages.is_empty(),
            Self::Ru => languages.contains(&Language::Ru),
            Self::Uk => languages.contains(&Language::Uk),
            Self::Pl => languages.contains(&Language::Pl),
        }
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Translate {
    revision: u64,
    post_id: u32,
    author: u32,
    published_minute: i64,
    version: u32,
    app_id: u32,
    target: Language,
}

type Rejection = (StatusCode, String);
fn conflict() -> Rejection {
    (
        StatusCode::CONFLICT,
        "Снимок недоступен. Обновите мир.".into(),
    )
}
fn missing() -> Rejection {
    (
        StatusCode::NOT_FOUND,
        "Нет такого открытого источника".into(),
    )
}

fn project(sim: &Sim, id: &str, mode: Mode, req: Lookup) -> Result<Value, Rejection> {
    let w = &sim.world;
    if mode == Mode::Off
        || req.world_id != id
        || id.is_empty()
        || id.len() > 96
        || !id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-._".contains(&b))
        || w.residents.values().any(|r| r.real)
    {
        return Err(conflict());
    }
    let now = w.now.0;
    let revision = sim.store.localization_revision(now).ok_or_else(conflict)?;
    let reader = req
        .reader
        .map(|rid| {
            w.residents
                .get(&rid)
                .filter(|r| r.alive)
                .ok_or_else(missing)
        })
        .transpose()?;
    if req.query.len() > 512 || req.query.chars().any(char::is_control) {
        return Err((StatusCode::BAD_REQUEST, "Проверьте запрос".into()));
    }
    let needle = req.query.trim().to_lowercase();
    if let Some(t) = &req.translate
        && (t.revision != revision || t.app_id != 8 || t.version != 1)
    {
        return Err(conflict());
    }
    // The existing R6 dossier exposes these skills. Return only coarse
    // bands for the selected living reader, never another person's profile.
    let skills = reader.map(|r| {
        [Language::Ru, Language::Uk, Language::Pl]
            .into_iter()
            .map(|l| {
                let band = r
                    .languages
                    .get(l.code())
                    .filter(|&&n| (0.0..=1.0).contains(&n))
                    .map(|&n| n >= 0.6);
                (l.code(), band)
            })
            .collect::<std::collections::BTreeMap<_, _>>()
    });
    let mut rows = Vec::new();
    let mut seen = BTreeSet::new();
    for post in w.posts.iter().rev().filter(|p| p.at <= w.now) {
        if post.id == 0 || !seen.insert(post.id) || !w.residents.contains_key(&post.author) {
            return Err(conflict());
        }
        if let Some(t) = &req.translate
            && (t.post_id != post.id || t.author != post.author || t.published_minute != post.at.0)
        {
            continue;
        }
        if !needle.is_empty() && !post.text.to_lowercase().contains(&needle) {
            continue;
        }
        let parsed = analyze(&post.text);
        if req.region.is_some_and(|r| parsed.region() != Some(r))
            || req.language.is_some_and(|l| !l.accepts(parsed.languages()))
        {
            continue;
        }
        // app_id=8 is the reserved public R6 archive, not a social account.
        let source = json!({"app_id":8, "post_id":post.id,"version":1,
                          "author":post.author,"published_minute":post.at.0});
        let mut row = json!({
            "source":source, "original":post.text, "region":parsed.region(), "rule":parsed.rule(),
            "languages":parsed.languages(), "ambiguous":parsed.ambiguous_price(),
            "risk":reader.map(|r|parsed.risk(&r.languages))
        });
        if let Some(t) = &req.translate {
            row["translation"] = json!(parsed.translate(t.target, mode == Mode::Local));
        }
        rows.push(row);
    }
    if req.translate.is_some() && rows.len() != 1 {
        return Err(missing());
    }
    if sim.store.localization_revision(now) != Some(revision) {
        return Err(conflict());
    }
    Ok(
        json!({"world_id":id, "revision":revision,"now_minute":now,"reader":req.reader,"skills":skills,
              "cost_minutes":0,"amount_minor":0,"provider_available":mode==Mode::Local,
              "rows":rows}),
    )
}

pub(crate) async fn read(
    State(s): State<AppState>,
    Json(req): Json<Lookup>,
) -> Result<Response, ApiError> {
    let mode = mode();
    let id = s
        .world_id
        .clone()
        .filter(|id| id == &req.world_id && mode != Mode::Off && !s.is_running())
        .ok_or_else(|| ApiError(StatusCode::CONFLICT, "Обновите мир".into()))?;
    let body = s
        .query(Box::new(move |sim| project(sim, &id, mode, req)))
        .await?;
    Ok(([(header::CACHE_CONTROL, "no-store")], Json(body)).into_response())
}

#[cfg(test)]
#[path = "../../lab/internet-2027/114-localization/server_tests.rs"]
mod tests;
