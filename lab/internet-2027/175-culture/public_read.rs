//! Control: same #80 newsfeed and actual native post, but only one print bears explicit cultural provenance.
use aiworld_core::{sim::Sim,pack::Pack,mind::{Brain,CacheMode},mock::MockMind,model::{GodOp,Primitive},life::Choice,events::Event,culture::Receipt,social::reading::Rule};
use anyhow::{Result,ensure};
use std::{path::Path,env};
fn brain()->Brain{Brain::new(Box::new(MockMind),CacheMode::Record)}
fn pack()->Result<Pack>{Pack::load(Path::new("data/world/kyiv-2019"))}
fn main()->Result<()>{
 let args:Vec<_>=env::args().collect();let dir=Path::new(&args[1]);let seed=args[2].parse::<u64>()?;std::fs::create_dir(dir)?;
 let base=dir.join("initial.db");let mut s=Sim::create(&base,pack()?,seed,64,brain())?;let t=s.world.now;
 s.god(vec![1],vec![GodOp::SetAge{years:34},GodOp::SetFollowers{n:125000}],"Синтетический контроль: популярный автор")?;
 s.culture_enabled=true;ensure!(s.act_now(1,"Тренировка",vec![Choice{activity:"practice".into(),subject:"fitness".into(),..Default::default()}.primitive()],t)?[0].ok);
 ensure!(s.world.culture.carriers.contains_key(&1));s.run_until(t.plus_minutes(180))?;
 let mut observed=vec![];
 for tag in [false,true] {
  let db=dir.join(if tag {"marked.db"}else{"untagged.db"});s.fork(&db,None)?;
  let mut x=Sim::open_saved(&db,pack()?,brain())?;x.culture_enabled=tag;let now=x.world.now;
  let post=x.world.next_post_id();let a=x.act_now(1,"Открытая форма",vec![Primitive::Post{text:"Звичай: Після бігу передаємо естафету".into(),topic:"fitness".into()}],now)?;ensure!(a[0].ok);
  x.culture_enabled=true;x.reading.rule=Some(Rule::Popular);x.run_until(t.plus_days(28))?;
  drop(x);let x=Sim::open_saved(&db,pack()?,brain())?;let mut reads=vec![];let mut marked=vec![];let mut actual=vec![];
  for (i,(_,e)) in x.store.load_events()?.into_iter().enumerate(){if let Event::ActionResolved{id,actions,..}=e {for a in actions{
    if a.follow_origin.as_ref().is_some_and(|o|o.post==post&&o.author==1){reads.push((i+1,id));}
    match a.culture.as_ref(){
     Some(Receipt::Heard{contact,..}) if matches!(contact.channel,aiworld_core::culture::Channel::PublicReading{post:p,..} if p==post)=>marked.push((i+1,id)),
     Some(Receipt::Adopt{old,..}) if matches!(old.channel,aiworld_core::culture::Channel::PublicReading{post:p,..} if p==post)=>actual.push((i+1,id)), _=>{}
    }
  }}}
  ensure!(tag||marked.is_empty());ensure!(marked.iter().all(|m|reads.contains(m)));
  println!("{}",serde_json::json!({"seed":seed,"tag":tag,"post":post,"native_read_follow":reads,"heard":marked,"practice_after_read":actual}));
  observed.push((reads.len(),marked.len(),actual.len()));
 }
 ensure!(observed[0].0>0 && observed[1].0>0 && observed[1].1>0,"no positive read from native scheduler on this seed; retain both rows");
 Ok(())
}
