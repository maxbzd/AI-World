//! The program's own HTTP API (`/app/api/...`) and the routing that ties the menu, the viewer
//! and the open world into one local web server.

use crate::app::*;
use crate::{export, settings, update, worlds};
use aiworld_core::mind::Mind;
use axum::{
    Json, Router,
    body::Body,
    extract::{Path, Request, State},
    http::{HeaderValue, Method, StatusCode, header},
    middleware::{self, Next},
    response::{IntoResponse, Redirect, Response},
    routing::{any, delete, get, post},
};
use serde_json::{Value, json};
use std::sync::Arc;
use tower::ServiceExt;
use tower_http::services::ServeDir;

type S = State<Arc<App>>;

pub struct ApiErr(StatusCode, String);
impl IntoResponse for ApiErr {
    fn into_response(self) -> Response {
        (self.0, Json(json!({"error": self.1}))).into_response()
    }
}
type R = Result<Json<Value>, ApiErr>;

fn bad(e: impl std::fmt::Display) -> ApiErr {
    ApiErr(StatusCode::BAD_REQUEST, format!("{e:#}"))
}
fn fail(e: impl std::fmt::Display) -> ApiErr {
    ApiErr(StatusCode::INTERNAL_SERVER_ERROR, format!("{e:#}"))
}

/// Only pages served by this program may talk to it: the Host must be ours (no DNS-rebinding), and a
/// request that changes something must come from our own origin and carry our header.
async fn guard(State(app): S, req: Request, next: Next) -> Response {
    let host = req.headers().get(header::HOST).and_then(|h| h.to_str().ok()).unwrap_or("").to_string();
    let ok_hosts = [format!("127.0.0.1:{}", app.port), format!("localhost:{}", app.port)];
    if !ok_hosts.contains(&host) {
        return ApiErr(StatusCode::FORBIDDEN, "неизвестный адрес".into()).into_response();
    }
    if req.uri().path() == "/menu" {
        return Redirect::temporary("/menu/").into_response();
    }
    let safe = matches!(*req.method(), Method::GET | Method::HEAD | Method::OPTIONS);
    if !safe {
        if let Some(o) = req.headers().get(header::ORIGIN).and_then(|h| h.to_str().ok()) {
            if o != format!("http://{host}") {
                return ApiErr(StatusCode::FORBIDDEN, "чужой источник запроса".into()).into_response();
            }
        }
        if req.uri().path().starts_with("/app/api/") && !req.headers().contains_key("x-aiworld") {
            return ApiErr(StatusCode::FORBIDDEN, "нужен заголовок X-AIWorld".into()).into_response();
        }
    }
    next.run(req).await
}

async fn no_cache(req: Request, next: Next) -> Response {
    let mut r = next.run(req).await;
    r.headers_mut().insert(header::CACHE_CONTROL, HeaderValue::from_static("no-cache"));
    r
}

async fn attachment(req: Request, next: Next) -> Response {
    let name = req.uri().path().rsplit('/').next().unwrap_or("export.zip").to_string();
    let mut r = next.run(req).await;
    if let Ok(v) = HeaderValue::from_str(&format!("attachment; filename=\"{name}\"")) {
        r.headers_mut().insert(header::CONTENT_DISPOSITION, v);
    }
    r
}

