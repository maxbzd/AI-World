//! Scripted inputs in real temporary R6 worlds; not scheduled play.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, ResolvedAction},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use std::{path::{Path,PathBuf},sync::atomic::{AtomicU64,Ordering}};

pub struct Scratch(PathBuf);
impl Scratch {
    pub fn new() -> Result<Self> {
        static N: AtomicU64 = AtomicU64::new(0);
        let dir = std::env::temp_dir().join(format!("aiworld-50-{}-{}",std::process::id(),N.fetch_add(1,Ordering::Relaxed)));
        std::fs::create_dir(&dir)?;
        Ok(Self(dir))
    }
    pub fn db(&self) -> PathBuf { self.0.join("world.db") }
}
impl Drop for Scratch {
    fn drop(&mut self) { let _ = std::fs::remove_dir_all(&self.0); }
}

pub fn pack() -> Result<Pack> {
    let mut pack = Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../data/world/kyiv-2019"))?;
    pack.start_cities.clear();
    Ok(pack)
}

pub fn brain() -> Brain {Brain::new(Box::new(MockMind),CacheMode::Record)}

pub fn create(db:&Path,seed:u64) -> Result<Sim> {
    let mut s = Sim::create(db,pack()?, seed, 10,brain())?;
    s.god((1..=10).collect(),vec![GodOp::SetAge{years:30}],"Вымышленные взрослые")?;
    s.god(vec![2,3],vec![GodOp::Rename{name:"Саша".into()}],"Тёзки")?;
    s.god(vec![1],vec![GodOp::SetRelation{with:2,value:0.4}],"Знакомы")?;
    let t=s.world.now.plus_minutes(600);
    clock(&mut s,t)?;
    Ok(s)
}

// This advances only the fixture clock, not the normal scheduler.
pub fn clock(s:&mut Sim,t:SimTime)->Result<()> {
    ensure!(t>=s.world.now,"time reversal");
    s.world.now=t;
    s.store.meta_set("now",&t.0.to_string())
}

pub fn act(s:&mut Sim,id:u32,intent:&str,p:Primitive)->Result<ResolvedAction> {
    let mut a=s.act_now(id,intent,vec![p],s.world.now)?;
    ensure!(a.len()==1,"expected one primitive");
    Ok(a.pop().unwrap())
}

pub fn plan(s:&mut Sim, days:u32, shared:bool) -> Result<()> {
    let a=act(s,1,"Открыть план",Primitive::Plan{
        goal:if shared {"Встреча после работы"} else {"Вернуться к гитаре"}.into(),
        next:if shared {"Встреча 1.0"} else {"Практика на гитаре"}.into(),
        days,to:shared.then_some(2)
    })?;
    ensure!(a.ok,"plan failed: {}",a.note);
    Ok(())
}
pub fn say(s:&mut Sim,from:u32,to:u32,text:&str) -> Result<()> {
    let a=act(s,from,"Ответить",Primitive::Message {to,text:text.into()})?;
    ensure!(a.ok,"message failed: {}",a.note);
    Ok(())
}
