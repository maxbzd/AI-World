//! Single-player R6. Reads of the public portal do not create a visit.
//! Private desk and commands require explicit intervention, a selected host save
//! and the same-origin desktop guard. Never exposed by the unscoped viewer server.
use super::*;
use aiworld_core::civic::Request;

fn scope(s: &AppState) -> Result<String, ApiError> {
    if std::env::var("AIWORLD_CIVIC").as_deref() != Ok("1") {
        return Err(ApiError(
            StatusCode::NOT_FOUND,
            "Городской портал выключен".into(),
        ));
    }
    s.world_id.clone().ok_or_else(|| {
        ApiError(
            StatusCode::FORBIDDEN,
            "Откройте сохранение в локальном Desktop".into(),
        )
    })
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Desk {
    world_id: String,
    actor: u32,
}
fn operator(h: &HeaderMap, actor: u32) -> Result<(), ApiError> {
    if h.get("x-aiworld").and_then(|s| s.to_str().ok()) != Some("1")
        || h.get("x-civic-role").and_then(|s| s.to_str().ok())
            != Some(if actor == 0 {
                "institution"
            } else {
                "resident"
            })
        || h.get("x-civic-actor")
            .and_then(|s| s.to_str().ok())
            .and_then(|s| s.parse::<u32>().ok())
            != Some(actor)
    {
        return Err(ApiError(
            StatusCode::FORBIDDEN,
            "Подтвердите режим вмешательства и роль".into(),
        ));
    }
    Ok(())
}
pub(super) async fn portal(State(s): State<AppState>) -> Result<Json<Value>, ApiError> {
    let id = scope(&s)?;
    Ok(Json(
        s.query(Box::new(move |sim| {
            sim.civic_view(&id, None)
                .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e.to_string()))
        }))
        .await?,
    ))
}
pub(super) async fn desk(
    State(s): State<AppState>,
    h: HeaderMap,
    Json(d): Json<Desk>,
) -> Result<Json<Value>, ApiError> {
    let id = scope(&s)?;
    operator(&h, d.actor)?;
    if d.world_id != id {
        return Err(ApiError(StatusCode::CONFLICT, "Открыт другой мир".into()));
    }
    Ok(Json(
        s.query(Box::new(move |sim| {
            sim.civic_view(&id, Some(d.actor))
                .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e.to_string()))
        }))
        .await?,
    ))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ClockRequest {
    world_id: String,
    actor: u32,
    ticket: i64,
    expected_revision: i64,
    expected_minute: i64,
    clock: Clock,
}
#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Clock {
    ToAppointmentOffline,
}
#[derive(Deserialize)]
#[serde(untagged)]
pub(super) enum Input {
    Action(Request),
    Clock(ClockRequest),
}

/// Paused single-player, explicit whole-world offline advance. Uses the stock scheduler,
/// never a private clock. It does not check in the resident on their behalf.
async fn advance(s: AppState, host: String, req: ClockRequest) -> Result<Json<Value>, ApiError> {
    let Clock::ToAppointmentOffline = req.clock;
    if s.running
        .compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst)
        .is_err()
    {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Мир уже рассчитывается".into(),
        ));
    }
    struct Reset(Arc<AtomicBool>);
    impl Drop for Reset {
        fn drop(&mut self) {
            self.0.store(false, Ordering::SeqCst)
        }
    }
    let _reset = Reset(s.running.clone());
    let paths = s.paths.clone();
    let result = s
        .query(Box::new(move |sim| {
            let bad = |e: anyhow::Error| (StatusCode::CONFLICT, e.to_string());
            let at = sim
                .civic_arrival_target(
                    &host,
                    &req.world_id,
                    req.actor,
                    req.ticket,
                    req.expected_revision,
                    req.expected_minute,
                )
                .map_err(bad)?;
            if at == sim.world.now.0 {
                return Ok(json!({"arrived_at":at,"already_at":true,"attended":false}));
            }
            if !sim.usage().is_empty() {
                return Err((
                    StatusCode::CONFLICT,
                    "Переход доступен только в мире без внешних моделей".into(),
                ));
            }
            // Even a future provider which forgets usage counters cannot be contacted:
            // this run explicitly constructs MockMind; the live desktop brain is reopened afterwards.
            let pack = aiworld_core::pack::Pack::load(&paths.pack).map_err(bad)?;
            let brain = aiworld_core::mind::Brain::new(
                Box::new(aiworld_core::mock::MockMind),
                aiworld_core::mind::CacheMode::Record,
            );
            let mut offline =
                aiworld_core::sim::Sim::open_saved(&paths.db, pack, brain).map_err(bad)?;
            if offline.world.now != sim.world.now || offline.world.digest() != sim.world.digest() {
                return Err((StatusCode::CONFLICT, "Сохранение изменилось".into()));
            }
            let run = offline.run_until(aiworld_core::time::SimTime(at));
            drop(offline);
            *sim = adapter::open_sim(&paths.db, &paths.pack).map_err(bad)?;
            run.map_err(bad)?;
            Ok(json!({"arrived_at":sim.world.now.0,"already_at":false,"attended":false}))
        }))
        .await?;
    let world = s.snapshot().await?;
    s.publish(json!({"type":"state","world":world}));
    Ok(Json(result))
}
pub(super) async fn command(
    State(s): State<AppState>,
    h: HeaderMap,
    Json(input): Json<Input>,
) -> Result<Json<Value>, ApiError> {
    let id = scope(&s)?;
    let q = match input {
        Input::Action(q) => q,
        Input::Clock(c) => {
            operator(&h, c.actor)?;
            return advance(s, id, c).await;
        }
    };
    operator(&h, q.actor)?;
    if s.is_running() {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Дождитесь окончания расчёта".into(),
        ));
    }
    Ok(Json(
        s.query(Box::new(move |sim| {
            sim.civic_command(&id, q)
                .map_err(|e| (StatusCode::CONFLICT, e.to_string()))
        }))
        .await?,
    ))
}
