//! AI World network server: exposes one simulation to viewers over HTTP and WebSocket (localhost only).

pub mod adapter;
mod events_db;
mod consent167;
mod overview;

use adapter::{Paths, RunError, RunSpec};
use axum::{
    Json, Router,
    body::Bytes,
    extract::{DefaultBodyLimit, Path as UrlPath, Query, State, WebSocketUpgrade, ws::{Message, WebSocket}},
    http::{HeaderMap, HeaderValue, StatusCode, header},
    response::{IntoResponse, Response},
    routing::{any, get, post},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use tokio::sync::{broadcast, mpsc, oneshot};
use tower_http::cors::{AllowOrigin, CorsLayer};
use tower_http::services::ServeDir;

const WS_CHUNK: i64 = 500;
/// Largest photo accepted (the viewer shrinks pictures before sending; this is a safety limit).
const PHOTO_MAX_BYTES: usize = 8 * 1024 * 1024;

pub struct Config {
    pub db: PathBuf,
    pub pack: PathBuf,
    pub static_dir: Option<PathBuf>,
}

/// Work for the simulation thread: a closure over the sim, whose answer goes back as JSON.
pub type Job = Box<dyn FnOnce(&mut aiworld_core::sim::Sim) -> Result<Value, (StatusCode, String)> + Send>;

enum Cmd {
    Query(Job, oneshot::Sender<Result<Value, (StatusCode, String)>>),
    Snapshot(oneshot::Sender<Value>),
    Run(RunSpec, oneshot::Sender<Result<adapter::RunOutcome, RunError>>),
}

#[derive(Clone)]
pub struct AppState {
    consent167_file: Option<String>,
    consent167_session:Option<String>,
    world_id: Option<String>,
    paths: Paths,
    tx: std::sync::mpsc::Sender<Cmd>,
    running: Arc<AtomicBool>,
    bus: broadcast::Sender<Arc<String>>,
}

/// Errors are rendered as `{"error": "..."}` with the right status.
pub struct ApiError(pub StatusCode, pub String);

impl std::fmt::Display for ApiError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.1)
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (self.0, Json(json!({"error": self.1}))).into_response()
    }
}

fn internal(msg: impl ToString) -> ApiError {
    ApiError(StatusCode::INTERNAL_SERVER_ERROR, msg.to_string())
}

impl AppState {
    fn new(cfg: &Config, world_id: Option<String>) -> anyhow::Result<AppState> {
        let paths = Paths { db: cfg.db.clone(), pack: cfg.pack.clone() };
        let (tx, rx) = std::sync::mpsc::channel::<Cmd>();
        let p = paths.clone();
        let (ready_tx, ready_rx) = std::sync::mpsc::channel::<Result<(), String>>();
        // `Sim` is not Sync (rusqlite), so it lives on one dedicated OS thread.
        std::thread::Builder::new().name("sim".into()).spawn(move || {
            // The Sim is created on this thread because it cannot be moved between threads.
            let mut sim = match adapter::open_sim(&p.db, &p.pack) {
                Ok(s) => {
                    let _ = ready_tx.send(Ok(()));
                    s
                }
                Err(e) => {
                    let _ = ready_tx.send(Err(format!("{e:#}")));
                    return;
                }
            };
            while let Ok(cmd) = rx.recv() {
                match cmd {
                    Cmd::Query(job, reply) => {
                        let _ = reply.send(job(&mut sim));
                    }
                    Cmd::Snapshot(reply) => {
                        let _ = reply.send(adapter::snapshot(&sim));
                    }
                    Cmd::Run(spec, reply) => {
                        let _ = reply.send(adapter::run(&mut sim, &spec, &p.db, &p.pack));
                    }
                }
            }
        })?;
        ready_rx.recv()?.map_err(|e| anyhow::anyhow!(e))?;
        let (bus, _) = broadcast::channel(16384);
        let consent167_file = consent167::identity(&paths.db).ok();
        let consent167_session=if std::env::var("AIWORLD_CONSENT").as_deref()==Ok("1") {
            Some(rusqlite::Connection::open_in_memory()?.query_row("SELECT lower(hex(randomblob(16)))",[],|r|r.get(0))?)
        } else {None};
        Ok(AppState { consent167_session,consent167_file, world_id, paths, tx, running: Arc::new(AtomicBool::new(false)), bus })
    }

