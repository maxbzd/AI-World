//! Private, temporary example linked to the unmodified pinned game core.
use aiworld_core::{dossier::dossier, mind::*, mock::MockMind, model::{Primitive,GodOp},
    pack::Pack, sim::Sim, time::SimTime};
use anyhow::{bail, ensure, Result};
use serde_json::json;
use std::{path::Path,sync::atomic::{AtomicU64, Ordering}};
static CALLS:AtomicU64=AtomicU64::new(0);
// The stock stand-in disables caching. Delegate each real method unchanged, recording
// its request/response on disk under a stable, laboratory-specific identity.
struct RecordedRules;
impl Mind for RecordedRules {
    fn name(&self)->&str{"223-recorded-mock-v1"}
    fn reflect(&self,q:&ReflectRequest)->Result<ReflectResponse>{CALLS.fetch_add(1,Ordering::Relaxed);MockMind.reflect(q)}
    fn decompose(&self,q:&DecomposeRequest)->Result<Vec<Primitive>>{CALLS.fetch_add(1,Ordering::Relaxed);MockMind.decompose(q)}
    fn social(&self,q:&SocialRequest)->Result<f64>{CALLS.fetch_add(1,Ordering::Relaxed);MockMind.social(q)}
    fn assess_business(&self,q:&BusinessRequest)->Result<f64>{CALLS.fetch_add(1,Ordering::Relaxed);MockMind.assess_business(q)}
    fn improvise(&self,q:&ImproviseRequest)->Result<Improvisation>{CALLS.fetch_add(1,Ordering::Relaxed);MockMind.improvise(q)}
}
fn main()->Result<()>{
    let a:Vec<String>=std::env::args().collect();ensure!(a.len()==7,"driver PACK DB OP N SEED DAYS");
    let pack=Pack::load(Path::new(&a[1]))?;let db=Path::new(&a[2]);let op=a[3].as_str();
    let count:u32=a[4].parse()?; let seed:u64=a[5].parse()?;let days:i64=a[6].parse()?;
    ensure!((0..=30).contains(&days)&& (1..=100).contains(&count),"plan limits");
    let mode=if op=="replay" || op=="observe" || op=="follow"{CacheMode::Replay}else{CacheMode::Record};
    let brain=Brain::new(Box::new(RecordedRules),mode);
    let mut s=if op=="new"{Sim::create(db,pack,seed,count,brain)?}else{Sim::open_saved(db,pack,brain)?};
    s.chunk_days=Some(1);s.prefetch=0;
    let begin=s.world.now; let mut close=None;let mut reads=0; let mut last=None; let target=begin.plus_days(days);
    match op{
        "new"|"state"=>ensure!(days==0,"unexpected horizon"),
        "housing"|"follow"=>{let owns=s.world.residents[&1].owns_home;
            s.god(vec![1],vec![if op=="housing"{GodOp::SetOwnsHome{value:!owns}}else{GodOp::Observe{enabled:true}}],if op=="housing"{"223 housing"}else{""})?;
            ensure!(if op=="housing"{s.world.residents[&1].owns_home!=owns}else{s.world.residents[&1].observed==Some(true)},"intervention not applied");
            if op=="follow" {while s.world.now<target{
                let ev=s.store.events_of(1,true,120)?;let d=dossier(&s.world,&s.pack,1,&ev).ok_or_else(||anyhow::anyhow!("missing watched dossier"))?;
                ensure!(d["observed"]==true && d["id"]==1 && d["today"]==s.world.now.date_string(),"wrong watched dossier");
                last=Some(s.world.now.0);reads+=1;s.run_until(SimTime((s.world.now.0+1440).min(target.0)))?;
            }}else if days>0{s.run_until(target)?;}
        }
        "record"|"replay" => {s.run_until(target)?;}
        "close"=>{ // Exploratory district-employer shock on a committed copy only.
            if let Some(b)=s.world.businesses.values().filter(|b|b.open && !b.employees.is_empty()).max_by_key(|b|(b.employees.len(),std::cmp::Reverse(b.id))){
                let (id,owner,district)=(b.id,b.owner,b.district.clone());
                let staff:Vec<_>=b.employees.keys().copied().collect();
                let acted=s.act_now(owner,"laboratory closure",vec![Primitive::CloseBusiness{business:id}],s.world.now)?;
                let closed=!s.world.businesses[&id].open;
                let separated=staff.iter().filter(|k|s.world.residents[k].employer!=Some(id)).count();
                ensure!(closed && acted.iter().any(|a|a.ok) && separated==staff.len(),"closure not executed");
                s.run_until(target)?;
                let reemployed=staff.iter().filter(|k|s.world.residents[k].employer.is_some()).count();
                close=Some(json!({"business":id,"district":district,"staff":staff,"separated":separated,"later_employed":reemployed}));
            }else{s.run_until(target)?;}
        }
        "observe"=>{while s.world.now<target{
            let ev=s.store.events_of(1,true,120)?;
            let d=dossier(&s.world,&s.pack,1,&ev).ok_or_else(||anyhow::anyhow!("no dossier"))?;
            ensure!(d["id"]==1 && d["today"]==s.world.now.date_string(),"wrong dossier or clock");
            last=Some(s.world.now.0);reads+=1;s.run_until(SimTime((s.world.now.0+1440).min(target.0)))?;
        }}
        _=>bail!("unknown operation")
    }
    ensure!(s.world.now==target,"clock");
    println!("{}",json!({"game_seed":s.world.seed,"date":s.world.now.date_string(),"now":s.world.now.0,"state":format!("{:016x}",s.world.digest()),
       "alive":s.world.residents.values().filter(|r|r.alive).count(),"people":s.world.residents.len(),
       "focus_home":s.world.residents[&1].owns_home,"focus_city":s.world.residents[&1].city,
       "focus_district":s.world.residents[&1].district,"focus_cash_minor":s.world.residents[&1].cash_minor,
       "focus_observed":s.world.residents[&1].observed,"businesses":s.world.businesses.len(),
       "closure":close,"calls":CALLS.load(Ordering::Relaxed),"dossier_reads":reads,"last_read":last}));
    Ok(())
}