pub fn router(app: Arc<App>) -> Router {
    let menu = ServeDir::new(app.menu_dir());
    let dl = ServeDir::new(app.exports_dir());
    let art = ServeDir::new(app.data.join("art"));
    let api = Router::new()
        .route("/worlds/{id}/groups121",post(groups121).layer(axum::extract::DefaultBodyLimit::max(8192)))
        .route("/ping", get(ping))
        .route("/heartbeat", post(heartbeat))
        .route("/state", get(state))
        .route("/settings", get(get_settings).post(post_settings))
        .route("/settings/import-preview", post(preview_import))
        .route("/settings/test", post(test_model))
        .route("/settings/sandbase", post(crate::sandbase::check))
        .route("/studio/{id}/dictation", post(crate::studio::dictation).layer(axum::extract::DefaultBodyLimit::max(crate::dictation::LIMIT)))
        .route("/studio/{id}/sandbase", post(crate::studio::draft_text).layer(axum::extract::DefaultBodyLimit::max(8192)))
        .route("/studio/{id}/prepare", post(crate::studio::prepare))
        .route("/studio/{id}/start", post(crate::studio::start).layer(axum::extract::DefaultBodyLimit::max(40 * 1024 * 1024)))
        .route("/studio/{id}/chat", post(crate::studio::chat))
        .route("/studio/{id}/create-character", post(crate::studio::create_character))
        .route("/studio/{id}/preview", post(crate::studio::validate_scenario).layer(axum::extract::DefaultBodyLimit::max(40 * 1024 * 1024)))
        .route("/worlds", get(list_worlds).post(create_world))
        .route("/compare/{left}/{right}", get(compare_worlds))
        .route("/worlds/{id}/experiment", post(experiment))
        .route("/worlds/{id}/open", post(open_world))
        .route("/worlds/{id}/duplicate", post(duplicate_world))
        .route("/worlds/{id}/rename", post(rename_world))
        .route("/worlds/{id}/cast", post(cast_world))
        .route("/worlds/{id}", delete(delete_world))
        .route("/world/close", post(close_world))
        .route("/job", get(job).delete(job_clear))
        .route("/export", post(export_world))
        .route("/exports", get(list_exports))
        .route("/exports/{file}", delete(delete_export))
        .route("/open-folder", post(open_folder))
        .route("/update", get(get_update))
        .route("/log", get(get_log))
        .route("/quit", post(quit))
        .route("/{*rest}", any(|| async { ApiErr(StatusCode::NOT_FOUND, "нет такого запроса".into()) }));
    Router::new()
        .nest("/app/api", api)
        .nest_service("/app/dl", tower::ServiceBuilder::new().layer(middleware::from_fn(attachment)).service(dl))
        .nest_service("/app/art", tower::ServiceBuilder::new().layer(middleware::from_fn(no_cache)).service(art))
        .nest_service("/menu", tower::ServiceBuilder::new().layer(middleware::from_fn(no_cache)).service(menu))
        .fallback(fallback)
        .layer(middleware::from_fn_with_state(app.clone(), guard))
        .with_state(app)
}

/// `/api/*` and `/ws` belong to the open world; everything else is the viewer's files.
async fn fallback(State(app): S, req: Request) -> Response {
    let path = req.uri().path().to_string();
    if path == "/" || (path.starts_with("/api/") && req.method() != Method::GET) || path == "/ws" {
        if let Some((id, _, state)) = app.current_state() {
            if crate::studio::pending(&state).await {
                if path == "/" { return Redirect::temporary(&format!("/menu/studio.html?id={id}")).into_response(); }
                return ApiErr(StatusCode::CONFLICT, "Сначала подтвердите состав жителей".into()).into_response();
            }
        }
    }
    if path.starts_with("/api/") || path == "/ws" {
        app.touch();
        return match app.current_router() {
            Some(r) => r.oneshot(req).await.into_response(),
            None => ApiErr(StatusCode::CONFLICT, "мир не открыт: откройте или создайте мир в меню".into()).into_response(),
        };
    }
    if path == "/" && app.current_router().is_none() {
        return Redirect::temporary("/menu/").into_response();
    }
    let svc = tower::ServiceBuilder::new().layer(middleware::from_fn(no_cache)).service(ServeDir::new(app.viewer_dir()));
    match svc.oneshot(req).await {
        Ok(r) => r.map(Body::new),
        Err(e) => match e {},
    }
}

async fn ping(State(app): S) -> R {
    Ok(Json(json!({"app": "aiworld", "version": version(), "pid": std::process::id(), "port": app.port})))
}

async fn heartbeat(State(app): S) -> R {
    app.touch();
    Ok(Json(json!({"ok": true})))
}