    pub async fn snapshot(&self) -> Result<Value, ApiError> {
        let (r, rx) = oneshot::channel();
        self.tx.send(Cmd::Snapshot(r)).map_err(|_| internal("simulation thread is gone"))?;
        let mut world = rx.await.map_err(|_| internal("simulation thread is gone"))?;
        if let Some(id) = &self.world_id { world["world_id"] = json!(id); }
        if consent167::enabled_for(self) { world["consent167_available"] = json!(true); }
        Ok(world)
    }

    pub async fn query(&self, job: Job) -> Result<Value, ApiError> {
        let (r, rx) = oneshot::channel();
        self.tx.send(Cmd::Query(job, r)).map_err(|_| internal("simulation thread is gone"))?;
        rx.await.map_err(|_| internal("simulation thread is gone"))?.map_err(|(c, m)| ApiError(c, m))
    }

    async fn db<T: Send + 'static>(&self, f: impl FnOnce(&std::path::Path) -> Result<T, String> + Send + 'static) -> Result<T, ApiError> {
        let db = self.paths.db.clone();
        tokio::task::spawn_blocking(move || f(&db))
            .await
            .map_err(internal)?
            .map_err(internal)
    }

    fn publish(&self, v: Value) {
        let _ = self.bus.send(Arc::new(v.to_string()));
    }

    /// Runs the world and pushes the results to every WebSocket client.
    pub async fn do_run(&self, spec: RunSpec) -> Result<Value, ApiError> {
        if self.running.compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst).is_err() {
            return Err(ApiError(StatusCode::CONFLICT, "a run is already in progress".into()));
        }
        struct Reset(Arc<AtomicBool>);
        impl Drop for Reset {
            fn drop(&mut self) {
                self.0.store(false, Ordering::SeqCst);
            }
        }
        let _reset = Reset(self.running.clone());

        let before = self.db(events_db::last_seq).await?;
        self.publish(json!({"type": "run_started"}));
        // While the world runs (minutes, with real models), forward new events as they are committed.
        let stop = Arc::new(AtomicBool::new(false));
        let poller = {
            let (s, stop) = (self.clone(), stop.clone());
            tokio::spawn(async move {
                let mut after = before;
                while !stop.load(Ordering::SeqCst) {
                    tokio::time::sleep(std::time::Duration::from_millis(1500)).await;
                    let a = after;
                    if let Ok((evs, last)) = s.db(move |db| events_db::events_after(db, a, WS_CHUNK)).await {
                        if !evs.is_empty() {
                            after = last;
                            s.publish(json!({"type": "events", "events": evs, "last_seq": last}));
                        }
                    }
                }
                after
            })
        };
        let (r, rx) = oneshot::channel();
        self.tx.send(Cmd::Run(spec, r)).map_err(|_| internal("simulation thread is gone"))?;
        let res = rx.await.map_err(|_| internal("simulation thread is gone"));
        stop.store(true, Ordering::SeqCst);
        let forwarded = poller.await.unwrap_or(before);
        let res = res?;
        let out = match res {
            Ok(o) => o,
            Err(e) => {
                let (code, msg) = match e {
                    RunError::BadRequest(m) => (StatusCode::BAD_REQUEST, m),
                    RunError::Failed(m) => (StatusCode::INTERNAL_SERVER_ERROR, m),
                };
                self.publish(json!({"type": "run_failed", "error": msg}));
                return Err(ApiError(code, msg));
            }
        };

        let mut after = forwarded;
        loop {
            let a = after;
            let (evs, last) = self.db(move |db| events_db::events_after(db, a, WS_CHUNK)).await?;
            if evs.is_empty() {
                break;
            }
            after = last;
            self.publish(json!({"type": "events", "events": evs, "last_seq": last}));
        }
        let world = self.snapshot().await?;
        self.publish(json!({"type": "state", "world": world}));
        let stats = out.stats.clone();
        self.publish(json!({"type": "run_finished", "stats": stats}));
        Ok(json!({"from": out.from, "to": out.to, "stats": out.stats}))
    }
}

