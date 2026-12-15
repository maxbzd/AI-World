//! Pre-game roster for a single desktop save.
mod models;
use crate::studio_model;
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
    #[serde(default)]
    admit: bool,
}
pub async fn prepare(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(req): Json<Prepare>,
) -> Reply {
    let state = active(&app, &id)?;
    if state.is_running() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Дождитесь окончания хода мира".into(),
        ));
    }
    let editor = model(&app).map(|c| c.name);
    let editors = models::list(&app);
    let (writer, voice) = {
        let s = app.settings.read().map_err(|_| conflict())?;
        (
            !req.admit && !s.sandbase_key.is_empty(),
            !s.deepgram_key.is_empty(),
        )
    };
    let name = read_meta(&app.world_dir(&id)).ok_or_else(conflict)?.name;
    state
        .query(Box::new(move |sim| {
            let mut draft = prepare_cast(sim, req, editor, name)?;
            draft["sandbase_ready"] = json!(writer);
            draft["deepgram_ready"] = json!(voice);
            draft["editors"] = editors;
            Ok(draft)
        }))
        .await
        .map(Json)
}
fn prepare_cast(
    sim: &mut Sim,
    req: Prepare,
    editor: Option<String>,
    name: String,
) -> Result<Value, Error> {
    if req.admit == sim.studio_open() || (req.admit && editing(sim)) {
        return Err((StatusCode::CONFLICT, "Подготовка мира уже завершена".into()));
    }
    let rules = req.offline || editor.is_none();
    if !req.admit {
        sim.cast_batch(
            CastBrief::Realistic,
            Some(if rules { 100 } else { 1 }),
            rules,
            |_, _, _| {},
        )
        .map_err(|_| {
            (
                StatusCode::BAD_GATEWAY,
                "Не удалось получить портрет. Уже созданные жители сохранены.".into(),
            )
        })?;
    }
    let w = &sim.world;
    let remaining = w
        .residents
        .values()
        .filter(|r| r.portrait.is_none())
        .count();
    if !req.admit && remaining > 0 {
        return Ok(json!({"remaining":remaining,"total":w.residents.len()}));
    }
    let people: Vec<_> = if req.admit {
        vec![]
    } else {
        w.residents
            .values()
            .map(|r| Founder::from_resident(r, w.now))
            .collect()
    };
    let next_id = w
        .residents
        .last_key_value()
        .map_or(1, |(&id, _)| id.saturating_add(1));
    let jobs: BTreeMap<_, _> = sim
        .pack
        .professions
        .iter()
        .map(|p| (&p.id, &p.title))
        .collect();
    Ok(
        json!({"seed":w.seed,"industries":sim.pack.archetypes.iter().map(|a|json!({"id":a.id,"title":a.title,"min":a.min_capital_uah})).collect::<Vec<_>>(),"people":people,"template":sim.blank_founder(),"revision":format!("{:016x}",w.digest()),"jobs":jobs,"editor":editor,"name":name,"cities":sim.studio_districts(),"date":w.now.date_string(),"next_id":next_id,
          "max_people":if req.admit { aiworld_core::studio::MAX_ADMISSIONS } else { aiworld_core::studio::MAX_FOUNDERS },
          "fields":aiworld_core::life::SUBJECTS,"admit":req.admit}),
    )
}
#[derive(Deserialize)]
pub struct Start {
    #[serde(default)]
    admit: bool,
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
    if state.is_running() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Дождитесь окончания хода мира".into(),
        ));
    }
    let dest = dir.join("photos");
    let count = state
        .query(Box::new(move |sim| {
            commit(sim, req, &dest).map_err(|e| (StatusCode::BAD_REQUEST, e.to_string()))
        }))
        .await?;
    if let Some(mut meta) = read_meta(&dir) {
        if let Some(n) = count.as_u64() {
            meta.residents = n as u32;
        }
        if let Err(e) = write_meta(&dir, &meta) {
            app.log(&format!("studio metadata: {e}"));
        }
    }
    Ok(Json(json!({"ok":true})))
}
fn commit(sim: &mut Sim, req: Start, dest: &std::path::Path) -> anyhow::Result<Value> {
    anyhow::ensure!(editing(sim) != req.admit, "Режим редактора изменился");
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
        if req.admit {
            sim.admit_founders(req.people, &req.revision)
        } else {
            sim.start_scenario(req.people, &req.revision, req.scenario)
        }
    })();
    if let Err(e) = result {
        for path in written {
            let _ = fs::remove_file(path);
        }
        return Err(e);
    }
    Ok(json!(sim.world.residents.len()))
}

