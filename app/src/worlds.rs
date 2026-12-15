//! Making, copying, renaming, deleting worlds, and writing the characters of the residents.

use crate::app::*;
use aiworld_core::mind::{Brain, CacheMode};
use aiworld_core::mock::MockMind;
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use anyhow::{Context, Result, bail};
use std::path::Path;
use std::sync::Arc;

fn clean_name(name: &str) -> String {
    let n: String = name.chars().filter(|c| !c.is_control()).collect::<String>().trim().chars().take(60).collect();
    if n.is_empty() { "Мой мир".into() } else { n }
}

fn new_id(app: &App) -> String {
    let base = format!("w{}", stamp(now_unix()).replace(['-', ':'], "").replace(' ', "-"));
    let mut id = base.clone();
    let mut n = 2;
    while app.world_dir(&id).exists() {
        id = format!("{base}-{n}");
        n += 1;
    }
    id
}

/// A new world with its first residents. Its own copy of the data pack is kept next to it, so a
/// later version of the program, with changed data, can still open it.
pub async fn create(app: &Arc<App>, name: &str, residents: u32, seed: Option<u64>, studio: bool) -> Result<String> {
    let limit = aiworld_core::studio::MAX_FOUNDERS;
    if !(5..=limit).contains(&(residents as usize)) {
        bail!("жителей может быть от 5 до {limit}");
    }
    let id = new_id(app);
    let dir = app.world_dir(&id);
    std::fs::create_dir_all(&dir)?;
    let seed = seed.unwrap_or_else(|| (now_unix() * 2654435761) % 1_000_000_000);
    let (src, d2) = (app.pack_src(), dir.clone());
    let made: Result<()> = tokio::task::spawn_blocking(move || {
        copy_dir(&src, &d2.join("pack"))?;
        // Правила переездов, виз и стран лежат на уровень выше пакета города и общие для всех городов:
        // кладём копию рядом с пакетом мира, иначе в мире «нет других стран».
        for shared in ["migration.toml", "start_cities.toml"] {
            if let Some(m) = src.parent().map(|p| p.join(shared)).filter(|m| m.exists()) {
                std::fs::copy(&m, d2.join("pack").join(shared))?;
            }
        }
        let pack = Pack::load(&d2.join("pack"))?;
        let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
        let sim = if studio {
            Sim::create_studio(&d2.join("world.db"), pack, seed, residents, brain)?
        } else {
            Sim::create(&d2.join("world.db"), pack, seed, residents, brain)?
        };
        if studio { sim.store.meta_set("studio", "pending")?; }
        drop(sim);
        Ok(())
    })
    .await
    .context("поток создания мира остановился")?;
    if let Err(e) = made {
        let _ = std::fs::remove_dir_all(&dir);
        return Err(e.context("не удалось создать мир"));
    }
    write_meta(&dir, &WorldMeta { id: id.clone(), name: clean_name(name), created: now_unix(), seed, residents, version: version(), parent: None, last_opened: 0 })?;
    app.log(&format!("world created: {id} residents={residents} seed={seed}"));
    Ok(id)
}