async fn state(State(app): S) -> R {
    app.touch();
    let world = match app.current_state() {
        Some((id, name, st)) => {
            let s = st.status().await.map(|v| v).unwrap_or(Value::Null);
            Some(json!({"id": id, "name": name, "date": s["date"], "residents": s["residents"], "events": s["events"], "running": s["running"]}))
        }
        None => None,
    };
    let set = app.settings.read().unwrap().clone();
    let n_minds = settings::effective(&app.providers(), &set).map(|v| v.len()).unwrap_or(0);
    let cached = app.update.lock().unwrap().as_ref().map(|x| x.1.clone());
    let last = app.list_worlds().into_iter().max_by_key(|w| w["last_opened"].as_u64().unwrap_or(0)).filter(|w| w["last_opened"].as_u64().unwrap_or(0) > 0).map(|w| json!({"id": w["id"], "name": w["name"], "date": w["date"], "residents": w["residents"]}));
    let n_worlds = app.list_worlds().len();
    Ok(Json(json!({
        "app": "aiworld",
        "version": version(),
        "os": std::env::consts::OS,
        "data_dir": app.data.display().to_string(),
        "portable": app.portable,
        "preview": crate::PREVIEW,
        "commit": option_env!("AIWORLD_COMMIT"),
        "max_founders": aiworld_core::studio::MAX_FOUNDERS,
        "session_settings": app.session_settings,
        "port": app.port,
        "world": world,
        "last_world": last,
        "n_worlds": n_worlds,
        "job": app.job.lock().unwrap().clone(),
        "mode": set.mode,
        "n_minds": n_minds,
        "keys": set.keys.values().filter(|k| !k.trim().is_empty()).count(),
        "update": cached,
        "check_updates": set.check_updates,
    })))
}

async fn get_settings(State(app): S) -> R {
    let s = app.settings.read().unwrap().clone();
    settings::describe(&app.providers(), &s).map(Json).map_err(fail)
}

async fn preview_import(State(app): S, Json(body): Json<Value>) -> R {
    let mut s = app.settings.read().unwrap().clone();
    let base = body["env"].as_str().ok_or_else(|| bad("Выберите сервис"))?;
    if !settings::all_models(&app.providers(), &s).map_err(fail)?.iter().any(|m| m.api_key_env == base) {
        return Err(bad("Неизвестный сервис"));
    }
    let lines = body["lines"].as_array().ok_or_else(|| bad("Нужен список ключей"))?;
    let mut patch = json!({"keys":body["keys"]});
    if let Some(id) = body.get("cloudflare_account_id") { patch["cloudflare_account_id"] = id.clone(); }
    settings::apply_patch(&mut s, &patch).map_err(bad)?;
    settings::preview_import(&s, base, lines).map(Json).map_err(bad)
}

async fn post_settings(State(app): S, Json(patch): Json<Value>) -> R {
    if app.is_running() {
        return Err(ApiErr(StatusCode::CONFLICT, "идёт расчёт мира: сначала остановите его (в мире кнопка «Авто»), затем меняйте настройки".into()));
    }
    let mut s = app.settings.read().unwrap().clone();
    settings::apply_patch(&mut s, &patch).map_err(bad)?;
    if crate::PREVIEW { s.check_updates = false; }
    if !app.session_settings {
        s.save(&app.settings_path()).map_err(fail)?;
    }
    aiworld_core::llm::set_api_keys(s.keys.clone());
    *app.settings.write().unwrap() = s;
    app.log("settings saved");
    // An open world was built with the old choice of models: open it again so the next run uses the new one.
    let reopened = if let Some((id, _, _)) = app.current_state() {
        if let Err(e) = app.open_world(&id).await {
            app.close_world();
            return Err(ApiErr(StatusCode::BAD_REQUEST, format!("Настройки сохранены, но мир не удалось открыть заново: {e:#}")));
        }
        true
    } else {
        false
    };
    let s = app.settings.read().unwrap().clone();
    let mut d = settings::describe(&app.providers(), &s).map_err(fail)?;
    d["world_reopened"] = json!(reopened);
    Ok(Json(d))
}