#[derive(Deserialize)]
pub struct ValidateScenario {
    #[serde(default)]
    generated: Vec<u32>,
    scenario: aiworld_core::studio::Scenario,
    people: Vec<Founder>,
    revision: String,
}

pub async fn validate_scenario(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(req): Json<ValidateScenario>,
) -> Reply {
    let state = active(&app, &id)?;
    state
        .query(Box::new(move |sim| {
            if req.generated.len() > 5 {
                return Err((
                    StatusCode::BAD_REQUEST,
                    "Попросите режиссёра добавить не больше пяти героев за раз".into(),
                ));
            }
            for id in req.generated {
                let p = req
                    .people
                    .iter()
                    .find(|p| p.id == id)
                    .ok_or_else(|| (StatusCode::BAD_REQUEST, "Нет нового героя".into()))?;
                studio_model::complete(p).map_err(proposal_error)?;
            }
            sim.studio_validate(req.people, &req.revision, req.scenario)
                .map_err(|e| (StatusCode::BAD_REQUEST, e.to_string()))?;
            Ok(json!({"ok":true}))
        }))
        .await
        .map(Json)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Recording {
    revision: String,
    admit: bool,
    language: crate::dictation::Language,
}

pub async fn dictation(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    axum::extract::Query(req): axum::extract::Query<Recording>,
    headers: axum::http::HeaderMap,
    audio: axum::body::Bytes,
) -> Reply {
    if headers
        .get("X-Studio-Consent")
        .and_then(|h| h.to_str().ok())
        != Some("deepgram")
    {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Подтвердите отправку записи в Deepgram.".into(),
        ));
    }
    let format = headers
        .get("Content-Type")
        .and_then(|h| h.to_str().ok())
        .unwrap_or("")
        .to_owned();
    let check = || {
        let revision = req.revision.clone();
        let admit = req.admit;
        Box::new(move |sim: &mut Sim| {
            fresh_revision(sim, Some(&revision), admit)?;
            Ok(Value::Null)
        })
    };
    let state = active(&app, &id)?;
    if state.is_running() {
        return Err(conflict());
    }
    state.query(check()).await?;
    let key = app
        .settings
        .read()
        .map_err(|_| conflict())?
        .deepgram_key
        .clone();
    let text = tokio::task::spawn_blocking(move || {
        crate::dictation::transcribe(key, req.language, format, audio)
    })
    .await
    .map_err(|_| conflict())??;
    let current = active(&app, &id)?;
    if current.is_running() {
        return Err(conflict());
    }
    current.query(check()).await?;
    Ok(Json(json!({"transcript":text})))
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
        ApiError(
            StatusCode::BAD_REQUEST,
            "Проверьте задание для SandBase".into(),
        )
    })?;
    crate::sandbase::send(&app, Some(brief)).await
}

