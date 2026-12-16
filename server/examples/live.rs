//! Optional local R6 controller, one synthetic copy with one writer.
//! Serve no files from disk, never forward anything to external platforms.
use aiworld_core::{
    live::{Intent, Scope},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use axum::{
    Json, Router,
    extract::{DefaultBodyLimit, State},
    http::{HeaderMap, StatusCode},
    response::Html,
    routing::{get, post},
};
use clap::Parser;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    path::PathBuf,
    sync::{Arc, Mutex},
};

#[derive(Parser)]
struct Options {
    /// Exclusive, disposable world copy. Never open a personal save.
    #[arg(long)]
    db: PathBuf,
    /// Create a new 24-person world from this seed. Omit to resume it.
    #[arg(long)]
    new: Option<u64>,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long, default_value_t = 0)]
    port: u16,
}

struct Controller {
    sim: Option<Sim>,
    scope: Scope,
    host: String,
    epoch: String,
}
type Shared = Arc<Mutex<Controller>>;

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
enum Request {
    View {
        actor: Option<u32>,
        before: Option<i64>,
    },
    Submit {
        epoch: String,
        intent: Intent,
    },
    Advance {
        epoch: String,
        world_id: String,
        revision: i64,
        at: i64,
        minutes: u16,
    },
}

fn execute(c: &mut Controller, req: Request) -> Result<Value> {
    let scope = &c.scope;
    let sim = c
        .sim
        .as_mut()
        .ok_or_else(|| anyhow::anyhow!("Reopen the world"))?;
    let w = &sim.world;
    let t = w.now;
    let stale = json!({"accepted":false,"reason":"stale"});
    match req {
        Request::View { before, actor } => {
            let actors: Vec<_> = w
                .residents
                .values()
                .filter(|p| w.live_participant(p.id, t))
                .take(100)
                .map(|p| json!({"id":p.id,"name":p.name}))
                .collect();
            let program = w
                .live_program(scope, before)
                .map_err(|_| anyhow::anyhow!("Wrong world"))?;
            let connection = actor
                .or_else(|| actors.first()?.get("id")?.as_u64().map(|i| i as u32))
                .and_then(|id| w.live_connection(scope, id));
            Ok(
                json!({"actors":actors,"scope":scope,"epoch":c.epoch,"program":program,"connection":connection}),
            )
        }
        Request::Submit { epoch, intent } => {
            if epoch != c.epoch {
                return Ok(stale);
            }
            Ok(serde_json::to_value(sim.live_submit(scope, intent)?)?)
        }
        Request::Advance {
            epoch,
            world_id,
            revision,
            at,
            minutes,
        } => {
            if epoch != c.epoch
                || world_id != scope.world_id
                || revision != w.live.revision()
                || t.0 != at
                || !(1..=1440).contains(&minutes)
                || t.0 + i64::from(minutes) > aiworld_core::time::SimTime::from_ymd(9999, 12, 31).0
            {
                return Ok(stale);
            }
            sim.run_until(t.plus_minutes(i64::from(minutes)))?;
            Ok(json!({"accepted":true,"reason":"advanced"}))
        }
    }
}

async fn api(
    State(state): State<Shared>,
    headers: HeaderMap,
    Json(req): Json<Request>,
) -> Result<Json<Value>, StatusCode> {
    let mut c = state.lock().map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    if headers.get("host").and_then(|x| x.to_str().ok()) != Some(c.host.as_str())
        || headers.get("origin").and_then(|x| x.to_str().ok())
            != Some(&format!("http://{}", c.host))
    {
        return Err(StatusCode::FORBIDDEN);
    }
    execute(&mut c, req).map(Json).map_err(|err| {
        eprintln!("Закройте процесс и откройте копию заново: {err:#}");
        c.sim = None;
        StatusCode::SERVICE_UNAVAILABLE
    })
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<()> {
    let opt = Options::parse();
    let pack = Pack::load(&opt.pack)?;
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let sim = if let Some(seed) = opt.new {
        let mut s = Sim::create(&opt.db, pack, seed, 24, brain)?;
        s.run_until(s.world.now.plus_minutes(1200))?;
        s
    } else {
        Sim::open_saved(&opt.db, pack, brain)?
    };
    ensure!(
        sim.world.residents.values().all(|p| !p.real)
            && sim.store.meta_get("studio")?.as_deref() != Some("pending"),
        "Только запущенная вымышленная копия"
    );
    // Unpredictable local binding survives reload. A new host incarnation
    // also invalidates stale tabs even if opened on the same port.
    let nonce = || -> Result<String> {
        Ok(rusqlite::Connection::open_in_memory()?.query_row(
            "SELECT lower(hex(randomblob(16)))",
            [],
            |r| r.get(0),
        )?)
    };
    let world_id = if let Some(id) = sim.store.meta_get("live_world")? {
        id
    } else {
        let id = nonce()?;
        ensure!(
            sim.world
                .live_program(
                    &Scope {
                        world_id: id.clone(),
                        app_id: 106
                    },
                    None
                )
                .is_ok(),
            "Неизвестная привязка мира"
        );
        sim.store.meta_set("live_world", &id)?;
        id
    };
    let scope = Scope {
        world_id,
        app_id: 106,
    };
    ensure!(
        sim.world.live_program(&scope, None).is_ok(),
        "Другая площадка"
    );
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", opt.port)).await?;
    let host = listener.local_addr()?.to_string();
    println!("http://{host}/");
    let state = Arc::new(Mutex::new(Controller {
        sim: Some(sim),
        scope,
        host,
        epoch: nonce()?,
    }));
    let app=Router::new()
        .route("/",get(||async{(
            [("Content-Security-Policy","default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"),("Cache-Control","no-store")],
            Html(include_str!("../../viewer/app/twitch/index.html"))
        )}))
        .route("/live.js",get(||async{([("Content-Type","text/javascript; charset=utf-8")],include_str!("../../viewer/app/twitch/live.js"))}))
        .route("/live.css",get(||async{([("Content-Type","text/css; charset=utf-8")],include_str!("../../viewer/app/twitch/live.css"))}))
        .route("/control",post(api)).layer(DefaultBodyLimit::max(8192)).with_state(state);
    axum::serve(listener, app).await?;
    Ok(())
}