/// One real, tiny question to one model with one key: does it answer, how fast.
async fn test_model(State(app): S, Json(body): Json<Value>) -> R {
    let name = body["name"].as_str().unwrap_or("").to_string();
    let n = match body.get("key") {
        None => 1,
        Some(v) => v.as_u64().filter(|n| (1..=settings::MAX_KEYS as u64).contains(n))
            .ok_or_else(|| bad("Неверный номер ключа"))? as usize,
    };
    let s = app.settings.read().unwrap().clone();
    let all = settings::all_models(&app.providers(), &s).map_err(fail)?;
    let mut cfg = all.iter().find(|m| m.name == name).cloned().ok_or_else(|| bad(format!("нет модели «{name}»")))?;
    if cfg.paid && !s.paid_ok && !settings::credits_allowed(&s, &cfg) {
        return Err(bad("Проверка платных моделей отключена"));
    }
    cfg.rate_group.get_or_insert_with(|| format!("model:{}", cfg.name));
    let slot = settings::slot_name(&cfg.api_key_env, n);
    let key = s.key(&slot).to_string();
    if key.is_empty() {
        return Ok(Json(json!({"ok": false, "error": "ключ не введён"})));
    }
    aiworld_core::llm::set_api_keys(s.keys.clone());
    cfg.api_key_env = slot;
    cfg.max_attempts = 1;
    cfg.timeout_secs = cfg.timeout_secs.min(90);
    let pack = app.pack_src();
    let r = tokio::task::spawn_blocking(move || {
        let pack = aiworld_core::pack::Pack::load(&pack).map_err(|e| format!("{e:#}"))?;
        let menu = aiworld_core::llm::WorldMenu::from_pack(&pack);
        let mind = aiworld_core::llm::OpenAiCompat::new(cfg, &menu, None).map_err(|e| format!("{e:#}"))?;
        let t0 = std::time::Instant::now();
        let res = mind.reflect(&aiworld_core::mind::ReflectRequest { view: aiworld_core::mind::sample_view(), reason: aiworld_core::model::WakeReason::Weekly });
        let ms = t0.elapsed().as_millis() as u64;
        match res {
            Ok(r) => Ok(json!({"ok": true, "ms": ms, "thought": r.thought, "intents": r.intents})),
            Err(e) => Err(format!("{e:#}")),
        }
    })
    .await
    .map_err(fail)?;
    Ok(Json(match r {
        Ok(v) => v,
        // The error text may quote the request; never let a key through.
        Err(e) => json!({"ok": false, "error": e.replace(&key, "***").chars().take(600).collect::<String>()}),
    }))
}

async fn experiment(State(app): S, Path(id): Path<String>, Json(body): Json<Value>) -> R {
    app.touch();
    crate::compare::experiment(app, id, body).await.map(Json).map_err(bad)
}

async fn compare_worlds(State(app): S, Path((left,right)): Path<(String,String)>) -> R {
    app.touch();
    tokio::task::spawn_blocking(move || crate::compare::compare(&app,&left,&right)).await.map_err(fail)?.map(Json).map_err(bad)
}

async fn list_worlds(State(app): S) -> R {
    app.touch();
    Ok(Json(json!({"worlds": app.list_worlds(), "current": app.current_state().map(|c| c.0), "max_founders": aiworld_core::studio::MAX_FOUNDERS})))
}

async fn create_world(State(app): S, Json(b): Json<Value>) -> R {
    let name = b["name"].as_str().unwrap_or("").to_string();
    let n = match b.get("residents") {
        None => 40,
        Some(raw) => raw.as_u64().and_then(|n| u32::try_from(n).ok())
            .ok_or_else(|| bad(anyhow::anyhow!("Число жителей должно быть целым")))?,
    };
    let seed = b["seed"].as_u64();
    let id = worlds::create(&app, &name, n, seed, b["studio"].as_bool() == Some(true)).await.map_err(bad)?;
    // The world exists in any case; if it cannot be opened (no model is ready) the page says why.
    if b["open"].as_bool().unwrap_or(true) {
        if let Err(e) = app.open_world(&id).await {
            return Ok(Json(json!({"id": id, "opened": false, "error": format!("{e:#}")})));
        }
    }
    Ok(Json(json!({"id": id, "opened": true})))
}

async fn open_world(State(app): S, Path(id): Path<String>) -> R {
    app.open_world(&id).await.map_err(bad)?;
    Ok(Json(json!({"ok": true, "id": id})))
}