#[derive(Deserialize)]
pub struct Chat {
    #[serde(default)]
    model_id: Option<String>,
    #[serde(default)]
    verified_draft: bool,
    #[serde(default)]
    confirm_cost: bool,
    #[serde(default)]
    revision: Option<String>,
    #[serde(default)]
    admit: bool,
    #[serde(default)]
    scope: Option<String>,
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
    if state.is_running() || pending(&state).await == req.admit {
        return Err(conflict());
    }
    if (req.image_model.is_none() && req.message.trim().is_empty())
        || req.message.len() > 24_000
        || req.history.len() > 24
        || serde_json::to_vec(&req.history).is_ok_and(|v| v.len() > 96_000)
    {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Пустой или слишком длинный запрос редактора".into(),
        ));
    }
    let dir = app.world_dir(&id).join("pack");
    let admit = req.admit;
    let special =
        req.image_model.is_some() || req.scene.as_ref().is_some_and(|s| s["director"] == true);
    if special {
        // Separate Studio Next tools: neither uses a manual editor selection.
        if req.model_id.is_some() || req.verified_draft {
            return Err(conflict());
        }
        let cfg = model(&app).ok_or_else(|| {
            ApiError(
                StatusCode::BAD_REQUEST,
                "Подключите модель в настройках".into(),
            )
        })?;
        let proposed = tokio::task::spawn_blocking(move || ask_special(dir, cfg, req))
            .await
            .map_err(|_| conflict())?
            .map_err(model_failure)?;
        let current = active(&app, &id)?;
        if current.is_running() || pending(&current).await == admit {
            return Err(conflict());
        }
        return Ok(Json(proposed));
    }
    if (req.model_id.is_some() || req.verified_draft) && req.revision.is_none() {
        return Err(conflict());
    }
    let revision = req.revision.clone();
    let before = revision.clone();
    state
        .query(Box::new(move |sim| {
            fresh_revision(sim, before.as_deref(), admit)?;
            Ok(Value::Null)
        }))
        .await?;
    let person = req.person.clone();
    let scope = req.scope.clone();
    let locks: Vec<String> = req
        .scene
        .as_ref()
        .and_then(|s| s.get("locks"))
        .map(|x| serde_json::from_value(x.clone()))
        .transpose()
        .map_err(|_| {
            ApiError(
                StatusCode::BAD_REQUEST,
                "Некорректный список защищённых полей".into(),
            )
        })?
        .unwrap_or_default();
    let fixed = if req.verified_draft {
        studio_model::verified::literal_edit(&req.message, scope.as_deref()).map_err(|e| {
            let (code, reason) = proposal_error(e);
            ApiError(code, reason)
        })?
    } else {
        None
    };
    let (proposed, attempt) = if let Some(edit) = fixed {
        (
            edit,
            models::Attempt {
                model: "По описанию · локально".into(),
                calls: 0,
            },
        )
    } else {
        // A strictly local request never falls back to the first provider.
        if req.verified_draft && req.model_id.is_none() {
            return Err(conflict());
        }
        let cfg = models::select(&app, req.model_id.as_deref(), req.confirm_cost)?;
        tokio::task::spawn_blocking(move || {
            models::Attempt::run(cfg, &dir, |pack, client| ask_editor(pack, client, req))
        })
        .await
        .map_err(|_| conflict())??
    };
    let current = active(&app, &id)?;
    if current.is_running() {
        return Err(conflict());
    }
    current
        .query(Box::new(move |sim| {
            fresh_revision(sim, revision.as_deref(), admit).map_err(|e| attempt.error(e))?;
            let validated = studio_model::edit(sim, person, proposed, &locks, scope.as_deref())
                .map_err(|e| attempt.error(proposal_error(e)))?;
            Ok(attempt.result(validated))
        }))
        .await
        .map(Json)
}

fn fresh_revision(sim: &Sim, revision: Option<&str>, admit: bool) -> Result<(), Error> {
    if admit == sim.studio_open()
        || (admit && editing(sim))
        || revision.is_some_and(|r| r != format!("{:016x}", sim.world.digest()))
    {
        return Err((
            StatusCode::CONFLICT,
            "Версия мира изменилась. Откройте редактор заново.".into(),
        ));
    }
    Ok(())
}

fn proposal_error(e: anyhow::Error) -> Error {
    (
        StatusCode::UNPROCESSABLE_ENTITY,
        format!(
            "Черновик не изменён. {}",
            e.to_string().chars().take(280).collect::<String>()
        ),
    )
}
fn model_failure(_: anyhow::Error) -> ApiError {
    ApiError(
        StatusCode::BAD_GATEWAY,
        "Модель не вернула читаемый JSON. Попробуйте уточнить сообщение или выбрать другую модель."
            .into(),
    )
}

#[derive(Deserialize)]
pub struct CreateCharacter {
    #[serde(default)]
    model_id: Option<String>,
    #[serde(default)]
    verified_draft: bool,
    #[serde(default)]
    confirm_cost: bool,
    #[serde(default)]
    fill_missing: bool,
    revision: String,
    id: u32,
    #[serde(default)]
    message: String,
    #[serde(default)]
    admit: bool,
    #[serde(default)]
    random: Option<u32>,
    #[serde(default)]
    history: Vec<Value>,
}

