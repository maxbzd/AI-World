//! The program's shared state: where things are, which world is open, the settings.

use crate::settings::{self, Settings};
use aiworld_server::{AppState, adapter};
use anyhow::{Context, Result, bail};
use axum::Router;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::time::{SystemTime, UNIX_EPOCH};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// Set by the build (CI) to the release number, e.g. `0.2.57`; a developer build says `dev`.
pub fn version() -> String {
    option_env!("AIWORLD_VERSION").unwrap_or(VERSION).to_string()
}
pub const REPO: &str = "maxbzd/ai-world";
pub const PACK_NAME: &str = "kyiv-2019";

pub fn now_unix() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

/// "2026-12-11 14:03:09" (UTC) for a unix time, without a date library.
pub fn stamp(unix: u64) -> String {
    let days = (unix / 86400) as i64;
    let rem = unix % 86400;
    // Civil date from days since 1970-01-01 (Howard Hinnant's algorithm).
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = if m <= 2 { y + 1 } else { y };
    format!("{y:04}-{m:02}-{d:02} {:02}:{:02}:{:02}", rem / 3600, rem % 3600 / 60, rem % 60)
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct WorldMeta {
    pub id: String,
    pub name: String,
    pub created: u64,
    pub seed: u64,
    pub residents: u32,
    #[serde(default)]
    pub version: String,
    /// Where it came from, for copies.
    #[serde(default)]
    pub parent: Option<String>,
    /// Unix time the world was last opened, to offer "continue" for the latest one.
    #[serde(default)]
    pub last_opened: u64,
}

#[derive(Clone)]
pub struct Current {
    /// One opening, not one save. A restored file can reuse every ID and event number.
    pub view: String,
    pub id: String,
    pub name: String,
    pub router: Router,
    pub state: AppState,
}

/// A long job running on its own thread (writing the characters of the residents).
#[derive(Clone, Debug, Serialize, Default)]
pub struct Job {
    pub kind: String,
    pub world: String,
    pub done: u32,
    pub total: u32,
    pub current: String,
    pub finished: bool,
    pub error: Option<String>,
    pub cancel: bool,
}

pub struct App {
    pub data: PathBuf,
    pub root: PathBuf,
    pub port: u16,
    pub portable: bool,
    pub session_settings: bool,
    pub settings: RwLock<Settings>,
    pub current: RwLock<Option<Current>>,
    /// Unix time of the last sign of life of a window.
    pub last_seen: AtomicU64,
    pub quit: AtomicBool,
    pub job: Mutex<Option<Job>>,
    pub update: Mutex<Option<(u64, Value)>>,
    /// Serialises opening/closing worlds.
    pub switch: tokio::sync::Mutex<()>,
}

impl App {
    pub fn pack_src(&self) -> PathBuf {
        self.root.join("data/world").join(PACK_NAME)
    }
    pub fn providers(&self) -> PathBuf {
        self.root.join("providers.toml")
    }
    pub fn viewer_dir(&self) -> PathBuf {
        self.root.join("viewer")
    }
    pub fn menu_dir(&self) -> PathBuf {
        let a = self.root.join("menu");
        if a.is_dir() { a } else { self.root.join("app/ui") }
    }
    pub fn worlds_dir(&self) -> PathBuf {
        self.data.join("worlds")
    }
    pub fn exports_dir(&self) -> PathBuf {
        self.data.join("exports")
    }
    pub fn logs_dir(&self) -> PathBuf {
        self.data.join("logs")
    }
    pub fn settings_path(&self) -> PathBuf {
        self.data.join("settings.json")
    }
    pub fn world_dir(&self, id: &str) -> PathBuf {
        self.worlds_dir().join(id)
    }
    pub fn world_db(&self, id: &str) -> PathBuf {
        self.world_dir(id).join("world.db")
    }
    pub fn touch(&self) {
        self.last_seen.store(now_unix(), Ordering::Relaxed);
    }

    pub fn log(&self, msg: &str) {
        use std::io::Write;
        let _ = std::fs::create_dir_all(self.logs_dir());
        let path = self.logs_dir().join("app.log");
        if std::fs::metadata(&path).map(|m| m.len() > 2_000_000).unwrap_or(false) {
            let _ = std::fs::rename(&path, self.logs_dir().join("app.old.log"));
        }
        if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
            let _ = writeln!(f, "{} {}", stamp(now_unix()), msg);
        }
    }

    /// Worlds on disk, newest first.
    pub fn list_worlds(&self) -> Vec<Value> {
        let mut out: Vec<(u64, Value)> = Vec::new();
        let Ok(rd) = std::fs::read_dir(self.worlds_dir()) else { return vec![] };
        let current = self.current.read().unwrap().as_ref().map(|c| c.id.clone());
        for e in rd.flatten() {
            let id = e.file_name().to_string_lossy().to_string();
            let Some(meta) = read_meta(&e.path()) else { continue };
            let db = e.path().join("world.db");
            if !db.exists() {
                continue;
            }
            let info = peek_world(&db);
            let size = file_size_with_wal(&db);
            out.push((
                meta.created,
                json!({
                    "id": id,
                    "name": meta.name,
                    "created": meta.created,
                    "created_text": stamp(meta.created),
                    "seed": meta.seed,
                    "residents": info.residents.unwrap_or(meta.residents),
                    "alive": info.alive,
                    "date": info.date,
                    "events": info.events,
                    "size_mb": (size as f64 / 1_048_576.0 * 10.0).round() / 10.0,
                    "open": current.as_deref() == Some(id.as_str()),
                    "parent": meta.parent,
                    "version": meta.version,
                    "last_opened": meta.last_opened,
                }),
            ));
        }
        out.sort_by(|a, b| b.0.cmp(&a.0));
        out.into_iter().map(|x| x.1).collect()
    }

    /// Opens a world: the old one is closed first. Its simulation runs on its own thread.
    pub async fn open_world(self: &Arc<Self>, id: &str) -> Result<()> {
        let _g = self.switch.lock().await;
        check_id(id)?;
        if self.is_running() {
            bail!("Дождитесь окончания расчёта текущего мира");
        }
        let dir = self.world_dir(id);
        let meta = read_meta(&dir).with_context(|| format!("нет мира «{id}»"))?;
        let db = dir.join("world.db");
        if !db.exists() {
            bail!("файл мира не найден: {}", db.display());
        }
        // Close the old world first so its file is released and its models stop being asked.
        self.detach_current();
        let pack = dir.join("pack");
        let pack = if pack.is_dir() { pack } else { self.pack_src() };
        self.apply_settings()?;
        let cfg = aiworld_server::Config { db, pack, static_dir: None };
        let save_id = id.to_owned();
        let (router, state) = tokio::task::spawn_blocking(move || aiworld_server::build_app_with_world_id(&cfg, Some(save_id))).await.context("поток мира остановился")??;
        let mut m2 = meta.clone();
        m2.last_opened = now_unix();
        let _ = write_meta(&dir, &m2);
        self.log(&format!("world opened: {id} ({})", meta.name));
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let ns = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
        let view = format!("{}-{ns}-{}", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed));
        *self.current.write().unwrap() = Some(Current { view, id: id.to_string(), name: meta.name, router, state });
        Ok(())
    }

    fn detach_current(&self) -> bool {
        let old = self.current.write().unwrap().take();
        if let Some(c) = old {
            c.state.notify_view_closed();
            return true;
        }
        false
    }

    pub fn close_world(&self) {
        if self.detach_current() {
            self.log("world closed");
        }
    }

    /// Hands the user's keys and model choice to the engine; every world opened afterwards uses them.
    pub fn apply_settings(&self) -> Result<()> {
        let s = self.settings.read().unwrap().clone();
        let spec = settings::prepare(&self.providers(), &s, &self.data.join("providers.effective.toml"))?;
        let log = Some(self.logs_dir().join("llm.jsonl"));
        std::fs::create_dir_all(self.logs_dir())?;
        adapter::set_mind_choice(Some(adapter::MindChoice { spec, providers: self.data.join("providers.effective.toml"), log, parallel: s.parallel }));
        Ok(())
    }

    pub fn current_state(&self) -> Option<(String, String, AppState)> {
        self.current.read().unwrap().as_ref().map(|c| (c.id.clone(), c.name.clone(), c.state.clone()))
    }

    pub fn is_running(&self) -> bool {
        self.current.read().unwrap().as_ref().is_some_and(|c| c.state.is_running())
    }
}