async fn duplicate_world(State(app): S, Path(id): Path<String>, Json(b): Json<Value>) -> R {
    let new = worlds::duplicate(&app, &id, b["name"].as_str().unwrap_or(""), b["reseed"].as_bool().unwrap_or(false)).await.map_err(bad)?;
    Ok(Json(json!({"id": new})))
}

async fn rename_world(State(app): S, Path(id): Path<String>, Json(b): Json<Value>) -> R {
    worlds::rename(&app, &id, b["name"].as_str().unwrap_or("")).map_err(bad)?;
    Ok(Json(json!({"ok": true})))
}

async fn delete_world(State(app): S, Path(id): Path<String>) -> R {
    worlds::delete(&app, &id).await.map_err(bad)?;
    Ok(Json(json!({"ok": true})))
}

async fn cast_world(State(app): S, Path(id): Path<String>, Json(b): Json<Value>) -> R {
    worlds::start_cast(&app, &id, b["brief"].as_str().unwrap_or("realistic")).map_err(bad)?;
    Ok(Json(json!({"ok": true})))
}

async fn close_world(State(app): S) -> R {
    let _g = app.switch.lock().await;
    if app.is_running() {
        return Err(ApiErr(StatusCode::CONFLICT, "идёт расчёт мира: остановите его (кнопка «Авто» в мире) и подождите несколько секунд".into()));
    }
    app.close_world();
    Ok(Json(json!({"ok": true})))
}

async fn job(State(app): S) -> R {
    Ok(Json(json!({"job": app.job.lock().unwrap().clone()})))
}

async fn job_clear(State(app): S) -> R {
    let mut j = app.job.lock().unwrap();
    if j.as_ref().is_some_and(|x| x.finished) {
        *j = None;
    }
    Ok(Json(json!({"ok": true})))
}

async fn export_world(State(app): S, Json(b): Json<Value>) -> R {
    let id = match b["world"].as_str() {
        Some(id) => id.to_string(),
        None => app.current_state().map(|c| c.0).ok_or_else(|| bad("не выбран мир"))?,
    };
    worlds_check(&id)?;
    let opts = export::Opts { include_db: b["include_db"].as_bool().unwrap_or(false), full_calls: b["full_calls"].as_bool().unwrap_or(false) };
    let mut live = export::Live::default();
    if let Some((cid, _, st)) = app.current_state() {
        // While a run is going the simulation answers no questions; the log in the file is enough.
        if cid == id && !st.is_running() {
            type J = aiworld_server::Job;
            let q = |f: fn(&aiworld_core::sim::Sim) -> Value| -> J { Box::new(move |sim| Ok(f(sim))) };
            live.snapshot = st.query(q(aiworld_server::adapter::snapshot)).await.ok();
            live.stats = st.query(q(aiworld_server::adapter::stats)).await.ok();
            live.usage = st.query(q(aiworld_server::adapter::usage)).await.ok();
            live.rankings = st.query(Box::new(|sim| Ok(aiworld_server::adapter::rankings(sim, 50)))).await.ok();
        }
    }
    let app2 = app.clone();
    let out = tokio::task::spawn_blocking(move || export::build(&app2, &id, &opts, &live)).await.map_err(fail)?.map_err(fail)?;
    let size = std::fs::metadata(&out).map(|m| m.len()).unwrap_or(0);
    let file = out.file_name().map(|f| f.to_string_lossy().to_string()).unwrap_or_default();
    Ok(Json(json!({"file": file, "path": out.display().to_string(), "size_mb": (size as f64 / 1_048_576.0 * 10.0).round() / 10.0, "url": format!("/app/dl/{file}")})))
}

fn worlds_check(id: &str) -> Result<(), ApiErr> {
    check_id(id).map_err(bad)
}