/// An exact copy of a world as it is now; with `reseed` the future of the copy goes differently.
pub async fn duplicate(app: &Arc<App>, id: &str, name: &str, reseed: bool) -> Result<String> {
    check_id(id)?;
    let src_dir = app.world_dir(id);
    let meta = read_meta(&src_dir).with_context(|| format!("нет мира «{id}»"))?;
    let new = new_id(app);
    let dir = app.world_dir(&new);
    std::fs::create_dir_all(&dir)?;
    let (s, d, seed) = (src_dir.clone(), dir.clone(), (now_unix() * 40503) % 1_000_000_000);
    let r: Result<()> = tokio::task::spawn_blocking(move || {
        if s.join("pack").is_dir() {
            copy_dir(&s.join("pack"), &d.join("pack"))?;
        }
        if s.join("photos").is_dir() {
            copy_dir(&s.join("photos"), &d.join("photos"))?;
        }
        let c = rusqlite::Connection::open_with_flags(s.join("world.db"), rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        c.busy_timeout(std::time::Duration::from_secs(10))?;
        c.execute("VACUUM INTO ?1", [d.join("world.db").to_string_lossy().as_ref()])?;
        if reseed {
            let store = aiworld_core::store::Store::open(&d.join("world.db"))?;
            let now: i64 = store.meta_get("now")?.and_then(|v| v.parse().ok()).unwrap_or(0);
            store.append(aiworld_core::time::SimTime(now), &aiworld_core::events::Event::Reseeded { seed })?;
        }
        Ok(())
    })
    .await
    .context("поток копирования остановился")?;
    if let Err(e) = r {
        let _ = std::fs::remove_dir_all(&dir);
        return Err(e.context("не удалось скопировать мир"));
    }
    let title = if name.trim().is_empty() { format!("{} — {}", meta.name, if reseed { "другая ветка" } else { "копия" }) } else { name.to_string() };
    write_meta(&dir, &WorldMeta { id: new.clone(), name: clean_name(&title), created: now_unix(), seed: meta.seed, residents: meta.residents, version: version(), parent: Some(id.to_string()), last_opened: 0 })?;
    app.log(&format!("world duplicated: {id} -> {new} reseed={reseed}"));
    Ok(new)
}

pub fn rename(app: &App, id: &str, name: &str) -> Result<()> {
    check_id(id)?;
    let dir = app.world_dir(id);
    let mut m = read_meta(&dir).with_context(|| format!("нет мира «{id}»"))?;
    m.name = clean_name(name);
    write_meta(&dir, &m)?;
    if let Some(c) = app.current.write().unwrap().as_mut() {
        if c.id == id {
            c.name = m.name;
        }
    }
    Ok(())
}

/// Deletes a world for good. The open world must be closed first.
pub async fn delete(app: &Arc<App>, id: &str) -> Result<()> {
    check_id(id)?;
    if app.current_state().is_some_and(|c| c.0 == id) {
        bail!("этот мир сейчас открыт: сначала вернитесь в меню (закройте мир)");
    }
    if app.job.lock().unwrap().as_ref().is_some_and(|j| j.world == id && !j.finished) {
        bail!("для этого мира идёт работа (описание жителей): дождитесь конца или остановите её");
    }
    let dir = app.world_dir(id);
    if !dir.is_dir() {
        bail!("нет мира «{id}»");
    }
    // A just-closed world can still hold its file for a moment (Windows refuses to delete it then).
    let mut last = None;
    for _ in 0..20 {
        match std::fs::remove_dir_all(&dir) {
            Ok(()) => {
                app.log(&format!("world deleted: {id}"));
                return Ok(());
            }
            Err(e) => {
                last = Some(e);
                tokio::time::sleep(std::time::Duration::from_millis(250)).await;
            }
        }
    }
    bail!("не удалось удалить папку мира: {}", last.map(|e| e.to_string()).unwrap_or_default())
}

/// Writes a full character for every resident with the first chosen model (it costs requests: one
/// per resident). Runs on its own thread; progress is in `app.job`. Can be stopped and resumed.
pub fn start_cast(app: &Arc<App>, id: &str, brief: &str) -> Result<()> {
    check_id(id)?;
    if app.current_state().is_some_and(|c| c.0 == id) {
        bail!("мир сейчас открыт: закройте его (вернитесь в меню), потом запускайте описание жителей");
    }
    if app.job.lock().unwrap().as_ref().is_some_and(|j| !j.finished) {
        bail!("уже идёт другая работа");
    }
    let brief = aiworld_core::casting::CastBrief::parse(brief).context("состав: exceptional или realistic")?;
    app.apply_settings()?;
    let s = app.settings.read().unwrap().clone();
    if s.mode != "models" {
        bail!("для этого нужны модели: включите режим «Модели» и добавьте ключ в настройках");
    }
    let dir = app.world_dir(id);
    let db = dir.join("world.db");
    if !db.exists() {
        bail!("нет мира «{id}»");
    }
    let pack = if dir.join("pack").is_dir() { dir.join("pack") } else { app.pack_src() };
    let providers = app.data.join("providers.effective.toml");
    let spec = {
        let minds = crate::settings::effective(&app.providers(), &s)?;
        let first = minds.first().context("нет ни одной модели с ключом")?;
        first.name.clone()
    };
    *app.job.lock().unwrap() = Some(Job { kind: "cast".into(), world: id.to_string(), ..Default::default() });
    let app2 = app.clone();
    let id2 = id.to_string();
    std::thread::Builder::new().name("cast".into()).spawn(move || {
        let res: Result<u32> = (|| {
            let packd = Pack::load(&pack)?;
            let mut minds = aiworld_core::llm::build_minds(&spec, &providers, &packd, None)?;
            let mut b = Brain::new(Box::new(MockMind), CacheMode::Record);
            b.set_caster(minds.remove(0));
            let mut sim = Sim::open_saved(&db, packd, b)?;
            let app3 = app2.clone();
            let n = sim.cast(brief, None, move |i, total, name| {
                if let Some(j) = app3.job.lock().unwrap().as_mut() {
                    j.done = i as u32;
                    j.total = total as u32;
                    j.current = name.to_string();
                }
            })?;
            Ok(n as u32)
        })();
        let mut j = app2.job.lock().unwrap();
        if let Some(j) = j.as_mut() {
            j.finished = true;
            match &res {
                Ok(n) => {
                    j.done = *n;
                    j.current.clear();
                }
                Err(e) => j.error = Some(format!("{e:#}")),
            }
        }
        app2.log(&format!("cast {id2}: {}", match &res { Ok(n) => format!("ok {n}"), Err(e) => format!("error {e:#}") }));
    })?;
    Ok(())
}

pub fn pack_ok(root: &Path) -> bool {
    root.join("data/world").join(PACK_NAME).join("world.toml").exists() && root.join("providers.toml").exists()
}
