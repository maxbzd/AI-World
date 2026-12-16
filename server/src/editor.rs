//! Read, preview and compare-and-apply run on the same serial simulator queue.
pub(crate) mod history;
use super::*;
use aiworld_core::{model::GodOp, sim::Sim, world::editor::Changes};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    targets: Vec<u32>,
    revision: Option<String>,
    changes: Option<Changes>,
    #[serde(default)]
    note: String,
    #[serde(default)]
    apply: bool,
    backup_id: Option<String>,
}
fn revision(sim: &Sim, targets: &[u32], epoch: u128) -> Result<String, String> {
    let seq = sim.store.last_seq().map_err(|e| e.to_string())?;
    Ok(format!("{epoch:x}:{seq}:{}:{targets:?}", sim.world.now.0))
}
fn conflict() -> (StatusCode, String) {
    (StatusCode::CONFLICT,"Мир изменился или идёт расчёт. Перечитайте данные и проверьте черновик. Повторно не отправлено.".to_owned())
}
// Desktop duplicates include a copy of the pack and photos. A client-supplied
// string alone is not proof that the menu actually created a rollback point.
fn desktop_copy(db: &std::path::Path, original: &str, id: &str, seq: i64) -> bool {
    if id == original
        || id.is_empty()
        || id.len() > 60
        || !id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
    {
        return false;
    }
    let Some(parent) = db.parent().and_then(|dir| dir.parent()) else {
        return false;
    };
    let dir = parent.join(id);
    let Some(meta) = std::fs::read(dir.join("meta.json"))
        .ok()
        .and_then(|buf| serde_json::from_slice::<Value>(&buf).ok())
    else {
        return false;
    };
    meta["parent"] == original
        && meta["id"] == id
        && events_db::last_seq(&dir.join("world.db")).ok() == Some(seq)
}

