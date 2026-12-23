//! R6-only entry point; no public-facing network service or account.
use crate::app::*;
use aiworld_core::interventions::{Policy, materialize, preview};
use anyhow::{Context, Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::Arc;
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub rule: Policy,
    pub expected: Option<String>,
}
pub async fn handle(app: Arc<App>, id: String, req: Request) -> Result<Value> {
    static ONE: tokio::sync::Semaphore = tokio::sync::Semaphore::const_new(1);
    let permit = ONE
        .try_acquire()
        .context("Уже проверяется развилка. Повторите позже")?;
    tokio::task::spawn_blocking(move || {
        let _permit = permit;
        check_id(&id)?;
        let src = app.world_db(&id);
        let source = app.world_dir(&id);
        let parent = read_meta(&source).context("Мир не найден")?;
        if req.expected.is_none() {
            return Ok(serde_json::to_value(preview(&src, &id, &req.rule)?)?);
        }
        let token = req.expected.as_deref().unwrap_or_default();
        ensure!(
            token.len() == 16 && token.bytes().all(|b| b.is_ascii_hexdigit()),
            "Нет предпросмотра"
        );
        // One child per reviewed world/revision/rule. A replay cannot reserve a second child.
        let child = format!("net177-{token}");
        let dir = app.world_dir(&child);
        std::fs::create_dir(&dir)
            .context("Такая развилка уже существует или её сохранение не завершено")?;
        let result = (|| {
            let p = materialize(&src, &dir.join("world.db"), &id, &req.rule, token)?;
            for part in ["pack", "photos"] {
                if source.join(part).is_dir() {
                    copy_dir(&source.join(part), &dir.join(part))?;
                }
            }
            let local_pack = dir.join("pack");
            let pack = aiworld_core::pack::Pack::load(&if local_pack.is_dir() {
                local_pack
            } else {
                app.pack_src()
            })?;
            let brain = aiworld_core::mind::Brain::new(
                Box::new(aiworld_core::mock::MockMind),
                aiworld_core::mind::CacheMode::Record,
            );
            // The launcher must be able to replay the exact copy with its actual pack before publishing it.
            drop(aiworld_core::sim::Sim::open_saved(
                &dir.join("world.db"),
                pack,
                brain,
            )?);
            // Metadata is the publication marker; a failed copy never becomes playable.
            let meta = WorldMeta {
                id: child.clone(),
                name: format!("{} · Цифровая развилка", parent.name),
                created: now_unix(),
                seed: parent.seed,
                residents: parent.residents,
                version: version(),
                parent: Some(id.clone()),
                last_opened: 0,
            };
            let tmp = dir.join("meta.pending");
            std::fs::write(&tmp, serde_json::to_vec_pretty(&meta)?)?;
            std::fs::rename(tmp, dir.join("meta.json"))?;
            Ok(json!({"id":child,"original":id,"preview":p}))
        })();
        if result.is_err() {
            let _ = std::fs::remove_dir_all(&dir);
        }
        result
    })
    .await?
}
