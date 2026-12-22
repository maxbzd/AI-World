//! Optional fictional initial conditions, using the same roster, ledger and save as desktop.
//! No user accounts, external models, second clock, synthetic popularity or scripted outcomes.
use crate::app::{self, App, WorldMeta};
use aiworld_core::{casting::CastBrief, mind::{Brain, CacheMode}, mock::MockMind, pack::Pack, sim::Sim, studio::{Founder, Scenario}};
use aiworld_server::{ApiError, adapter::RunSpec};
use anyhow::{Result, anyhow, ensure};
use axum::{Json, extract::{Path, State}, http::StatusCode};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{fs, path::Path as FsPath, sync::Arc};

const KEY: &str = "firstday.v1";
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all="snake_case")]
pub enum Start { Worker, Service, FromZero }
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
struct Origin {
    version: u8,
    kind: Start,
    seed: u64,
    focus: u32,
    demonstration_ids: Vec<u32>,
    natural_sample: bool,
    initial_catalog: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request { kind: Start, token: String, seed: Option<u64> }
type Reply = Result<Json<Value>, ApiError>;
fn err(code:StatusCode, x:impl std::fmt::Display) -> ApiError { ApiError(code,x.to_string()) }
fn enabled() -> bool { std::env::var_os("AIWORLD_DISABLE_FIRSTDAY").is_none() }
pub fn available() -> bool { enabled() }
fn check(app:&App)->Result<(),ApiError>{
    if !enabled() {return Err(err(StatusCode::NOT_FOUND,"firstday disabled"));}
    if app.settings.read().map_err(|_|err(StatusCode::CONFLICT,"settings unavailable"))?.mode!="mock" {
        return Err(err(StatusCode::CONFLICT,"Choose offline rules in Settings • Выберите встроенные правила в настройках"));
    }
    Ok(())
}
fn marker(sim:&Sim)->Result<Origin>{serde_json::from_str(&sim.store.meta_get(KEY)?.ok_or_else(||anyhow!("not a demonstration world"))?).map_err(Into::into)}
fn token_id(token:&str)->Result<String>{
    ensure!(token.len()==32 && token.bytes().all(|x|x.is_ascii_digit()||(b'a'..=b'f').contains(&x)),"invalid request token");
    Ok(format!("demo-{token}"))
}
fn initialize(sim:&mut Sim,kind:Start)->Result<Origin>{
    sim.store.meta_set("studio","pending")?;
    sim.cast_batch(CastBrief::Realistic,None,true,|_,_,_|{})?;
    let mut people:Vec<_>=sim.world.residents.values().map(|r|Founder::from_resident(r,sim.world.now)).collect();
    let index=people.iter().position(|p|p.age>=18&&p.profession.as_deref().and_then(|k|sim.pack.profession(k)).is_some_and(|j|j.hireable)).unwrap_or(0);
    let p=&mut people[index];
    let focus=p.id;
    let mut scenario=Scenario::default();
    let mut demo=vec![];
    if kind!=Start::FromZero {
        demo.push(focus);
        if p.age<18 || !p.profession.as_deref().and_then(|k|sim.pack.profession(k)).is_some_and(|j|j.hireable) {
            let job=sim.pack.profession("teacher").ok_or_else(||anyhow!("missing teacher in pack"))?;
            p.age=32; p.profession=Some(job.id.clone()); p.occupation=None; p.wage=job.wage_median;
        }
        if kind==Start::Worker {
            p.portrait.daily_life.hobbies.insert(0,"Городские зарисовки / Urban sketching".into());
        } else {
            let kind="local_service";
            let funds=sim.pack.archetype(kind).ok_or_else(||anyhow!("missing local_service in pack"))?.min_capital_uah.ceil() as u64;
            p.cash+=funds as f64; // starting endowment; Scenario charges capital once through the engine
            scenario=serde_json::from_value(json!({"firms":[{"owner":focus,"name":"Лист / Leaf","kind":kind,"capital":funds}]}))?;
        }
    }
    let origin=Origin {version:1,kind,seed:sim.world.seed,focus,demonstration_ids:demo,natural_sample:false,
        initial_catalog:if kind==Start::FromZero {"empty"} else {"base"}.into()};
    let revision=format!("{:016x}",sim.world.digest());
    sim.start_scenario(people,&revision,scenario)?;
    sim.store.meta_set(KEY,&serde_json::to_string(&origin)?)?;
    Ok(origin)
}
// Only a completed database+metadata pair is published to the ordinary list. Stage is not a world.
fn make(app:&App,id:&str,kind:Start,seed:u64)->Result<()>{
    fs::create_dir_all(app.worlds_dir())?;
    let dest=app.world_dir(id);
    if dest.exists() {
        let db=rusqlite::Connection::open_with_flags(dest.join("world.db"),rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let raw:String=db.query_row("SELECT value FROM meta WHERE key=?1",[KEY],|r|r.get(0))?;
        let saved:Origin=serde_json::from_str(&raw)?;
        ensure!(app::read_meta(&dest).is_some() && saved.kind==kind && saved.seed==seed,"request token already used for different input");
        return Ok(());
    }
    let temp=app.data.join("firstday-pending");
    fs::create_dir_all(&temp)?;
    let stage=temp.join(id);
    // Only this module owns unpublished staging slots; never remove an existing world.
    if stage.exists(){fs::remove_dir_all(&stage)?;}
    fs::create_dir(&stage)?;
    let result=(||->Result<()>{
        let src=app.pack_src();
        let target=stage.join("pack");
        app::copy_dir(&src,&target)?;
        for file in ["migration.toml","start_cities.toml"] {
            if let Some(p)=src.parent().map(|p|p.join(file)).filter(|p|p.is_file()){fs::copy(p,target.join(file))?;}
        }
        let mut sim=Sim::create_studio(&stage.join("world.db"),Pack::load(&target)?,seed,12,Brain::new(Box::new(MockMind),CacheMode::Record))?;
        initialize(&mut sim,kind)?;
        drop(sim);
        let title=match kind { Start::Worker=>"Работа и хобби / After work",Start::Service=>"Молодой сервис / Young service",Start::FromZero=>"С нуля / From scratch"};
        app::write_meta(&stage,&WorldMeta{id:id.into(),name:format!("Демо · {title}"),created:app::now_unix(),seed,residents:12,version:app::version(),parent:None,last_opened:0})?;
        fs::rename(&stage,&dest)?;
        Ok(())
    })();
    if result.is_err(){let _=fs::remove_dir_all(stage);}
    result
}
pub async fn create(State(app):State<Arc<App>>,Json(input):Json<Request>)->Reply {
    check(&app)?;
    let id=token_id(&input.token).map_err(|e|err(StatusCode::BAD_REQUEST,e))?;
    let seed=input.seed.unwrap_or_else(||u64::from_str_radix(&input.token[..12],16).unwrap_or_default());
    if seed>9_007_199_254_740_991{return Err(err(StatusCode::BAD_REQUEST,"seed out of range"));}
    let app2=app.clone();let id2=id.clone();
    // Hold the lock in the worker: cancellation of the HTTP request cannot release the reservation early.
    tokio::task::spawn_blocking(move||{let _lock=app2.switch.blocking_lock();make(&app2,&id2,input.kind,seed)})
        .await.map_err(|e|err(StatusCode::INTERNAL_SERVER_ERROR,e))?.map_err(|e|err(StatusCode::CONFLICT,e))?;
    Ok(Json(json!({"id":id})))
}
fn current(app:&App,id:&str)->Result<aiworld_server::AppState,ApiError>{
    app.touch();
    app.current_state().filter(|c|c.0==id).map(|c|c.2).ok_or_else(||err(StatusCode::CONFLICT,"World changed • Мир сменился"))
}
fn read(sim:&Sim)->Result<Value>{
    let o=marker(sim)?;
    let residents=sim.world.residents.values().map(|p|json!({"id":p.id,"name":p.name,"profession":p.profession,"alive":p.alive,
        "demonstration":o.demonstration_ids.contains(&p.id)})).collect::<Vec<_>>();
    let next=sim.world.start.plus_days(1);
    Ok(json!({"origin":o,"residents":residents,"now":sim.world.now.0,"start":sim.world.start.0,"date":sim.world.now.date_string(),
        "day_done":sim.world.now>=next,"companies":sim.world.businesses.values().map(|b|json!({"id":b.id,"name":b.name})).collect::<Vec<_>>()}))
}
pub async fn view(State(app):State<Arc<App>>, Path(id):Path<String>)->Reply{
    if !enabled(){return Err(err(StatusCode::NOT_FOUND,"disabled"));}
    let _lock=app.switch.lock().await;
    let st=current(&app,&id)?;
    let mut summary=st.query(Box::new(|s|read(s).map_err(|e|(StatusCode::NOT_FOUND,e.to_string())))).await?;
    summary["world_id"]=json!(id);
    Ok(Json(summary))
}
pub async fn advance(State(app):State<Arc<App>>,Path(id):Path<String>)->Reply{
    check(&app)?;
    let _lock=app.switch.lock().await;
    let st=current(&app,&id)?;
    if st.is_running(){return Err(err(StatusCode::CONFLICT,"World busy • Идёт расчёт"));}
    let state=st.query(Box::new(|s|{
        marker(s).map_err(|e|(StatusCode::NOT_FOUND,e.to_string()))?;
        let target=s.world.start.plus_days(1);
        Ok(json!({"done":s.world.now>=target,"target":target.date_string()}))
    })).await?;
    // Absolute first-day target, not "+1" on each retry. Use the native simulation + broadcast.
    if state["done"]!=true{
        st.do_run(RunSpec{days:None,months:None,until:state["target"].as_str().map(String::from)}).await?;
    }
    let mut actual=st.query(Box::new(|s|read(s).map_err(|e|(StatusCode::INTERNAL_SERVER_ERROR,e.to_string())))).await?;
    actual["world_id"]=json!(id); Ok(Json(actual))
}
/// Read-only provenance detection used by ordinary-save sampling and evidence tooling.
pub fn demo_save(dir:&FsPath)->bool{
    let Ok(db)=rusqlite::Connection::open_with_flags(dir.join("world.db"),rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY) else{return false};
    db.query_row("SELECT EXISTS(SELECT 1 FROM meta WHERE key=?1)",[KEY],|r|r.get(0)).unwrap_or(false)
}
