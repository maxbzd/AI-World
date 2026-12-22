//! One bounded counterfactual on the existing R6 timeline. No external services.
use crate::{events::Event, model::Delta, replay::SavedReplay, rng::{fnv1a,mix}, store::Store, time::{SimTime,MIN_PER_DAY}, world::{Resident,PostRec,World}};
use anyhow::{ensure,Context,Result};
use rusqlite::{Connection,OpenFlags};
use serde::{Serialize,Deserialize};
use std::{collections::BTreeSet,path::Path};

#[derive(Clone,Copy,Debug,PartialEq,Eq,Serialize,Deserialize)]
#[serde(rename_all="snake_case")]
pub enum Service { Public, Independent }
#[derive(Clone,Debug,PartialEq,Eq,Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Policy {
    pub service:Service, pub open:bool, pub city:Option<String>, pub days:u16,
    /// Cost of one successful publishing session; reading is free.
    pub fee_minor:u32, pub ads:bool, pub retention_days:u16, pub recommendation_pct:u8,
}
#[derive(Clone,Debug,PartialEq,Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Window {pub rule:Policy,pub start:SimTime,pub source_seq:i64}
#[derive(Serialize)]
pub struct Preview {pub source:String,pub revision:i64,pub minute:i64,pub end:i64,pub residents:usize,pub affected:usize,pub cities:BTreeSet<String>,pub token:String,pub rule:Policy}
impl Policy {
    fn validate(&self)->Result<()> {
        ensure!((1..=365).contains(&self.days) && self.fee_minor<=1_000_000 && self.retention_days<=365 && self.recommendation_pct<=100,"Проверьте границы правил");
        if let Some(city)=&self.city {ensure!(!city.is_empty() && city.len()<=60 && city.bytes().all(|b|b.is_ascii_alphanumeric() || b==b'_' || b==b'-'),"Неизвестный код города");}
        Ok(())
    }
}
impl Window {
    pub fn check(&self,w:&World,seq:i64,at:SimTime)->Result<()> {
        self.rule.validate()?;
        ensure!(w.digital_window.is_none() && self.source_seq==seq-1 && self.start==at && self.start.0>=0 && self.start.0.checked_add(i64::from(self.rule.days)*MIN_PER_DAY).is_some(),"Повреждена граница цифровой развилки");
        ensure!(self.rule.city.as_ref().is_none_or(|city| w.residents.values().any(|r| r.alive && !r.real && &r.city==city)), "В городе нет вымышленных жителей");
        Ok(())
    }
    fn active(&self,r:&Resident,t:SimTime)->bool {
        !r.real && t>=self.start && t.0-self.start.0<i64::from(self.rule.days)*MIN_PER_DAY && self.rule.city.as_ref().is_none_or(|city|city==&r.city)
    }
}
#[derive(Clone,Copy)]
pub struct Session {pub service:Service,pub fee:u32,pub ads:bool,pub keep:u16,pub pct:u8}
const STOCK:Session=Session{service:Service::Public,fee:0,ads:true,keep:365,pct:100};
impl World {
    pub fn digital_route(&self,r:&Resident,t:SimTime)->Option<Session>{
        let Some(window)=self.digital_window.as_ref().filter(|x|x.active(r,t)) else{return Some(STOCK)};
        let p=&window.rule;
        if p.service==Service::Independent && (!p.open || p.fee_minor>0 || mix(self.seed,u64::from(r.id))%2==0){return Some(STOCK);}
        p.open.then_some(Session{service:p.service,fee:p.fee_minor,ads:p.ads,keep:p.retention_days,pct:p.recommendation_pct})
    }
    pub fn digital_visible(&self,r:&Resident,t:SimTime,p:&PostRec,recommend:bool)->bool{
        if self.digital_window.is_none(){return true;}
        let Some(s)=self.digital_route(r,t) else{return false};
        let source=if self.independent_posts.contains(&p.id){Service::Independent}else{Service::Public};
        source==s.service && p.at<=t && t.0-p.at.0<i64::from(s.keep)*MIN_PER_DAY && (!recommend || mix(mix(self.seed,u64::from(r.id)),t.0.div_euclid(MIN_PER_DAY) as u64)%100<u64::from(s.pct))
    }
    pub fn digital_record(&mut self,a:&crate::model::ResolvedAction){
        if a.ok && a.digital_service==Some(Service::Independent){
            for (_,d) in &a.effects{if let Delta::Post{id,..}=d{self.independent_posts.insert(*id);}}
        }
        if !self.independent_posts.is_empty() {if let Some(p)=self.posts.first(){self.independent_posts.retain(|id|*id>=p.id);}}
    }
}
fn readonly(path:&Path)->Result<Connection>{
    Ok(Connection::open_with_flags(path,OpenFlags::SQLITE_OPEN_READ_ONLY)?)
}
/// Read through R6's strict, streaming saved-game replay in a consistent snapshot.
pub fn preview(path:&Path,source:&str,rule:&Policy)->Result<Preview>{
    rule.validate()?;
    let mut c=readonly(path)?;
    let tx=c.transaction()?;
    let mut replay=SavedReplay::read(&tx)?;
    let mut w=World::default();
    let mut rev=0;
    let mut stamp=0u64;
    {let mut st=tx.prepare("SELECT seq,t,payload FROM events ORDER BY seq")?;
    let mut rows=st.query([])?;
    while let Some(row)=rows.next()? {let seq:i64=row.get(0)?;let t:i64=row.get(1)?;let raw:String=row.get(2)?;
      replay.apply(&mut w,seq,SimTime(t),&serde_json::from_str(&raw)?)?;
      rev=seq;stamp=mix(stamp,mix(fnv1a(raw.as_bytes()),t as u64));
    }}
    replay.finish(&mut w)?;
    let start=w.now;let window=Window{rule:rule.clone(),start,source_seq:rev};window.check(&w,rev+1,start)?;
    let pool:Vec<_>=w.residents.values().filter(|r|r.alive&&!r.real).collect();
    let cities=pool.iter().map(|r|r.city.clone()).collect();
    let token=format!("{:016x}",fnv1a(&serde_json::to_vec(&(source,rev,start,stamp,rule))?));
    Ok(Preview{source:source.to_owned(),revision:rev,minute:start.0,end:start.plus_days(i64::from(rule.days)).0,affected:pool.iter().filter(|r|window.active(r,start)).count(),residents:pool.len(),cities,token,rule:rule.clone()})
}
/// Caller exclusively owns this empty directory. Never VACUUM over an existing file.
pub fn materialize(src:&Path,dst:&Path,source:&str,rule:&Policy,expected:&str)->Result<Preview>{
    ensure!(!dst.exists(),"Место назначения уже занято");
    let source_db=readonly(src)?;
    source_db.execute("VACUUM INTO ?1",[dst.to_str().context("Некорректный путь")?])?;
    drop(source_db);
    // Recompute on the copy rather than trusting a preview before VACUUM.
    let p=preview(dst,source,rule)?;
    ensure!(expected==p.token,"Мир или правила изменились. Повторите предпросмотр");
    let store=Store::open(dst)?;
    store.begin()?;
    let seq=store.append(SimTime(p.minute),&Event::DigitalWindow{window:Window{rule:rule.clone(),start:SimTime(p.minute),source_seq:p.revision}})?;
    ensure!(seq==p.revision+1,"Другая ревизия");
    store.commit()?;
    Ok(p)
}