pub(super) async fn editor(
    State(s): State<AppState>,
    Json(req): Json<Request>,
) -> Result<Json<Value>, ApiError> {
    if s.running.load(Ordering::SeqCst) {
        let (c, m) = conflict();
        return Err(ApiError(c, m));
    }
    let running = s.running.clone();
    let db = s.paths.db.clone();
    let epoch = s.editor_epoch;
    let desktop = s.world_id.clone();
    let apply = req.apply;
    let before = if apply {
        Some(s.db(events_db::last_seq).await?)
    } else {
        None
    };
    let task: Job = Box::new(move |sim| {
        let bad = |e: anyhow::Error| (StatusCode::BAD_REQUEST, e.to_string());
        let fault = |e: String| (StatusCode::INTERNAL_SERVER_ERROR, e);
        if running.load(Ordering::SeqCst) {
            return Err(conflict());
        }
        let ids = req.targets;
        sim.world.check_targets(&ids).map_err(bad)?;
        let rev = revision(sim, &ids, epoch).map_err(fault)?;
        let Some(changes) = req.changes else {
            if apply || req.revision.is_some() {
                return Err((StatusCode::BAD_REQUEST, "Нет изменений".into()));
            }
            let fields = sim.world.editor_fields(&sim.pack, &ids).map_err(bad)?;
            let districts = sim
                .pack
                .migration
                .cities
                .iter()
                .map(|c| (c.id.clone(), &c.districts))
                .collect::<std::collections::BTreeMap<_, _>>();
            let names = ids
                .iter()
                .map(|id| &sim.world.residents[id].name)
                .collect::<Vec<_>>();
            return Ok(
                json!({"revision":rev,"targets":ids,"names":names,"fields":fields,"districts":districts,"world_id":desktop,"date":sim.world.now.date_string()}),
            );
        };
        if req.revision.as_deref() != Some(rev.as_str()) {
            return Err(conflict());
        }
        if req.note.chars().count() > 500 {
            return Err((StatusCode::BAD_REQUEST, "Слишком длинная заметка".into()));
        }
        sim.world
            .check_edits(&sim.pack, &ids, &changes)
            .map_err(bad)?;
        if !apply {
            let old = sim.world.editor_fields(&sim.pack, &ids).map_err(bad)?;
            let mut next = sim.world.clone();
            let op = GodOp::Edit {
                changes: changes.clone(),
            };
            let ops = if let Some(text) = changes.get("meeting").and_then(Value::as_str) {
                vec![GodOp::Meeting {
                    text: text.to_owned(),
                }]
            } else {
                vec![op]
            };
            next.apply(
                next.now,
                &aiworld_core::events::Event::God {
                    targets: ids.clone(),
                    ops,
                    note: req.note,
                },
            );
            let new = next.editor_fields(&sim.pack, &ids).map_err(bad)?;
            let mut rows = vec![];
            for f in &old {
                let after = new.iter().find(|v| v.key == f.key);
                let changed = after.is_none_or(|v| v.value != f.value || v.mixed != f.mixed);
                let explicit = changes.contains_key(&f.key);
                if !changed && !explicit {
                    continue;
                }
                rows.push(json!({"key":f.key,"label":f.label,"before":f.value,"mixed":f.mixed,
                    "after":if explicit && f.value.is_null() && !f.mixed {changes.get(&f.key)}else{after.map(|v|&v.value)},
                    "mixed_after":after.is_some_and(|v|v.mixed),"dependency":!explicit,"hint":f.hint}));
            }
            // Side effects on a second resident are not visible in the selected
            // form. Show only the changed public fact, not the whole other profile.
            if ids.len() == 1 {
                for (id, before) in &sim.world.residents {
                    if *id == ids[0] {
                        continue;
                    }
                    let after = &next.residents[id];
                    let mut external = |label: &str, old: Value, new: Value| {
                        if old != new {
                            rows.push(
                                json!({"key":"linked","label":format!("{} · {label}",before.name),
                                "before":old,"after":new,"dependency":true}),
                            );
                        }
                    };
                    external(
                        "Подписчики",
                        json!(before.followers),
                        json!(after.followers),
                    );
                    external("Дети", json!(before.children), json!(after.children));
                    external(
                        "Семейное положение",
                        json!(before.marital.ru()),
                        json!(after.marital.ru()),
                    );
                    external("Партнёр №", json!(before.partner), json!(after.partner));
                }
            }
            let contracts = ids
                .iter()
                .filter(|id| {
                    let old = &sim.world.residents[id];
                    let new = &next.residents[id];
                    (old.employer.is_some() && old.employer != new.employer)
                        || (old.profession.as_deref().is_some_and(|p| p != "unemployed")
                            && old.profession != new.profession)
                })
                .count();
            return Ok(json!({"revision":rev,"rows":rows,"contracts":contracts,"targets":ids}));
        }
        let backup = if let Some(current) = desktop {
            let seq = sim.store.last_seq().map_err(bad)?;
            req.backup_id
                .filter(|b| desktop_copy(&db, &current, b, seq))
                .ok_or_else(|| {
                    (
                        StatusCode::BAD_REQUEST,
                        "Создайте отдельную копию мира в меню".to_owned(),
                    )
                })?
        } else {
            let now = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos();
            let name = format!(
                "before-edit-{}-{}.db",
                now,
                sim.store.last_seq().map_err(bad)?
            );
            sim.fork(&db.with_file_name(&name), None)
                .map_err(|_| fault("Не удалось сохранить копию. Правка не применена.".into()))?;
            name
        };
        sim.god(ids.clone(), vec![GodOp::Edit { changes }], &req.note)
            .map_err(bad)?;
        Ok(json!({"ok":true,"backup":backup,"targets":ids}))
    });
    let out = s.query(task).await?;
    if let Some(seq) = before {
        if let Ok((evs, last)) = s
            .db(move |db| events_db::events_after(db, seq, WS_CHUNK))
            .await
        {
            if !evs.is_empty() {
                s.publish(json!({"type":"events","events":evs,"last_seq":last}));
            }
        }
        if let Ok(world) = s.snapshot().await {
            s.publish(json!({"type":"state","world":world}));
        }
    }
    Ok(Json(out))
}