pub async fn create_character(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(req): Json<CreateCharacter>,
) -> Reply {
    let state = active(&app, &id)?;
    let revision = req.revision;
    let admit = req.admit;
    let number = req.id;
    let random = req.random;
    if state.is_running() {
        return Err(conflict());
    }
    if random.is_none()
        && (req.message.trim().is_empty()
            || req.message.len() > 24_000
            || req.history.len() > 10
            || serde_json::to_vec(&req.history).is_ok_and(|v| v.len() > 32_000))
    {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Кратко опишите одного персонажа".into(),
        ));
    }
    let revision0 = revision.clone();
    let context = state.query(Box::new(move |sim| {
        fresh(sim, &revision0, admit, number)?;
        if let Some(seed) = random {
            if seed == 0 { return Err((StatusCode::BAD_REQUEST, "Неверный номер варианта".into())); }
            let mut p = sim.studio_random_founder(seed);
            p.id = number;
            p.validate(sim).map_err(proposal_error)?;
            return Ok(json!({"reply":"Новый герой по встроенным правилам","person":p}));
        }
        Ok(json!({
            "message": req.message, "history": req.history, "date": sim.world.now.date_string(),
            "jobs": sim.pack.professions.iter().map(|p| (&p.id,&p.title)).collect::<BTreeMap<_,_>>(),
            "cities": sim.studio_districts(), "fields": aiworld_core::life::SUBJECTS,
            "sample": studio_model::sample(sim)
        }))
    })).await?;
    if random.is_some() {
        return Ok(Json(context));
    }
    let cfg = models::select(&app, req.model_id.as_deref(), req.confirm_cost)?;
    let dir = app.world_dir(&id).join("pack");
    let facts = if req.verified_draft {
        if req.model_id.is_none() {
            return Err(conflict());
        }
        match studio_model::verified::Facts::parse(context["message"].as_str().unwrap_or(""))
            .and_then(|f| {
                f.check_menu(&context)?;
                Ok(f)
            }) {
            Ok(f) => Some(f),
            Err(e) => {
                return Ok(Json(
                    json!({"person":null,"reply":e.to_string(),"model":"Студия","calls":0}),
                ));
            }
        }
    } else {
        None
    };
    let author = facts.clone();
    let (proposal, attempt) = tokio::task::spawn_blocking(move || {
        models::Attempt::run(cfg, &dir, |_, client| {
            let mut proposal = if let Some(f) = &author {
                client.create_studio_character(&f.prompt(&context))?
            } else {
                client.create_studio_character(&context)?
            };
            if let Some(f) = &author {
                f.restore(&mut proposal, &context["sample"])
                    .map_err(studio_model::verified::dispute)?;
            }
            if req.fill_missing
                && let Some(paths) = studio_model::fill::missing(&proposal, &context["sample"])
            {
                let mut follow = context;
                follow["partial"] = proposal["person"].clone();
                follow["missing"] = json!(paths);
                let fill = client.fill_studio_character(&follow)?;
                return studio_model::fill::apply(proposal, &paths, fill);
            }
            Ok(proposal)
        })
    })
    .await
    .map_err(|_| conflict())??;
    let state = active(&app, &id)?;
    if state.is_running() {
        return Err(conflict());
    }
    state
        .query(Box::new(move |sim| {
            fresh(sim, &revision, admit, number).map_err(|e| attempt.error(e))?;
            let mut card = studio_model::creation(sim, proposal, number).map_err(|e| {
                let e = if facts.is_some() {
                    studio_model::verified::explain(e)
                } else {
                    e
                };
                attempt.error(proposal_error(e))
            })?;
            if let Some(f) = facts {
                f.annotate(&mut card);
            }
            Ok(attempt.result(card))
        }))
        .await
        .map(Json)
}

fn fresh(sim: &Sim, revision: &str, admit: bool, id: u32) -> Result<(), Error> {
    if admit == sim.studio_open()
        || (admit && editing(sim))
        || revision != format!("{:016x}", sim.world.digest())
        || id == 0
        || id >= 10_000_000
        || sim.world.residents.contains_key(&id)
    {
        return Err((
            StatusCode::CONFLICT,
            "Мир или номер нового жителя изменился. Обновите страницу.".into(),
        ));
    }
    Ok(())
}
fn ask_special(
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
    ask_editor(&pack, &client, req)
}
fn ask_editor(pack: &Pack, client: &llm::OpenAiCompat, req: Chat) -> anyhow::Result<Value> {
    let jobs: Vec<_> = pack.professions.iter().map(|p| &p.id).collect();
    let cities: Vec<_> = pack
        .migration
        .cities
        .iter()
        .map(|c| (&c.id, &c.districts))
        .collect();
    if req.verified_draft
        && let Some(path) = &req.scope
    {
        let card = serde_json::to_value(&req.person)?;
        let note = card.pointer(&format!("/{}", path.replace('.', "/")));
        return client.edit_studio_character(&json!({"scope":path, "message":req.message, "person":{"name":req.person.name,"current":note},"scene":{"locks":req.scene.as_ref().and_then(|s|s.get("locks"))}}), true);
    }
    client.edit_studio_character(&json!({"scene":req.scene,"date":pack.start.date_string(),"jobs":jobs,"cities":cities,"fields":aiworld_core::life::SUBJECTS,"scope":req.scope,"person":req.person,"history":req.history,"message":req.message}),req.model_id.is_some())
}