async fn list_exports(State(app): S) -> R {
    let mut v: Vec<(u64, Value)> = Vec::new();
    if let Ok(rd) = std::fs::read_dir(app.exports_dir()) {
        for e in rd.flatten() {
            let name = e.file_name().to_string_lossy().to_string();
            if !name.ends_with(".zip") {
                continue;
            }
            let md = e.metadata().ok();
            let mtime = md.as_ref().and_then(|m| m.modified().ok()).and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_secs()).unwrap_or(0);
            v.push((mtime, json!({"file": name, "size_mb": (md.map(|m| m.len()).unwrap_or(0) as f64 / 1_048_576.0 * 10.0).round() / 10.0, "time": stamp(mtime), "url": format!("/app/dl/{name}")})));
        }
    }
    v.sort_by(|a, b| b.0.cmp(&a.0));
    Ok(Json(json!({"exports": v.into_iter().map(|x| x.1).collect::<Vec<_>>(), "dir": app.exports_dir().display().to_string()})))
}

async fn delete_export(State(app): S, Path(file): Path<String>) -> R {
    if file.contains(['/', '\\']) || !file.ends_with(".zip") || file.starts_with('.') {
        return Err(bad("недопустимое имя файла"));
    }
    std::fs::remove_file(app.exports_dir().join(&file)).map_err(fail)?;
    Ok(Json(json!({"ok": true})))
}

async fn open_folder(State(app): S, Json(b): Json<Value>) -> R {
    let dir = match b["what"].as_str().unwrap_or("data") {
        "exports" => app.exports_dir(),
        "logs" => app.logs_dir(),
        "install" => app.root.clone(),
        _ => app.data.clone(),
    };
    let _ = std::fs::create_dir_all(&dir);
    crate::open_path(&dir.display().to_string());
    Ok(Json(json!({"ok": true, "path": dir.display().to_string()})))
}

async fn get_update(State(app): S, axum::extract::Query(q): axum::extract::Query<std::collections::HashMap<String, String>>) -> R {
    if crate::PREVIEW {
        return Ok(Json(json!({"current":version(), "ok":true, "newer":false, "preview":true})));
    }
    let force = q.contains_key("force");
    let app2 = app.clone();
    let v = tokio::task::spawn_blocking(move || update::check(&app2, force)).await.map_err(fail)?;
    Ok(Json(v))
}

async fn get_log(State(app): S) -> R {
    let data = std::fs::read(app.logs_dir().join("app.log")).unwrap_or_default();
    let start = data.len().saturating_sub(40_000);
    Ok(Json(json!({"log": String::from_utf8_lossy(&data[start..]).to_string()})))
}

async fn quit(State(app): S, Json(b): Json<Value>) -> R {
    if app.is_running() && !b["force"].as_bool().unwrap_or(false) {
        return Err(ApiErr(StatusCode::CONFLICT, "running".into()));
    }
    app.log("quit requested from the menu");
    app.close_world();
    tokio::spawn(async {
        tokio::time::sleep(std::time::Duration::from_millis(400)).await;
        std::process::exit(0);
    });
    Ok(Json(json!({"ok": true})))
}

#[derive(serde::Deserialize)]
#[serde(tag="type",rename_all="snake_case",deny_unknown_fields)]
enum DistrictIntent { View{actor:u32}, Enable, Disable, Act{request:aiworld_core::local_groups::Request} }
async fn groups121(State(app):S,Path(id):Path<String>,Json(intent):Json<DistrictIntent>)->R{
    use aiworld_core::local_groups::io;
    check_id(&id).map_err(bad)?;
    let _switch=app.switch.lock().await;
    if !matches!(intent,DistrictIntent::View{..}) && (app.current.read().unwrap().as_ref().is_some_and(|w|w.id==id)||app.job.lock().unwrap().as_ref().is_some_and(|j|!j.finished&&j.world==id)){
        return Err(ApiErr(StatusCode::CONFLICT,"Закройте мир и дождитесь завершения расчёта перед изменением.".into()))
    }
    let db=app.world_db(&id);
    let v=tokio::task::spawn_blocking(move||match intent{DistrictIntent::View{actor}=>io::view(&db,actor),DistrictIntent::Enable=>io::switch(&db,true),DistrictIntent::Disable=>io::switch(&db,false),DistrictIntent::Act{request}=>io::act(&db,request)}).await.map_err(bad)?.map_err(bad)?;
    Ok(Json(v))
}
