//! Local owner-controlled R6 screen. The browser never supplies the effective reader/author.
//! A missing opt-in, actor token or host save identity does not grant extra privileges.
use super::*;
use aiworld_core::consent167::{self as c, Command, Link, Surface};
use axum::response::Html;

fn absent() -> ApiError {
    ApiError(StatusCode::NOT_FOUND, "Недоступно".into())
}
/// The host identity and file birth distinguish same-seed copies and a file
/// replaced at the same name. If a filesystem has no birth time, fail closed.
pub(super) fn identity(p: &std::path::Path) -> std::io::Result<String> {
    use std::time::UNIX_EPOCH;
    let path = p.canonicalize()?;
    let m = path.metadata()?;
    let birth = m
        .created()?
        .duration_since(UNIX_EPOCH)
        .map_err(std::io::Error::other)?
        .as_nanos();
    Ok(format!(
        "{:016x}-{birth:x}",
        aiworld_core::rng::fnv1a(path.as_os_str().as_encoded_bytes())
    ))
}
fn scope(s: &AppState) -> Result<String, ApiError> {
    if std::env::var("AIWORLD_CONSENT").as_deref() != Ok("1") {
        return Err(absent());
    }
    let file = identity(&s.paths.db)
        .ok()
        .filter(|x| Some(x) == s.consent167_file.as_ref())
        .ok_or_else(absent)?;
    let host = s.world_id.as_deref().unwrap_or("standalone");
    Ok(format!(
        "w{:016x}-{file}",
        aiworld_core::rng::fnv1a(host.as_bytes())
    ))
}
fn current(sim: &aiworld_core::sim::Sim) -> Result<(), (StatusCode, String)> {
    if sim.store.consent167_fresh().unwrap_or(false) {
        Ok(())
    } else {
        Err((
            StatusCode::CONFLICT,
            "Мир изменился; откройте заново".into(),
        ))
    }
}
pub(super) fn enabled_for(s: &AppState) -> bool {
    scope(s).is_ok()
}
fn principal(h: &HeaderMap) -> Option<u32> {
    let configured = std::env::var("AIWORLD_CONSENT_TOKEN").ok()?;
    if !(24..=160).contains(&configured.len()) {
        return None;
    }
    let got = h
        .get(header::AUTHORIZATION)?
        .to_str()
        .ok()?
        .strip_prefix("Bearer ")?;
    if got != configured {
        return None;
    }
    std::env::var("AIWORLD_CONSENT_ACTOR")
        .ok()?
        .parse()
        .ok()
        .filter(|n| *n > 0)
}
pub(super) async fn screen(State(s): State<AppState>) -> Result<Html<&'static str>, ApiError> {
    scope(&s)?;
    Ok(Html(include_str!("consent167.html")))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Page {
    #[serde(default)]
    after: u32,
}
pub(super) async fn state(
    State(s): State<AppState>,
    Query(page): Query<Page>,
    h: HeaderMap,
) -> Result<Json<Value>, ApiError> {
    let world = scope(&s)?;
    let actor = principal(&h);
    let session = s.consent167_session.clone();
    Ok(Json(
        s.query(Box::new(move |sim| {
            current(sim)?;
            let b = &sim.world.consent167;
            let origin = b.origin().unwrap_or(&world);
            let now = sim.world.now.0;
            let viewer = actor.filter(|id| {
                sim.world
                    .residents
                    .get(id)
                    .is_some_and(|r| r.alive && !r.real)
            });
            let mut links: Vec<_> = b
                .list(origin, viewer, now, page.after)
                .into_iter()
                .map(|mut l| {
                    l.world = world.clone();
                    l
                })
                .collect();
            let next = if links.len() > 32 {
                links.truncate(32);
                links.last().map(|l| l.id)
            } else {
                None
            };
            current(sim)?;
            Ok(json!({"world":world,"now":now,"next":next,
            "links":links,
            "owner":viewer.map(|id|json!({"id":id,"session":session,"preview":b.preview(id,sim.world.now.0)}))}))
        }))
        .await?,
    ))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Open {
    world: String,
    id: u32,
    version: u64,
    stamp: String,
    surface: Surface,
}
pub(super) async fn open(
    State(s): State<AppState>,
    h: HeaderMap,
    Query(q): Query<Open>,
) -> Result<Json<Value>, ApiError> {
    let world = scope(&s)?;
    if world != q.world {
        return Err(absent());
    }
    let actor = principal(&h);
    Ok(Json(s.query(Box::new(move|sim|{
        let viewer=actor.filter(|id|sim.world.residents.get(id).is_some_and(|r|r.alive && !r.real));
        current(sim)?;
        let origin=sim.world.consent167.origin().unwrap_or(&world).to_owned();
        let l=Link{world:origin,id:q.id,version:q.version,stamp:q.stamp.clone()};
        sim.world.consent167.resolve(&l,viewer,sim.world.now.0,q.surface).map(|p|json!({"link":Link{world,id:q.id,version:q.version,stamp:q.stamp.clone()},"author":p.author,"text":p.text})).ok_or_else(||(StatusCode::NOT_FOUND,"Недоступно".into()))
    })).await?))
}
pub(super) async fn write(
    State(s): State<AppState>,
    h: HeaderMap,
    Json(mut q): Json<Command>,
) -> Result<Json<Value>, ApiError> {
    let world = scope(&s)?;
    let actor = principal(&h).ok_or_else(absent)?;
    if q.world != world {
        return Err(absent());
    }
    let active = s.consent167_session.as_deref().ok_or_else(absent)?;
    if h.get("x-aiworld-consent-session")
        .and_then(|h| h.to_str().ok())
        != Some(active)
    {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Сессия изменилась; перечитайте состояние".into(),
        ));
    }
    if s.is_running() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Дождитесь окончания расчёта".into(),
        ));
    }
    Ok(Json(
        s.query(Box::new(move |sim| {
            current(sim)?;
            let origin = sim.world.consent167.origin().unwrap_or(&world).to_owned();
            q.world = origin.clone();
            c::command(sim, &origin, actor, q)
                .map(|mut r| {
                    if let Some(l) = &mut r.link {
                        l.world = world;
                    }
                    json!(r)
                })
                .map_err(|e| (StatusCode::CONFLICT, e.to_string()))
        }))
        .await?,
    ))
}
pub(super) async fn no_store(
    req: axum::extract::Request,
    next: axum::middleware::Next,
) -> Response {
    let mut r = next.run(req).await;
    r.headers_mut().insert(
        header::CACHE_CONTROL,
        HeaderValue::from_static("no-store, private"),
    );
    r.headers_mut().insert(
        header::REFERRER_POLICY,
        HeaderValue::from_static("no-referrer"),
    );
    r.headers_mut().insert(
        header::X_CONTENT_TYPE_OPTIONS,
        HeaderValue::from_static("nosniff"),
    );
    r
}
