//! Pre-game roster for a single desktop save.
use crate::{
    app::{App, read_meta, write_meta},
    settings,
};
use aiworld_core::{casting::CastBrief, llm, pack::Pack, sim::Sim, studio::Founder};
use aiworld_server::{ApiError, AppState};
use axum::{
    Json,
    extract::{Path, State},
    http::StatusCode,
};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, fs, sync::Arc};
type Reply = Result<Json<Value>, ApiError>;
type Error = (StatusCode, String);
fn conflict() -> ApiError {
    ApiError(
        StatusCode::CONFLICT,
        "Откройте нужный мир в меню заново".into(),
    )
}
fn active(app: &App, id: &str) -> Result<AppState, ApiError> {
    app.touch();
    app.current_state()
        .filter(|c| c.0 == id)
        .map(|c| c.2)
        .ok_or_else(conflict)
}
fn editing(sim: &Sim) -> bool {
    sim.store.meta_get("studio").ok().flatten().as_deref() == Some("pending")
}
pub async fn pending(state: &AppState) -> bool {
    if state.is_running() {
        return false;
    }
    state
        .query(Box::new(|sim| Ok(json!(editing(sim)))))
        .await
        .ok()
        == Some(Value::Bool(true))
}
fn model(app: &App) -> Option<llm::ProviderConfig> {
    let s = app.settings.read().ok()?;
    if s.mode != "models" {
        return None;
    }
    settings::effective(&app.providers(), &s)
        .ok()?
        .into_iter()
        .next()
}
#[derive(Deserialize)]
pub struct Prepare {
    offline: bool,
}
pub async fn prepare(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(req): Json<Prepare>,
) -> Reply {
    let state = active(&app, &id)?;
    let editor = model(&app).map(|c| c.name);
    let writer = !app.settings.read().unwrap().sandbase_key.is_empty();
    let name = read_meta(&app.world_dir(&id)).ok_or_else(conflict)?.name;
    state
        .query(Box::new(move |sim| {
            let mut draft = prepare_cast(sim, req.offline, editor, name)?;
            draft["sandbase_ready"] = json!(writer);
            Ok(draft)
        }))
        .await
        .map(Json)
}
fn prepare_cast(
    sim: &mut Sim,
    offline: bool,
    editor: Option<String>,
    name: String,
) -> Result<Value, Error> {
    if !editing(sim) || !sim.studio_open() {
        return Err((StatusCode::CONFLICT, "Подготовка мира уже завершена".into()));
    }
    let rules = offline || editor.is_none();
    sim.cast_batch(
        CastBrief::Realistic,
        (!rules).then_some(1),
        rules,
        |_, _, _| {},
    )
    .map_err(|_| {
        (
            StatusCode::BAD_GATEWAY,
            "Не удалось получить портрет. Уже созданные жители сохранены.".into(),
        )
    })?;
    let w = &sim.world;
    let remaining = w
        .residents
        .values()
        .filter(|r| r.portrait.is_none())
        .count();
    if remaining > 0 {
        return Ok(json!({"remaining":remaining,"total":w.residents.len()}));
    }
    let people: Vec<_> = w
        .residents
        .values()
        .map(|r| Founder::from_resident(r, w.now))
        .collect();
    let jobs: BTreeMap<_, _> = sim
        .pack
        .professions
        .iter()
        .map(|p| (&p.id, &p.title))
        .collect();
    Ok(
        json!({"industries":sim.pack.archetypes.iter().map(|a|json!({"id":a.id,"title":a.title,"min":a.min_capital_uah})).collect::<Vec<_>>(),"people":people,"template":sim.blank_founder(),"revision":format!("{:016x}",w.digest()),"jobs":jobs,"editor":editor,"name":name,"cities":sim.studio_districts(),"date":w.now.date_string()}),
    )
}
#[derive(Deserialize)]
pub struct Start {
    #[serde(default)]
    scenario: aiworld_core::studio::Scenario,
    people: Vec<Founder>,
    revision: String,
    photos: BTreeMap<u32, String>,
}
pub async fn start(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(req): Json<Start>,
) -> Reply {
    let _lock = app.switch.lock().await;
    let state = active(&app, &id)?;
    let dir = app.world_dir(&id);
    let count = req.people.len() as u32;
    let dest = dir.join("photos");
    state
        .query(Box::new(move |sim| {
            commit(sim, req, &dest).map_err(|e| (StatusCode::BAD_REQUEST, e.to_string()))
        }))
        .await?;
    if let Some(mut meta) = read_meta(&dir) {
        meta.residents = count;
        if let Err(e) = write_meta(&dir, &meta) {
            app.log(&format!("studio metadata: {e}"));
        }
    }
    Ok(Json(json!({"ok":true})))
}
fn commit(sim: &mut Sim, req: Start, dest: &std::path::Path) -> anyhow::Result<Value> {
    anyhow::ensure!(editing(sim), "Состав уже утверждён");
    // Only brand new worlds enter the studio. The viewer reads these files via /api/photo.
    let mut written = Vec::new();
    let result = (|| -> anyhow::Result<()> {
        for (id, url) in req.photos {
            anyhow::ensure!(
                req.people.iter().any(|p| p.id == id) && url.len() < 150000,
                "Проверьте фото"
            );
            let bytes = STANDARD.decode(
                url.strip_prefix("data:image/jpeg;base64,")
                    .ok_or_else(|| anyhow::anyhow!("Ожидается JPEG"))?,
            )?;
            anyhow::ensure!(bytes.starts_with(&[255, 216, 255]), "Неверный формат фото");
            fs::create_dir_all(dest)?;
            let path = dest.join(format!("{id}.jpg"));
            let mut f = fs::File::create_new(&path)?;
            written.push(path);
            std::io::Write::write_all(&mut f, &bytes)?;
        }
        sim.start_scenario(req.people, &req.revision, req.scenario)
    })();
    if let Err(e) = result {
        for path in written {
            let _ = fs::remove_file(path);
        }
        return Err(e);
    }
    Ok(Value::Null)
}
// Deliberately independent of Chat: no person, history, scene, image or model parameters.
pub async fn draft_text(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    body: Result<Json<crate::sandbase::Brief>, axum::extract::rejection::JsonRejection>,
) -> Reply {
    let state = active(&app, &id)?;
    if !pending(&state).await {
        return Err(conflict());
    }
    let Json(brief) = body.map_err(|_| {
        ApiError(StatusCode::BAD_REQUEST, "Проверьте задание для SandBase".into())
    })?;
    crate::sandbase::send(&app, Some(brief)).await
}