async fn api_world(State(s): State<AppState>) -> Result<Json<Value>, ApiError> {
    Ok(Json(s.snapshot().await?))
}

#[derive(Deserialize)]
struct EventsQuery {
    after: Option<i64>,
    limit: Option<i64>,
}

async fn api_events(State(s): State<AppState>, Query(q): Query<EventsQuery>) -> Result<Json<Value>, ApiError> {
    let after = q.after.unwrap_or(0);
    let limit = q.limit.unwrap_or(500);
    if after < 0 || !(1..=5000).contains(&limit) {
        return Err(ApiError(StatusCode::BAD_REQUEST, "after must be >= 0 and limit within 1..=5000".into()));
    }
    let (events, last_seq) = s.db(move |db| events_db::events_after(db, after, limit)).await?;
    // `last_seq` is the end of this page; `head_seq` is the end of the whole log, so a client can
    // jump straight to the newest events.
    let head_seq = s.db(events_db::last_seq).await?;
    Ok(Json(json!({"events": events, "last_seq": last_seq, "head_seq": head_seq})))
}

async fn api_run(State(s): State<AppState>, body: Result<Json<RunSpec>, axum::extract::rejection::JsonRejection>) -> Result<Json<Value>, ApiError> {
    let Json(spec) = body.map_err(|e| ApiError(StatusCode::BAD_REQUEST, e.body_text()))?;
    Ok(Json(s.do_run(spec).await?))
}

#[derive(Deserialize)]
struct RankQuery {
    limit: Option<usize>,
}

async fn api_rankings(State(s): State<AppState>, Query(q): Query<RankQuery>) -> Result<Json<Value>, ApiError> {
    let limit = q.limit.unwrap_or(10).clamp(1, 200);
    Ok(Json(s.query(Box::new(move |sim| Ok(adapter::rankings(sim, limit)))).await?))
}

async fn api_stats(State(s): State<AppState>) -> Result<Json<Value>, ApiError> {
    Ok(Json(s.query(Box::new(|sim| Ok(adapter::stats(sim)))).await?))
}

async fn api_resident(State(s): State<AppState>, axum::extract::Path(id): axum::extract::Path<u32>) -> Result<Json<Value>, ApiError> {
    Ok(Json(s.query(Box::new(move |sim| adapter::dossier(sim, id).map_err(|e| (StatusCode::NOT_FOUND, e)))).await?))
}

#[derive(Deserialize)]
struct StudyModel {
    enabled: bool,
}
async fn api_study_model(State(s): State<AppState>, UrlPath(id): UrlPath<u32>, Json(turn): Json<StudyModel>) -> Result<Json<Value>, ApiError> {
    if s.running.load(Ordering::SeqCst) {
        return Err(ApiError(StatusCode::CONFLICT, "Дождитесь окончания расчёта".into()));
    }
    Ok(Json(s.query(Box::new(move |sim| {
        sim.set_study_model(id, turn.enabled).map_err(|e| (StatusCode::BAD_REQUEST, e.to_string()))?;
        adapter::dossier(sim,id).map_err(|e|(StatusCode::NOT_FOUND,e))
    })).await?))
}

#[derive(Deserialize)]
struct PlayerTurn {
    choice: Option<aiworld_core::life::Choice>,
}
async fn api_turn(State(s): State<AppState>, UrlPath(id): UrlPath<u32>, Json(turn): Json<PlayerTurn>) -> Result<Json<Value>, ApiError> {
    if s.running.load(Ordering::SeqCst) {
        return Err(ApiError(StatusCode::CONFLICT, "Дождитесь окончания расчёта".into()));
    }
    Ok(Json(s.query(Box::new(move |sim| {
        sim.set_turn(id, turn.choice).map_err(|e| (StatusCode::BAD_REQUEST, e.to_string()))?;
        adapter::dossier(sim,id).map_err(|e|(StatusCode::NOT_FOUND,e))
    })).await?))
}

