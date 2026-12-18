//! Keep the v1 command inside an envelope: old servers must not silently execute
//! a keyed command as an ordinary (unprotected) POST /api/god.
use super::{ApiError, AppState, Json, Ordering, StatusCode, Value, events_db, internal, json};
use aiworld_core::{
    model::GodOp,
    sim::god_confirmation::{Command, Confirmation, Outcome},
};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Envelope {
    confirmation: Confirmation,
    command: Value,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Intent {
    targets: Value,
    ops: Vec<GodOp>,
    #[serde(default)]
    note: String,
}

pub(super) async fn confirm(s: AppState, body: Value) -> Result<(StatusCode, Json<Value>), ApiError> {
    let bad = |e: serde_json::Error| ApiError(StatusCode::BAD_REQUEST, e.to_string());
    let env: Envelope = serde_json::from_value(body).map_err(bad)?;
    let wire = aiworld_core::rng::fnv1a(&serde_json::to_vec(&env.command).map_err(internal)?);
    let intent: Intent = serde_json::from_value(env.command).map_err(bad)?;
    let cmd = Command {
        targets: if intent.targets == "all" {
            None
        } else {
            Some(serde_json::from_value(intent.targets).map_err(bad)?)
        },
        ops: intent.ops,
        note: intent.note,
        wire,
    };
    let running = s.running.clone();
    let mut out = s
        .query(Box::new(move |sim| {
            if running.load(Ordering::SeqCst) {
                return Err((StatusCode::CONFLICT, "Дождитесь окончания расчёта".into()));
            }
            let result = sim.confirm_god(env.confirmation, cmd).map_err(|_| {
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "Не удалось подтвердить запись в сохранение".into(),
                )
            })?;
            match result {
                Outcome::Conflict => Err((
                    StatusCode::CONFLICT,
                    "Подтверждение уже относится к другим данным".into(),
                )),
                Outcome::Invalid(msg) => Err((StatusCode::BAD_REQUEST, msg)),
                Outcome::Stale => Ok(Value::Null), // No receipt and no write.
                Outcome::Done(receipt) => Ok(json!(receipt)),
            }
        }))
        .await?;
    if out.is_null() {
        return Ok((StatusCode::PRECONDITION_FAILED, Json(json!({
            "code": "stale_god_confirmation",
            "error": "Мир или его версия изменились. Проверьте черновик заново."
        }))));
    }
    out["ok"] = json!(true);
    if out["replayed"] != true {
        // A delivery is not another event. Publish just our own event, and
        // never turn an already committed change into an error if WS fails.
        let seq = out["seq"]
            .as_i64()
            .ok_or_else(|| internal("missing event number"))?;
        if let Ok((events, last)) = s
            .db(move |db| events_db::events_after(db, seq - 1, 1))
            .await
            && last == seq
        {
            s.publish(json!({"type":"events","events":events,"last_seq":last}));
        }
        if let Ok(world) = s.snapshot().await {
            s.publish(json!({"type":"state","world":world}));
        }
    }
    Ok((StatusCode::OK, Json(out)))
}