pub fn check_id(id: &str) -> Result<()> {
    if id.is_empty() || id.len() > 60 || !id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') {
        bail!("недопустимое имя мира");
    }
    Ok(())
}

pub fn read_meta(dir: &Path) -> Option<WorldMeta> {
    serde_json::from_str(&std::fs::read_to_string(dir.join("meta.json")).ok()?).ok()
}

pub fn write_meta(dir: &Path, m: &WorldMeta) -> Result<()> {
    std::fs::write(dir.join("meta.json"), serde_json::to_vec_pretty(m)?)?;
    Ok(())
}

pub fn file_size_with_wal(db: &Path) -> u64 {
    let mut n = std::fs::metadata(db).map(|m| m.len()).unwrap_or(0);
    for ext in ["-wal", "-shm"] {
        let mut p = db.as_os_str().to_owned();
        p.push(ext);
        n += std::fs::metadata(PathBuf::from(p)).map(|m| m.len()).unwrap_or(0);
    }
    n
}

#[derive(Default)]
pub struct Peek {
    pub date: String,
    pub events: i64,
    pub residents: Option<u32>,
    pub alive: Option<u32>,
}

/// A quick look into a world file without replaying it: the date, how much has happened, who lives.
pub fn peek_world(db: &Path) -> Peek {
    use rusqlite::{Connection, OpenFlags};
    let Ok(c) = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX) else { return Peek::default() };
    let _ = c.busy_timeout(std::time::Duration::from_secs(2));
    let now: Option<i64> = c.query_row("SELECT value FROM meta WHERE key='now'", [], |r| r.get::<_, String>(0)).ok().and_then(|s| s.parse().ok());
    let events: i64 = c.query_row("SELECT COALESCE(MAX(seq),0) FROM events", [], |r| r.get(0)).unwrap_or(0);
    let born: Option<u32> = c.query_row("SELECT COUNT(*) FROM events WHERE kind='born'", [], |r| r.get(0)).ok();
    let died: u32 = c.query_row("SELECT COUNT(*) FROM events WHERE kind='died'", [], |r| r.get(0)).unwrap_or(0);
    Peek { date: now.map(|t| aiworld_core::time::SimTime(t).date_string()).unwrap_or_default(), events, residents: born, alive: born.map(|b| b.saturating_sub(died)) }
}

pub fn copy_dir(from: &Path, to: &Path) -> Result<()> {
    std::fs::create_dir_all(to)?;
    for e in std::fs::read_dir(from)? {
        let e = e?;
        let (src, dst) = (e.path(), to.join(e.file_name()));
        if e.file_type()?.is_dir() {
            copy_dir(&src, &dst)?;
        } else {
            std::fs::copy(&src, &dst)?;
        }
    }
    Ok(())
}