/// God mode: `{"targets": [1,2] | "all", "ops": [{"op": "add_cash", "uah": 5000}, ...], "note": ""}`.
async fn api_god(State(s): State<AppState>, body: Result<Json<Value>, axum::extract::rejection::JsonRejection>) -> Result<Json<Value>, ApiError> {
    let Json(body) = body.map_err(|e| ApiError(StatusCode::BAD_REQUEST, e.body_text()))?;
    if s.running.load(Ordering::SeqCst) {
        return Err(ApiError(StatusCode::CONFLICT, "a run is in progress; try again when it finishes".into()));
    }
    let before = s.db(events_db::last_seq).await?;
    let out = s.query(Box::new(move |sim| adapter::god(sim, &body).map_err(|e| (StatusCode::BAD_REQUEST, e)))).await?;
    let (evs, last) = s.db(move |db| events_db::events_after(db, before, WS_CHUNK)).await?;
    if !evs.is_empty() {
        s.publish(json!({"type": "events", "events": evs, "last_seq": last}));
    }
    let world = s.snapshot().await?;
    s.publish(json!({"type": "state", "world": world}));
    Ok(Json(out))
}

#[derive(Deserialize)]
struct NewsQuery {
    limit: Option<usize>,
    min: Option<u64>,
}

async fn api_news(State(s): State<AppState>, Query(q): Query<NewsQuery>) -> Result<Json<Value>, ApiError> {
    let (limit, min) = (q.limit.unwrap_or(60).clamp(1, 500), q.min.unwrap_or(1));
    let world_id = s.world_id.clone();
    Ok(Json(s.query(Box::new(move |sim| {
        let mut feed = adapter::news(sim, limit, min).map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e))?;
        feed["overview"] = overview::read(&sim.world, world_id.as_deref());
        Ok(feed)
    })).await?))
}

async fn decision_limit(State(s): State<AppState>, Json(body): Json<Value>) -> Result<Json<Value>, ApiError> {
    let limit=body["limit"].as_u64().filter(|n|*n<=10000000).ok_or_else(||ApiError(StatusCode::BAD_REQUEST,"Проверьте лимит".into()))?;
    Ok(Json(s.query(Box::new(move |sim|{
        sim.store.meta_set("decision_limit",&limit.to_string()).map_err(|e|(StatusCode::INTERNAL_SERVER_ERROR,e.to_string()))?;
        sim.decision_limit=limit;
        Ok(adapter::usage(sim))
    })).await?))
}

async fn api_usage(State(s): State<AppState>) -> Result<Json<Value>, ApiError> {
    Ok(Json(s.query(Box::new(|sim| Ok(adapter::usage(sim)))).await?))
}

async fn api_exchange(State(s): State<AppState>) -> Result<Json<Value>, ApiError> {
    Ok(Json(s.query(Box::new(|sim| adapter::exchange(sim).map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e)))).await?))
}

async fn api_company(State(s): State<AppState>, axum::extract::Path(id): axum::extract::Path<u32>) -> Result<Json<Value>, ApiError> {
    Ok(Json(s.query(Box::new(move |sim| adapter::company(sim, id).map_err(|e| (StatusCode::NOT_FOUND, e)))).await?))
}

async fn api_company_pilot(State(s): State<AppState>, UrlPath(id): UrlPath<u32>, Json(req): Json<adapter::PilotRequest>) -> Result<Json<Value>, ApiError> {
    if s.is_running() {
        return Err(ApiError(StatusCode::CONFLICT, "Дождитесь окончания расчёта".into()));
    }
    if req.world_id != s.world_id {
        return Err(ApiError(StatusCode::BAD_REQUEST, "Открыт другой мир".into()));
    }
    Ok(Json(s.query(Box::new(move |sim| {
        adapter::apply_pilot(sim, id, req).map_err(|e| (StatusCode::BAD_REQUEST, e))
    })).await?))
}

