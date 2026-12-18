//! Author-controlled publications. No payload is embedded in a saved link.
//! Time and actor identity come from the local simulation/host, not the read request.
use crate::{events::Event, sim::Sim, time::SimTime, world::World};
use anyhow::{ensure, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Audience { Public, Private, Readers(Vec<u32>) }
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Policy { pub audience: Audience, pub expires: Option<i64>, pub reuse: bool }
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag="op", rename_all="snake_case", deny_unknown_fields)]
pub enum Change {
    Publish { text: String, policy: Policy },
    SetPolicy { id: u32, version:u64, policy: Policy },
    Withdraw { id: u32, version:u64 },
    Close { preview_revision: u64, publication_count: u32 },
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command { pub world: String, pub request_id: String, pub expected: u64, pub change: Change }
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record { pub schema: u8, pub author: u32, pub command: Command }
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Link { pub world: String, pub id:u32, pub version:u64 }
#[derive(Debug, Copy, Clone, PartialEq, Eq, Deserialize)]
#[serde(rename_all="snake_case")]
pub enum Surface { Link, Collection, Archive, Export, Cache, History, Reuse }
#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Card<'a> { pub link: Link, pub author:u32, pub text:&'a str }
#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Preview {pub revision:u64, pub publications:u32, pub currently_visible:u32, pub reusable:u32, pub closed:bool}
#[derive(Debug, Clone, PartialEq, Eq)]
struct Entry {author:u32, version:u64, at:i64, text:String, policy:Policy, withdrawn:bool}
#[derive(Debug, Clone, Default)]
pub struct Book {
    scope: Option<String>, revision:u64, entries:BTreeMap<u32, Entry>, closed:BTreeSet<u32>,
    // Retry receipts contain the command already present in the private world log. Never serialize Book into network output.
    last:BTreeMap<u32, (Command, Option<Link>)>,
}
pub fn valid_key(x:&str) -> bool { !x.is_empty() && x.len()<=80 && x.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b)) }
impl Book {
    pub fn revision(&self)->u64 {self.revision}
    pub fn matches_world(&self, world:&str)->bool {valid_key(world) && self.scope.as_deref().is_none_or(|s|s==world)}
    fn active(&self, p:&Entry, at:i64)->bool { !self.closed.contains(&p.author) && !p.withdrawn && p.at<=at && p.policy.expires.is_none_or(|end| at<end) }
    pub fn preview(&self, author:u32, at:i64)->Preview {
        let mut v=Preview{revision:self.revision,publications:0,currently_visible:0,reusable:0,closed:self.closed.contains(&author)};
        for p in self.entries.values().filter(|p|p.author==author) {
            v.publications+=1;
            if self.active(p,at) && !matches!(p.policy.audience,Audience::Private) {v.currently_visible+=1;if p.policy.reuse {v.reusable+=1;}}
        } v
    }
    pub fn resolve(&self, link:&Link, viewer:Option<u32>, at:i64, surface:Surface)->Option<Card<'_>> {
        if self.scope.as_deref()!=Some(&link.world) {return None}
        let p=self.entries.get(&link.id)?;
        if p.version!=link.version || !self.active(p,at) {return None}
        let sees=viewer==Some(p.author) || match &p.policy.audience {Audience::Public=>true, Audience::Private=>false, Audience::Readers(readers)=>viewer.is_some_and(|r|readers.binary_search(&r).is_ok())};
        if !sees || (matches!(surface,Surface::Reuse|Surface::Export) && !p.policy.reuse) {return None} 
        Some(Card{link:link.clone(),author:p.author,text:&p.text})
    }
    pub fn list(&self,world:&str,viewer:Option<u32>,at:i64)->Vec<Link>{
        if !self.matches_world(world) {return vec![]}
        self.entries.iter().filter_map(|(&id,e)|{let l=Link{world:world.into(),id,version:e.version}; self.resolve(&l,viewer,at,Surface::Link).map(|c|c.link)}).collect()
    }
    fn validate<F:Fn(u32)->bool>(&self,r:&Record,at:i64,eligible:F)->Result<()> {
        let c=&r.command;
        ensure!(r.schema==1 && eligible(r.author) && self.matches_world(&c.world) && valid_key(&c.request_id),"invalid header");
        ensure!(self.revision==c.expected && self.revision<u64::MAX && !self.closed.contains(&r.author),"stale or closed");
        ensure!(self.last.get(&r.author).is_none_or(|(prev,_)|prev.request_id!=c.request_id),"repeated request");
        let policy=match &c.change {
            Change::Publish{text,policy}=>{ensure!(!text.trim().is_empty() && text.len()<=2048 && !text.chars().any(|ch|ch.is_control() && ch!='\n') && self.entries.len()<100_000,"invalid publication");Some(policy)}
            Change::SetPolicy{id,version,policy}=>{self.owned(*id,*version,r.author)?;Some(policy)}
            Change::Withdraw{id,version}=>{self.owned(*id,*version,r.author)?;None}
            Change::Close{preview_revision,publication_count}=>{let p=self.preview(r.author,at);ensure!(*preview_revision==p.revision && *publication_count==p.publications,"preview changed");None}
        };
        if let Some(p)=policy {
            ensure!(p.expires.is_none_or(|t|t>at && t<=SimTime::from_ymd(9999,12,31).0),"invalid retention");
            if let Audience::Readers(v)=&p.audience {ensure!(!v.is_empty() && v.len()<=128 && v.windows(2).all(|a|a[0]<a[1]) && v.iter().all(|&i|i!=r.author && eligible(i)),"invalid readers");}
        }
        Ok(())
    }
    fn owned(&self,id:u32,version:u64,a:u32)->Result<()> {ensure!(self.entries.get(&id).is_some_and(|e|e.author==a && e.version==version && !e.withdrawn),"unavailable");Ok(())}
    pub(crate) fn fold(&mut self,r:&Record,at:i64) {
        let c=&r.command; self.revision+=1; self.scope.get_or_insert_with(||c.world.clone());
        let id=match &c.change {
            Change::Publish{text,policy}=>{let id=self.entries.len() as u32+1;self.entries.insert(id,Entry{author:r.author,at,version:self.revision,text:text.clone(),policy:policy.clone(),withdrawn:false});Some(id)}
            Change::SetPolicy{id,policy,..}=>{if let Some(e)=self.entries.get_mut(id){e.policy=policy.clone();e.version=self.revision;}Some(*id)}
            Change::Withdraw{id,..}=>{if let Some(e)=self.entries.get_mut(id){e.withdrawn=true;e.version=self.revision;}None}
            Change::Close{..}=>{self.closed.insert(r.author);None}
        };
        let link=id.map(|id|Link{world:c.world.clone(),id,version:self.revision});
        self.last.insert(r.author,(c.clone(),link));
    }
}
pub(crate) fn validate_replay(w:&World,r:&Record,at:SimTime)->Result<()>{
    w.consent167.validate(r,at.0,|id|w.residents.get(&id).is_some_and(|p|p.alive && !p.real))
}
#[derive(Debug, Serialize)]
pub struct Receipt {pub revision:u64,pub link:Option<Link>,pub repeated:bool}
pub fn command(sim:&mut Sim, host_world:&str,author:u32, c:Command)->Result<Receipt>{
    ensure!(host_world==c.world && sim.world.consent167.matches_world(host_world),"wrong world");
    if let Some((old,link))=sim.world.consent167.last.get(&author).filter(|(old,_)|old.request_id==c.request_id) {
        ensure!(old==&c,"request conflict");
        return Ok(Receipt{revision:old.expected+1,link:link.clone(),repeated:true});
    }
    let r=Record{schema:1,author,command:c};
    let at=sim.world.now;
    validate_replay(&sim.world,&r,at)?;
    let ev=Event::Consent167{record:Box::new(r)};
    sim.store.consent167_append(at,&ev,sim.world.consent167.revision)?;
    sim.world.apply(at,&ev);
    Ok(Receipt{revision:sim.world.consent167.revision,link:sim.world.consent167.last[&author].1.clone(),repeated:false})
}
