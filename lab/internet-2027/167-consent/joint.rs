//! Temporary #96/#105/#153/#167 intersection. No donor code enters the feature branch.
//! The displayed body must satisfy all four current decisions and exact identities.
use aiworld_core::{consent167 as c,library as l,policy as p,services as s,mind::{Brain,CacheMode},mock::MockMind,pack::Pack,sim::Sim};
use anyhow::{Result,Context,ensure};use std::path::Path;
fn pack()->Result<Pack>{Pack::load(Path::new("data/world/kyiv-2019"))}
fn sim(db:&Path)->Result<Sim>{Sim::open_saved(db,pack()?,Brain::new(Box::new(MockMind),CacheMode::Record))}
fn op(o:&s::Owner<'_>,op:s::Op)->Result<i64>{let d=o.desk(0)?;o.submit(s::Request{world_id:d.world_id,actor:d.actor,expected_revision:d.revision,expected_minute:d.now,request_id:format!("s{}",d.revision),op},true)?.event.context("no native service event")}
fn lib(m:&mut Sim,actor:u32,action:l::Action)->Result<l::Outcome>{let out=m.library_command(l::Access::Player{world_id:"joint167",actor},l::Request{world_id:"joint167".into(),request_id:format!("l{}",m.world.journal_revision),actor,expected_revision:m.world.journal_revision,expected_minute:m.world.now.0,action})?;ensure!(out.accepted,"library {:?}",out.reason);Ok(out)}
fn own(m:&mut Sim,actor:u32,change:c::Change)->Result<c::Receipt>{let expected=m.world.consent167.revision();c::command(m,"joint167",actor,c::Command{world:"joint167".into(),request_id:format!("c{expected}"),expected,change})}
struct Joint<'a>{sim:&'a Sim,actor:u32,service:&'a s::Owner<'a>,target:l::Target,route:i64,endpoint:i64,link:c::Link}
impl p::Source for Joint<'_>{
 fn head(&self)->Option<p::Head<'_>>{self.sim.store.consent167_fresh().ok()?.then_some(p::Head{world_id:"joint167",revision:self.sim.world.journal_revision as u64,at_minute:self.sim.world.now.0})}
 fn resolve(&self,q:p::Lookup<'_>)->Option<p::Entry>{
  if q.viewer!=p::Viewer::Resident(self.actor)||q.target.kind!=p::Kind::Document||q.target.id!=self.link.id as u64||q.target.version!=Some(self.link.version)||q.target.app_id!=Some(self.endpoint as u64){return None}
  let card=self.sim.world.consent167.resolve(&self.link,Some(self.actor),self.sim.world.now.0,c::Surface::Reuse)?;
  let source=self.sim.read_library(l::Access::Player{world_id:"joint167",actor:self.actor},|s|s.article(&self.target)).ok()??;
  let leaf=self.service.desk(self.route-1).ok()?.cards.into_iter().find(|x|x.id==self.route&&x.endpoint==self.endpoint)?;
  Some(p::Entry{target:q.target.clone(),created_minute:source.created_minute,expires_minute:None,rights:p::Rights{readable:true,..Default::default()},text:format!("{} / {} / {}",card.text,source.title,leaf.title),count:None,origin:None})
 }
}
fn main()->Result<()>{
 let arg=std::env::args().nth(1).context("fresh synthetic DB")?;let db=Path::new(&arg);let pc=pack()?;let mut m=sim(db)?;
 let mut eligible=m.world.residents.values().filter(|r|r.alive&&!r.real&&r.age(m.world.now)>=18).map(|r|r.id);
 let a=eligible.next().context("adult author")?;let b=eligible.next().context("adult reader")?;
 let permit=c::Policy{audience:c::Audience::Readers(vec![b]),reuse:true,expires:None};
 let link=own(&mut m,a,c::Change::Publish{text:"Синтетический текст".into(),policy:permit.clone()})?.link.context("source publication")?;
 let target=lib(&mut m,a,l::Action::Save{previous:None,title:"Рисунок сада".into(),note:"Локальная история".into(),permit:l::Permit::Reuse,item:l::Item::Description{work_id:None}})?.result.context("library edition")?;
 let minute=m.world.now.0;drop(m);
 let ao=s::Owner::open(db,&pc,a,true)?;let bo=s::Owner::open(db,&pc,b,true)?;
 let from=op(&ao,s::Op::Endpoint{label:"Сад".into()})?;let to=op(&bo,s::Op::Endpoint{label:"Календарь".into()})?;
 let root=op(&ao,s::Op::Object{endpoint:from,source:s::Source::Appointment{title:"Совет сада".into(),minute:minute+1440},share:true})?;
 let route=op(&ao,s::Op::Link{spec:s::Spec{from,to,input:s::Kind::Booking,output:s::Kind::Calendar}})?;
 op(&ao,s::Op::Permit{root,to,allow:true})?;op(&bo,s::Op::Consent{link:route,version:1,accept:true})?;
 let leaf=op(&ao,s::Op::Deliver{link:route,version:1,object:root})?;
 let test=|link:&c::Link|->Result<bool>{let m=sim(db)?;let j=Joint{sim:&m,actor:b,service:&bo,target:target.clone(),route:leaf,endpoint:to,link:link.clone()};let t=p::Target{world_id:"joint167".into(),kind:p::Kind::Document,id:link.id as u64,version:Some(link.version),app_id:Some(to as u64)};Ok(p::Policy::new(Some(&j),p::Viewer::Resident(b)).open(&t).is_some())};
 ensure!(test(&link)?,"baseline joint read missing");
 let mut m=sim(db)?;lib(&mut m,a,l::Action::Access{target:target.clone(),permit:l::Permit::View})?;drop(m);ensure!(!test(&link)?,"#105 view-only should deny reuse");
 let mut m=sim(db)?;lib(&mut m,a,l::Action::Access{target:target.clone(),permit:l::Permit::Reuse})?;drop(m);ensure!(test(&link)?);
 let mut m=sim(db)?;let next=own(&mut m,a,c::Change::SetPolicy{id:link.id,version:link.version,stamp:link.stamp.clone(),policy:permit})?.link.context("new link")?;drop(m);ensure!(!test(&link)?&&test(&next)?,"#167 old link");
 op(&ao,s::Op::Permit{root,to,allow:false})?;ensure!(!test(&next)?,"#153 withdrawn source");
 println!("real #96/#105/#153/#167: initial allowed; library view-only denied; reuse restored; old publication version denied; new version allowed; service grant revoked denied. root={root}, leaf={leaf}, document={}, publication={}",target.id,next.id);Ok(())
}