/// Adds a person from real life (see `adapter::add_person`).
async fn api_add_person(State(s): State<AppState>, body: Result<Json<Value>, axum::extract::rejection::JsonRejection>) -> Result<Json<Value>, ApiError> {
    let Json(body) = body.map_err(|e| ApiError(StatusCode::BAD_REQUEST, e.body_text()))?;
    if s.running.load(Ordering::SeqCst) {
        return Err(ApiError(StatusCode::CONFLICT, "a run is in progress; try again when it finishes".into()));
    }
    let before = s.db(events_db::last_seq).await?;
    let out = s.query(Box::new(move |sim| adapter::add_person(sim, &body).map_err(|e| (StatusCode::BAD_REQUEST, e)))).await?;
    let (evs, last) = s.db(move |db| events_db::events_after(db, before, WS_CHUNK)).await?;
    if !evs.is_empty() {
        s.publish(json!({"type": "events", "events": evs, "last_seq": last}));
    }
    let world = s.snapshot().await?;
    s.publish(json!({"type": "state", "world": world}));
    Ok(Json(out))
}

// ---- photos of residents: files beside the world, one per person, shown wherever the person is shown ----

fn photos_dir(s: &AppState) -> PathBuf {
    s.paths.db.parent().map(|p| p.to_path_buf()).unwrap_or_else(|| PathBuf::from(".")).join("photos")
}

/// The picture formats accepted, recognised by their first bytes (not by what the sender claims).
fn photo_kind(b: &[u8]) -> Option<(&'static str, &'static str)> {
    if b.len() > 12 && b.starts_with(&[0xFF, 0xD8, 0xFF]) {
        Some(("jpg", "image/jpeg"))
    } else if b.starts_with(&[0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A]) {
        Some(("png", "image/png"))
    } else if b.len() > 12 && &b[0..4] == b"RIFF" && &b[8..12] == b"WEBP" {
        Some(("webp", "image/webp"))
    } else {
        None
    }
}

const PHOTO_EXTS: [(&str, &str); 3] = [("jpg", "image/jpeg"), ("png", "image/png"), ("webp", "image/webp")];

fn photo_path(dir: &std::path::Path, id: u32) -> Option<(PathBuf, &'static str)> {
    PHOTO_EXTS.iter().map(|(e, m)| (dir.join(format!("{id}.{e}")), *m)).find(|(p, _)| p.is_file())
}

/// `{"photos": {"<id>": <version>}}`: which residents have a photo and a number that changes when it does.
async fn api_photos(State(s): State<AppState>) -> Json<Value> {
    let dir = photos_dir(&s);
    let mut m = serde_json::Map::new();
    if let Ok(rd) = std::fs::read_dir(&dir) {
        for e in rd.flatten() {
            let path = e.path();
            let (Some(stem), Some(ext)) = (path.file_stem().and_then(|x| x.to_str()), path.extension().and_then(|x| x.to_str())) else { continue };
            if !PHOTO_EXTS.iter().any(|(x, _)| *x == ext) || stem.parse::<u32>().is_err() {
                continue;
            }
            let v = e.metadata().and_then(|md| md.modified()).ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_secs()).unwrap_or(0);
            m.insert(stem.to_string(), json!(v));
        }
    }
    Json(json!({"photos": m}))
}

async fn api_photo_get(State(s): State<AppState>, UrlPath(id): UrlPath<u32>) -> Response {
    let Some((path, mime)) = photo_path(&photos_dir(&s), id) else {
        return ApiError(StatusCode::NOT_FOUND, "no photo".into()).into_response();
    };
    match std::fs::read(&path) {
        Ok(bytes) => ([(header::CONTENT_TYPE, mime), (header::CACHE_CONTROL, "no-cache")], bytes).into_response(),
        Err(e) => internal(e).into_response(),
    }
}

async fn api_photo_put(State(s): State<AppState>, UrlPath(id): UrlPath<u32>, body: Bytes) -> Result<Json<Value>, ApiError> {
    if id == 0 || id > 10_000_000 {
        return Err(ApiError(StatusCode::BAD_REQUEST, "bad resident id".into()));
    }
    let Some((ext, _)) = photo_kind(&body) else {
        return Err(ApiError(StatusCode::UNSUPPORTED_MEDIA_TYPE, "a JPEG, PNG or WebP picture is needed".into()));
    };
    let dir = photos_dir(&s);
    std::fs::create_dir_all(&dir).map_err(internal)?;
    for (e, _) in PHOTO_EXTS {
        let _ = std::fs::remove_file(dir.join(format!("{id}.{e}")));
    }
    let tmp = dir.join(format!(".{id}.tmp"));
    std::fs::write(&tmp, &body).map_err(internal)?;
    std::fs::rename(&tmp, dir.join(format!("{id}.{ext}"))).map_err(internal)?;
    Ok(Json(json!({"ok": true, "id": id, "bytes": body.len()})))
}

