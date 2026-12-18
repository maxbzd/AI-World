//! Local owner-controlled R6 screen. The browser never supplies the effective reader/author.
//! A missing opt-in, actor token or host save identity does not grant extra privileges.
use super::*;
use aiworld_core::consent167::{self as c,Command,Link,Surface};
use axum::response::Html;

fn absent()->ApiError{ApiError(StatusCode::NOT_FOUND,"Недоступно".into())}
fn scope(s:&AppState)->Result<String,ApiError>{
    if std::env::var("AIWORLD_CONSENT").as_deref()!=Ok("1"){return Err(absent())}
    s.world_id.clone().or_else(||std::env::var("AIWORLD_CONSENT_WORLD").ok())
        .filter(|x|c::valid_key(x)).ok_or_else(absent)
}
fn principal(h:&HeaderMap)->Option<u32>{
    let configured=std::env::var("AIWORLD_CONSENT_TOKEN").ok()?;
    if !(24..=160).contains(&configured.len()) {return None}
    let got=h.get(header::AUTHORIZATION)?.to_str().ok()?.strip_prefix("Bearer ")?;
    if got!=configured {return None}
    std::env::var("AIWORLD_CONSENT_ACTOR").ok()?.parse().ok().filter(|n|*n>0)
}
pub(super) async fn screen(State(s):State<AppState>)->Result<Html<&'static str>,ApiError>{
    scope(&s)?;Ok(Html(include_str!("consent167.html")))
}
pub(super) async fn state(State(s):State<AppState>,h:HeaderMap)->Result<Json<Value>,ApiError>{
    let world=scope(&s)?;let actor=principal(&h);
    Ok(Json(s.query(Box::new(move|sim|{
        let b=&sim.world.consent167;
        if !b.matches_world(&world){return Err((StatusCode::CONFLICT,"Другой мир".into()))}
        let viewer=actor.filter(|id|sim.world.residents.get(id).is_some_and(|r|r.alive && !r.real));
        Ok(json!({"world":world,"now":sim.world.now.0,
            "links":b.list(&world,viewer,sim.world.now.0),
            "owner":viewer.map(|id|json!({"id":id,"preview":b.preview(id,sim.world.now.0)}))}))
    })).await?))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Open {world:String,id:u32,version:u64,surface:Surface}
pub(super) async fn open(State(s):State<AppState>,h:HeaderMap,Query(q):Query<Open>)->Result<Json<Value>,ApiError>{
    let world=scope(&s)?;if world!=q.world{return Err(absent())}let actor=principal(&h);
    Ok(Json(s.query(Box::new(move|sim|{
        let viewer=actor.filter(|id|sim.world.residents.get(id).is_some_and(|r|r.alive && !r.real));
        let l=Link{world,id:q.id,version:q.version};
        sim.world.consent167.resolve(&l,viewer,sim.world.now.0,q.surface).map(|p|json!(p)).ok_or_else(||(StatusCode::NOT_FOUND,"Недоступно".into()))
    })).await?))
}
pub(super) async fn write(State(s):State<AppState>,h:HeaderMap,Json(q):Json<Command>)->Result<Json<Value>,ApiError>{
    let world=scope(&s)?;let actor=principal(&h).ok_or_else(absent)?;
    if s.is_running(){return Err(ApiError(StatusCode::CONFLICT,"Дождитесь окончания расчёта".into()))}
    Ok(Json(s.query(Box::new(move|sim|{
        c::command(sim,&world,actor,q).map(|r|json!(r)).map_err(|e|(StatusCode::CONFLICT,e.to_string()))
    })).await?))
}
pub(super) async fn no_store(req:axum::extract::Request,next:axum::middleware::Next)->Response{
    let mut r=next.run(req).await;
    r.headers_mut().insert(header::CACHE_CONTROL,HeaderValue::from_static("no-store, private"));
    r.headers_mut().insert(header::REFERRER_POLICY,HeaderValue::from_static("no-referrer"));
    r.headers_mut().insert(header::X_CONTENT_TYPE_OPTIONS,HeaderValue::from_static("nosniff"));
    r
}
