//! Optional, local-only R6 Studio proposal. No database writes and no provider routing.
use super::{App, Json, Path, Reply, State, active, conflict, fresh_revision, read_meta};
use aiworld_server::ApiError;
use axum::http::StatusCode;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    env,
    io::Write,
    path::PathBuf,
    process::{Command, Stdio},
    sync::Arc,
};
use tokio::sync::Semaphore;

static SLOT: Semaphore = Semaphore::const_new(1);
const WORKER: &str = "lab/world-v6/62-author/worker.py";

fn runtime(app: &App) -> Option<PathBuf> {
    let python = PathBuf::from(env::var_os("AIWORLD_LOCAL_AUTHOR")?);
    let s = app.settings.read().ok()?;
    (s.mode == "mock"
        && !s.check_updates
        && python.is_absolute()
        && python.is_file()
        && app.root.join(WORKER).is_file())
    .then_some(python)
}

pub(super) fn available(app: &App, id: &str) -> Option<Value> {
    runtime(app)?;
    let parent = read_meta(&app.world_dir(id))?.parent;
    Some(json!({"copy": parent.is_some_and(|p| !p.is_empty() && p != id)}))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    revision: String,
    mode: String,
    description: String,
    #[serde(default)]
    edit: String,
}

fn offline_error() -> ApiError {
    ApiError(
        StatusCode::SERVICE_UNAVAILABLE,
        "Локальный автор недоступен. Проверьте автономный режим и файлы. Замены не было.".into(),
    )
}

pub async fn propose(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
    Json(req): Json<Request>,
) -> Reply {
    let state = active(&app, &id)?;
    let python = runtime(&app).ok_or_else(offline_error)?;
    if !available(&app, &id).is_some_and(|m| m["copy"] == true) {
        return Err(conflict());
    }
    if !matches!(req.mode.as_str(), "model" | "rules")
        || req.description.chars().count() > 2200
        || req.edit.chars().count() > 140
    {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Проверьте режим и длину описания.".into(),
        ));
    }
    let revision = req.revision;
    let date = state
        .query(Box::new(move |sim| {
            fresh_revision(sim, Some(&revision), false)?;
            Ok(json!(sim.world.now.date_string()))
        }))
        .await?;
    let permit = SLOT.try_acquire().map_err(|_| {
        ApiError(
            StatusCode::TOO_MANY_REQUESTS,
            "Ещё выполняется локальный шаг. Дождитесь завершения.".into(),
        )
    })?;
    // Launch configuration comes only from the owner's process, never from HTTP.
    let mut cmd = Command::new(python);
    cmd.args(["-I", "-S", "-B"])
        .arg(app.root.join(WORKER))
        .env_clear()
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    for key in [
        "PATH",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "AIWORLD_AUTHOR_EXE",
        "AIWORLD_AUTHOR_GGUF",
    ] {
        if let Some(value) = env::var_os(key) {
            cmd.env(key, value);
        }
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let data = json!({"description":req.description,"mode":req.mode,"date":date,"edit":req.edit});
    let mut worker = cmd.spawn().map_err(|_| offline_error())?;
    let mut control = worker.stdin.take().ok_or_else(offline_error)?;
    // Closing this pipe on cancellation tells the worker not to issue another
    // inference call. Keep the permit until the running process actually exits.
    let wait = tokio::task::spawn_blocking(move || {
        let _permit = permit;
        worker.wait_with_output()
    });
    writeln!(control, "{data}").map_err(|_| offline_error())?;
    let output = wait
        .await
        .map_err(|_| offline_error())?
        .map_err(|_| offline_error())?;
    drop(control);
    if !output.status.success() || output.stdout.len() > 65536 {
        return Err(offline_error());
    }
    let suggestion: Value = serde_json::from_slice(&output.stdout).map_err(|_| offline_error())?;
    if let Some(error) = suggestion["error"].as_str() {
        return Err(ApiError(StatusCode::UNPROCESSABLE_ENTITY, error.to_owned()));
    }
    active(&app, &id)?;
    runtime(&app).ok_or_else(offline_error)?;
    Ok(Json(suggestion))
}