async fn api_photo_delete(State(s): State<AppState>, UrlPath(id): UrlPath<u32>) -> Json<Value> {
    let dir = photos_dir(&s);
    let mut removed = false;
    for (e, _) in PHOTO_EXTS {
        removed |= std::fs::remove_file(dir.join(format!("{id}.{e}"))).is_ok();
    }
    Json(json!({"ok": true, "removed": removed}))
}

async fn api_not_found() -> ApiError {
    ApiError(StatusCode::NOT_FOUND, "no such API endpoint".into())
}

fn origin_allowed(origin: &str) -> bool {
    ["http://localhost", "http://127.0.0.1"].iter().any(|base| match origin.strip_prefix(base) {
        Some("") => true,
        Some(rest) => rest.strip_prefix(':').is_some_and(|p| !p.is_empty() && p.bytes().all(|b| b.is_ascii_digit())),
        None => false,
    })
}

async fn ws_handler(State(s): State<AppState>, headers: HeaderMap, ws: WebSocketUpgrade) -> Response {
    if let Some(o) = headers.get(header::ORIGIN)
        && !o.to_str().is_ok_and(origin_allowed)
    {
        return ApiError(StatusCode::FORBIDDEN, "origin not allowed".into()).into_response();
    }
    ws.on_upgrade(move |sock| ws_session(s, sock))
}

async fn ws_session(s: AppState, mut sock: WebSocket) {
    let mut bus = s.bus.subscribe();
    let (own_tx, mut own_rx) = mpsc::channel::<String>(16);
    let last = s.db(events_db::last_seq).await.unwrap_or(0);
    if sock.send(Message::Text(json!({"type": "hello", "last_seq": last}).to_string().into())).await.is_err() {
        return;
    }
    loop {
        tokio::select! {
            m = bus.recv() => match m {
                Ok(text) => {
                    if sock.send(Message::Text(text.as_str().into())).await.is_err() { return; }
                }
                Err(broadcast::error::RecvError::Lagged(n)) => {
                    let msg = json!({"type": "lagged", "missed": n}).to_string();
                    if sock.send(Message::Text(msg.into())).await.is_err() { return; }
                }
                Err(_) => return,
            },
            Some(text) = own_rx.recv() => {
                if sock.send(Message::Text(text.into())).await.is_err() { return; }
            }
            incoming = sock.recv() => match incoming {
                Some(Ok(Message::Text(t))) => {
                    let v: Value = match serde_json::from_str(t.as_str()) {
                        Ok(v) => v,
                        Err(e) => { let _ = own_tx.send(json!({"type": "error", "error": format!("bad json: {e}")}).to_string()).await; continue; }
                    };
                    if v.get("type").and_then(Value::as_str) == Some("run") {
                        match serde_json::from_value::<RunSpec>(v) {
                            Ok(spec) => {
                                let s2 = s.clone();
                                let tx = own_tx.clone();
                                tokio::spawn(async move {
                                    if let Err(ApiError(_, msg)) = s2.do_run(spec).await {
                                        let _ = tx.send(json!({"type": "error", "error": msg}).to_string()).await;
                                    }
                                });
                            }
                            Err(e) => { let _ = own_tx.send(json!({"type": "error", "error": e.to_string()}).to_string()).await; }
                        }
                    } else {
                        let _ = own_tx.send(json!({"type": "error", "error": "unknown message type"}).to_string()).await;
                    }
                }
                Some(Ok(Message::Close(_))) | None | Some(Err(_)) => return,
                Some(Ok(_)) => {}
            },
        }
    }
}

