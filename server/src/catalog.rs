//! Read-only observer shelf. No developer plans, account IDs, unpublished
//! works or executable user-supplied data are included in the response.
use crate::{ApiError, AppState};
use aiworld_core::catalog::{Language, Projection, Scope, valid_query};
use axum::{
    Json,
    extract::{Query, State},
    http::{StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Lookup {
    world_id: String,
    #[serde(default)]
    lang: Language,
    query: Option<String>,
}

pub(crate) async fn read(
    State(state): State<AppState>,
    Query(q): Query<Lookup>,
) -> Result<Response, ApiError> {
    let Some(id) = state.world_id.clone().filter(|id| id == &q.world_id) else {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Откройте текущий мир заново".into(),
        ));
    };
    if !valid_query(q.query.as_deref()) {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Проверьте строку поиска".into(),
        ));
    }
    let err = || {
        (
            StatusCode::SERVICE_UNAVAILABLE,
            "Каталог недоступен".to_string(),
        )
    };
    let body = state
        .query(Box::new(move |sim| {
            let scope = Scope::current(sim, &id).map_err(|_| err())?;
            // No №81/85/92 live mechanical adapters on the standalone base.
            // The integration supplies the viewer-authorized, checked rows HERE,
            // never from query parameters or unverified advertised capabilities.
            let source = Projection {
                scope: scope.clone(),
                apps: &[],
                accounts: &[],
            };
            let shelf = source
                .shelf(&scope, q.lang, q.query.as_deref())
                .map_err(|_| err())?;
            serde_json::to_value(shelf).map_err(|_| err())
        }))
        .await?;
    Ok(([(header::CACHE_CONTROL, "no-store")], Json(body)).into_response())
}
