use aiworld_core::{mind::{Brain,CacheMode},mock::MockMind,model::{Primitive as P,GodOp},society::Action as A,pack::Pack,sim::Sim};
use anyhow::{Result,ensure}; use serde_json::{Value,json}; use std::{env,path::Path};
fn brain()->Brain{Brain::new(Box::new(MockMind),CacheMode::Replay)}
fn emit(s:&mut Sim,actor:u32,p:P,ok:bool)->Result<Value>{
 let a=s.act_now(actor,"bench216 scripted open primitive",vec![p],s.world.now)?.remove(0);
 ensure!(a.ok==ok,"expected {ok}, got {a:?}");Ok(json!({"actor":actor,"action":a.primitive,"ok":a.ok,"minutes":a.minutes,"effect_count":a.effects.len()}))
}
fn snap(s:&Sim)->Value{
 let g=s.world.groups.get(&1);let proj=s.world.projects.for_member(1).next();
 json!({"seed":s.world.seed,"digest":format!("{:016x}",s.world.digest()),"members":g.map(|g|&g.members),"chair":g.and_then(|g|g.chair()),"project":proj.map(|p|p.status),
 "actors":(1..=4).map(|id|{let p=&s.world.residents[&id];json!({"id":id,"alive":p.alive,"age":p.age(s.world.now),"partner":p.partner,"inbox":p.inbox,"employer":p.employer})}).collect::<Vec<_>>()})
}
fn main()->Result<()> {
 let args:Vec<_>=env::args().collect(); ensure!(args.len()==4,"PACK NEW_DB ARM");let path=Path::new(&args[2]);ensure!(!path.exists(),"refuse existing save");
 ensure!(["project_yes","project_no","club_yes","club_no","life"].contains(&args[3].as_str()),"unknown arm before create");
 let pack=|| Pack::load(Path::new(&args[1]));let mut s=Sim::create(path,pack()?,20,8,brain())?;
 s.god(vec![1,2,3,4],vec![GodOp::SetAge{years:30},GodOp::SetStat{stat:"energy".into(),value:95.0}],"test setup")?;
 s.god(vec![1],vec![GodOp::SetRelation{with:2,value:0.8}],"test setup")?;
 let mut log=vec![];let before=snap(&s);let mut mid=vec![];let yes=args[3].ends_with("yes");
 if args[3].starts_with("project_") {
  log.push(emit(&mut s,1,P::Collaborate{with:2,title:"Лабораторный хор".into(),brief:"Вымышленная репетиция".into()},true)?);
  log.push(emit(&mut s,3,P::ProjectReply{project:1,accept:true},false)?);
  mid.push(snap(&s));log.push(emit(&mut s,2,P::ProjectReply{project:1,accept:yes},true)?);
  mid.push(snap(&s)); log.push(emit(&mut s,2,P::ProjectReply{project:1,accept:true},false)?);
  if yes {log.push(emit(&mut s,2,P::StopProject{project:1},true)?);}
  log.push(emit(&mut s,1,P::Contribute{project:1,entry:"late".into(),minutes:30},false)?);
  if yes{log.push(emit(&mut s,1,P::Message{to:2,text:"После репетиции чай?".into()},true)?);}
 }else if args[3].starts_with("club_"){
  log.push(emit(&mut s,1,P::Society{action:A::Found{name:"Клуб 216".into(),mission:"Книги".into()}},true)?);
  log.push(emit(&mut s,2,P::JoinGroup{group:1},false)?);
  log.push(emit(&mut s,1,P::Society{action:A::Invite{group:1,to:2}},true)?);
  mid.push(snap(&s)); log.push(emit(&mut s,2,P::JoinGroup{group:1},true)?);
  mid.push(snap(&s)); if yes {log.push(emit(&mut s,1,P::LeaveGroup{group:1},true)?);log.push(emit(&mut s,1,P::LeaveGroup{group:1},false)?);}
 }else if args[3]=="life" {
  let p=&s.world.residents[&1];let boundary=p.born.0+18*525960;
  mid.push(json!({"last_minor":p.age(aiworld_core::time::SimTime(boundary-1)),"first_adult":p.age(aiworld_core::time::SimTime(boundary))}));
  s.god(vec![1],vec![GodOp::Kill],"artificial mortality boundary")?;
  mid.push(snap(&s)); let a=s.act_now(1,"scripted laboratory post-death boundary",vec![P::Message{to:2,text:"bench216 synthetic boundary".into()}],s.world.now)?.remove(0);
  log.push(json!({"actor":1,"action":a.primitive,"ok":a.ok,"effect_count":a.effects.len(),"minutes":a.minutes}));
 }else{anyhow::bail!("unknown arm")}
 let after=snap(&s);drop(s);let saved=Sim::open_saved(path,pack()?,brain())?;ensure!(after==snap(&saved),"reopen changed evidence");
 println!("{}",json!({"arm":args[3],"before":before,"mid":mid,"actions":log,"after":after,"reopened":true}));Ok(())
}