pub fn build_app(cfg: &Config) -> anyhow::Result<Router> {
    Ok(build_app_with_state(cfg)?.0)
}

impl AppState {
    /// True while a run is in progress.
    pub fn is_running(&self) -> bool {
        self.running.load(Ordering::SeqCst)
    }

    /// Game date and event count of the world, for a host's status line.
    pub async fn status(&self) -> Result<Value, ApiError> {
        // The simulation thread is busy for the whole run and answers nothing meanwhile.
        if self.is_running() {
            let head = self.db(events_db::last_seq).await?;
            return Ok(json!({"running": true, "events": head, "date": Value::Null, "residents": Value::Null}));
        }
        let (r, rx) = oneshot::channel();
        self.tx.send(Cmd::Snapshot(r)).map_err(|_| internal("simulation thread is gone"))?;
        let w = rx.await.map_err(|_| internal("simulation thread is gone"))?;
        let head = self.db(events_db::last_seq).await?;
        Ok(json!({"date": w["date"], "residents": w["residents"].as_array().map(|a| a.len()).unwrap_or(0), "events": head, "running": self.is_running()}))
    }
}

/// The same router, plus a handle for driving runs from the host program.
pub fn build_app_with_state(cfg: &Config) -> anyhow::Result<(Router, AppState)> {
    build_app_with_world_id(cfg, None)
}

/// Optional stable, host-owned save ID. The snapshot never exposes the filesystem path.
pub fn build_app_with_world_id(cfg: &Config, id: Option<String>) -> anyhow::Result<(Router, AppState)> {
    let state = AppState::new(cfg, id)?;
    let handle = state.clone();
    let cors = CorsLayer::new()
        .allow_origin(AllowOrigin::predicate(|o: &HeaderValue, _| o.to_str().is_ok_and(origin_allowed)))
        .allow_methods([axum::http::Method::GET, axum::http::Method::POST, axum::http::Method::PUT, axum::http::Method::DELETE, axum::http::Method::OPTIONS])
        .allow_headers([header::CONTENT_TYPE]);
    let consent_routes = Router::new()
        .route("/consent", get(consent167::screen))
        .route("/api/consent167/state", get(consent167::state))
        .route("/api/consent167/open", get(consent167::open))
        .route("/api/consent167/write", post(consent167::write).layer(DefaultBodyLimit::max(8192)))
        .layer(axum::middleware::from_fn(consent167::no_store));
    let mut app = Router::new().merge(consent_routes)
        .route("/api/world", get(api_world))
        .route("/api/events", get(api_events))
        .route("/api/run", post(api_run))
        .route("/api/rankings", get(api_rankings))
        .route("/api/stats", get(api_stats))
        .route("/api/resident/{id}", get(api_resident))
        .route("/api/resident/{id}/turn", post(api_turn))
        .route("/api/resident/{id}/study-model", post(api_study_model))
        .route("/api/god", post(api_god))
        .route("/api/people", post(api_add_person))
        .route("/api/news", get(api_news))
        .route("/api/exchange", get(api_exchange))
        .route("/api/usage", get(api_usage).post(decision_limit))
        .route("/api/company/{id}", get(api_company))
        .route("/api/company/{id}/pilot", post(api_company_pilot))
        .route("/api/photos", get(api_photos))
        .route("/api/photo/{id}", get(api_photo_get).put(api_photo_put).delete(api_photo_delete).layer(DefaultBodyLimit::max(PHOTO_MAX_BYTES)))
        .route("/api/{*rest}", any(api_not_found))
        .route("/ws", get(ws_handler))
        .with_state(state);
    if let Some(dir) = &cfg.static_dir {
        if dir.is_dir() {
            app = app.fallback_service(ServeDir::new(dir));
        } else {
            tracing::warn!("static dir {} does not exist, not serving files", dir.display());
        }
    }
    Ok((app.layer(cors), handle))
}

/// Serves until the listener's task is dropped. The listener should be bound to 127.0.0.1.
pub async fn serve(cfg: Config, listener: tokio::net::TcpListener) -> anyhow::Result<()> {
    let app = build_app(&cfg)?;
    axum::serve(listener, app).await?;
    Ok(())
}
