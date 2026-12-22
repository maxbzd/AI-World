//! Single-player R6. Reads of the public portal do not create a visit.
//! Private desk and commands require explicit intervention, a selected host save
//! and the same-origin desktop guard. Never exposed by the unscoped viewer server.
use super::*;
use aiworld_core::civic::Request;

fn scope(s:&AppState)->Result<String,ApiError>{
    if std::env::var("AIWORLD_CIVIC").as_deref()!=Ok("1"){
        return Err(ApiError(StatusCode::NOT_FOUND,"Городской портал выключен".into()));
    }
    s.world_id.clone().ok_or_else(||ApiError(StatusCode::FORBIDDEN,"Откройте сохранение в локальном Desktop".into()))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Desk { world_id:String,actor:u32 }
fn operator(h:&HeaderMap,actor:u32)->Result<(),ApiError>{
    if h.get("x-aiworld").and_then(|s|s.to_str().ok())!=Some("1")||
       h.get("x-civic-role").and_then(|s|s.to_str().ok())!=Some(if actor==0{"institution"}else{"resident"})||
       h.get("x-civic-actor").and_then(|s|s.to_str().ok()).and_then(|s|s.parse::<u32>().ok())!=Some(actor){
        return Err(ApiError(StatusCode::FORBIDDEN,"Подтвердите режим вмешательства и роль".into()));
    } Ok(())
}
pub(super) async fn portal(State(s):State<AppState>)->Result<Json<Value>,ApiError>{
    let id=scope(&s)?;Ok(Json(s.query(Box::new(move|sim|sim.civic_view(&id,None).map_err(|e|(StatusCode::INTERNAL_SERVER_ERROR,e.to_string())))).await?))
}
pub(super) async fn desk(State(s):State<AppState>,h:HeaderMap,Json(d):Json<Desk>)->Result<Json<Value>,ApiError>{
    let id=scope(&s)?;operator(&h,d.actor)?;if d.world_id!=id{return Err(ApiError(StatusCode::CONFLICT,"Открыт другой мир".into()));}
    Ok(Json(s.query(Box::new(move|sim|sim.civic_view(&id,Some(d.actor)).map_err(|e|(StatusCode::INTERNAL_SERVER_ERROR,e.to_string())))).await?))
}
pub(super) async fn command(State(s):State<AppState>,h:HeaderMap,Json(q):Json<Request>)->Result<Json<Value>,ApiError>{
    let id=scope(&s)?;operator(&h,q.actor)?;
    if s.is_running(){return Err(ApiError(StatusCode::CONFLICT,"Дождитесь окончания расчёта".into()));}
    Ok(Json(s.query(Box::new(move|sim|sim.civic_command(&id,q).map_err(|e|(StatusCode::CONFLICT,e.to_string())))).await?))
}