#[derive(Deserialize)]
pub struct Chat {
    #[serde(default)]
    scene: Option<Value>,
    #[serde(default)]
    image_model: Option<String>,
    person: Founder,
    history: Vec<Value>,
    message: String,
}
pub async fn chat(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(req): Json<Chat>,
) -> Reply {
    let state = active(&app, &id)?;
    if !pending(&state).await {
        return Err(conflict());
    }
    let cfg = model(&app).ok_or_else(|| {
        ApiError(
            StatusCode::BAD_REQUEST,
            "Подключите модель в настройках".into(),
        )
    })?;
    let dir = app.world_dir(&id).join("pack");
    tokio::task::spawn_blocking(move || ask_editor(dir, cfg, req))
        .await
        .map_err(|_| conflict())?
        .map(Json)
        .map_err(|_| {
            ApiError(
                StatusCode::BAD_GATEWAY,
                "Нет ответа. Проверьте выбранную модель и ключ в настройках.".into(),
            )
        })
}
fn ask_editor(
    dir: std::path::PathBuf,
    cfg: llm::ProviderConfig,
    req: Chat,
) -> anyhow::Result<Value> {
    if let Some(model) = req.image_model {
        let mut response=ureq::Agent::config_builder().timeout_global(Some(std::time::Duration::from_secs(120))).build().new_agent()
           .post(format!("{}/images/generations",cfg.base_url.trim_end_matches('/')))
           .header("Authorization",format!("Bearer {}",llm::api_key(&cfg.api_key_env)))
           .header("Content-Type","application/json")
           .send(json!({"model":model,"prompt":format!("Painted portrait, fully dressed, head and shoulders, no lettering. Age {}, {:?}, {}",req.person.age,req.person.sex,serde_json::to_string(&req.person.portrait.appearance)?),"size":"1024x1024","n":1}).to_string().as_str())?;
        let result: Value = serde_json::from_str(
            &response
                .body_mut()
                .with_config()
                .limit(20000000)
                .read_to_string()?,
        )?;
        return Ok(
            json!({"image":result["data"][0]["b64_json"].as_str().ok_or_else(||anyhow::anyhow!("image"))?}),
        );
    }
    let pack = Pack::load(&dir)?;
    let client = llm::OpenAiCompat::new(cfg, &llm::WorldMenu::from_pack(&pack), None)?;
    let jobs: Vec<_> = pack.professions.iter().map(|p| &p.id).collect();
    let cities: Vec<_> = pack
        .migration
        .cities
        .iter()
        .map(|c| (&c.id, &c.districts))
        .collect();
    client.edit_character(&json!({"scene":req.scene,"date":pack.start.date_string(),"jobs":jobs,"cities":cities,"person":req.person,"history":req.history,"message":req.message}))
}
