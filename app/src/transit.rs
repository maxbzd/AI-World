//! Desktop entry for one isolated fork. Existing v1 saves keep working (including
//! cancellation) even after new experiments have been switched off.
use crate::{app::*, worlds};
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    transit::{self, Terms},
};
use anyhow::{Context, Result, ensure};
use rusqlite::{Connection, OpenFlags, OptionalExtension};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, path::Path, sync::Arc};

pub fn enabled() -> bool {
    std::env::var("AIWORLD_TRANSIT").as_deref() == Ok("1")
}

pub fn peek(c: &Connection) -> Option<Value> {
    let raw = c
        .query_row(
            "SELECT value FROM meta WHERE key=?1",
            [transit::KEY],
            |row| row.get::<_, String>(0),
        )
        .optional();
    match raw {
        Ok(None) => None,
        Ok(Some(text)) => Some(match transit::decode(&text) {
            Ok(state) => json!(state),
            Err(e) => json!({"error": e.to_string()}),
        }),
        Err(_) => Some(json!({"error":"Не прочитан формат мира"})),
    }
}

fn offline(dir: &Path) -> Result<Sim> {
    Sim::open_saved(
        &dir.join("world.db"),
        Pack::load(&dir.join("pack"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}

fn allow(app: &App, id: &str) -> Result<()> {
    check_id(id)?;
    ensure!(
        !app.job
            .lock()
            .unwrap()
            .as_ref()
            .is_some_and(|j| j.world == id && !j.finished)
            && !app
                .current_state()
                .is_some_and(|(current, _, s)| current == id && s.is_running()),
        "Дождитесь завершения работы в этом мире"
    );
    Ok(())
}

pub async fn routes(app: Arc<App>, id: String) -> Result<Value> {
    ensure!(enabled(), "Создание веток с маршрутами выключено");
    check_id(&id)?;
    let dir = app.world_dir(&id);
    tokio::task::spawn_blocking(move || {
        let pack = Pack::load(&dir.join("pack"))?;
        // One real example per city. R6 uses the first matching route.
        let mut examples = BTreeMap::new();
        for r in &pack.migration.routes {
            for (city, other) in [(&r.from, &r.to), (&r.to, &r.from)] {
                examples.entry(city).or_insert_with(|| {
                    json!({
                        "to":other, "hours":r.hours, "price":r.price_uah_2019
                    })
                });
            }
        }
        ensure!(!examples.is_empty(), "В этом мире нет прямых маршрутов");
        Ok(json!(examples))
    })
    .await?
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fork {
    token: String,
    terms: Terms,
    at: i64,
    seq: i64,
}

pub async fn fork(app: Arc<App>, id: String, request: Fork) -> Result<Value> {
    ensure!(enabled(), "Создание веток с маршрутами выключено");
    let _guard = app.switch.lock().await;
    allow(&app, &id)?;
    ensure!(
        request.token.len() == 32 && request.token.bytes().all(|c| c.is_ascii_hexdigit()),
        "Неверный номер запроса"
    );
    let source = app.world_dir(&id);
    let new = format!("wb-{}", request.token.to_ascii_lowercase());
    let dir = app.world_dir(&new);
    tokio::task::spawn_blocking(move || {
        let m = read_meta(&source).context("Нет исходного мира")?;
        if dir.exists() {
            // Do not duplicate a branch after a lost response, or return an unrelated save.
            let c = Connection::open_with_flags(
                dir.join("world.db"),
                OpenFlags::SQLITE_OPEN_READ_ONLY,
            )?;
            let seq: i64 = c.query_row(
                "SELECT MIN(seq) FROM events WHERE kind='transit_v1'",
                [],
                |r| r.get(0),
            )?;
            let law = peek(&c).context("Нет данных о маршрутах")?;
            ensure!(
                read_meta(&dir).is_some_and(|w| w.parent.as_deref() == Some(&id))
                    && seq - 1 == request.seq
                    && law["start"] == request.at
                    && law["terms"] == json!(request.terms),
                "Ветка с этим номером уже существует"
            );
            return Ok(json!({"id": new, "existing":true}));
        }
        std::fs::create_dir(&dir)?;
        let result: Result<()> = (|| {
            worlds::copy_snapshot(&source, &dir)?;
            {
                let mut sim = offline(&dir)?;
                ensure!(
                    sim.world.now.0 == request.at
                        && sim
                            .store
                            .event_counts()?
                            .iter()
                            .map(|(_, n)| n)
                            .sum::<i64>()
                            == request.seq,
                    "Мир изменился. Обновите список и проверьте дату развилки."
                );
                sim.start_transit(request.terms)?;
            }
            // A full replay and format check must succeed before the menu can see B.
            ensure!(
                offline(&dir)?.transit().is_some(),
                "Не удалось проверить ветку"
            );
            write_meta(
                &dir,
                &WorldMeta {
                    id: new.clone(),
                    name: format!("Б · {}", m.name.chars().take(56).collect::<String>()),
                    seed: m.seed,
                    residents: m.residents,
                    created: now_unix(),
                    parent: Some(id),
                    last_opened: 0,
                    version: version(),
                },
            )
        })();
        if let Err(e) = result {
            // Only our own unpublished reservation.
            let _ = std::fs::remove_dir_all(&dir);
            return Err(e);
        }
        Ok(json!({"id":new, "existing":false}))
    })
    .await?
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Stop {
    at: i64,
}

impl Stop {
    fn apply(self, sim: &mut Sim) -> Result<Value> {
        ensure!(
            sim.world.now.0 == self.at,
            "Дата изменилась. Сначала обновите список миров."
        );
        sim.cancel_transit()?;
        Ok(json!({"transit":sim.transit()}))
    }
}

pub async fn stop(app: Arc<App>, id: String, request: Stop) -> Result<Value> {
    let _guard = app.switch.lock().await;
    allow(&app, &id)?;
    if let Some((_, _, s)) = app.current_state().filter(|(current, _, _)| *current == id) {
        // An open world has exactly one writer. Never leave it with a stale price rule.
        let result = s
            .query(Box::new(move |sim| {
                request
                    .apply(sim)
                    .map_err(|e| (axum::http::StatusCode::BAD_REQUEST, e.to_string()))
            }))
            .await
            .map_err(|e| anyhow::anyhow!("{e}"))?;
        // A vanished viewer cannot roll back the committed cancellation.
        let _ = s.publish_snapshot().await;
        return Ok(result);
    }
    let dir = app.world_dir(&id);
    tokio::task::spawn_blocking(move || request.apply(&mut offline(&dir)?)).await?
}
