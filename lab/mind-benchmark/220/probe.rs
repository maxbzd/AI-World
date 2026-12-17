//! Local probe, copied only into a temporary exact-source Cargo tree.
use aiworld_core::{mind::{Brain,CacheMode},mock::MockMind,model::Primitive,pack::Pack,sim::Sim};
use anyhow::{Result,ensure,bail};
use serde_json::{Value,json};
use std::{env,path::Path,io::{self,Read}};
fn brain()->Brain {Brain::new(Box::new(MockMind),CacheMode::Replay)}
fn snapshot(s:&Sim)->Value{
 let actors:Vec<_>=s.world.residents.iter().map(|(i,r)|json!({"id":i,"cash":r.cash_minor,
 "inbox":r.inbox,"plans":s.world.agendas.get(i).map(|a|a.active.clone()).unwrap_or_default()})).collect();
 json!({"seed":s.world.seed,"clock":s.world.now.0,"actors":actors,"digest":format!("{:016x}",s.world.digest()),
 "projects":s.world.projects.for_member(1).collect::<Vec<_>>()})
}
fn main()->Result<()>{
 let args:Vec<_>=env::args().collect();ensure!(args.len()==5,"probe PACK init|read|apply DB SEED");
 let path=Path::new(&args[3]);let seed=args[4].parse::<u64>()?;
 let pack=Pack::load(Path::new(&args[1]))?;
 if args[2]=="init"{ensure!(!path.exists(),"already exists");let s=Sim::create(path,pack,seed,4,brain())?;println!("{}",snapshot(&s));return Ok(())}
 ensure!(path.is_file(),"missing copy");let mut s=Sim::open_saved(path,pack,brain())?;ensure!(s.world.seed==seed,"wrong seed");
 if args[2]=="read"{println!("{}",snapshot(&s));return Ok(())}
 ensure!(args[2]=="apply","unknown verb");let mut buf=String::new();
 io::stdin().take(8193).read_to_string(&mut buf)?;ensure!(buf.len()<=8192,"input too large");
 let v:Value=serde_json::from_str(&buf)?;let actor=u32::try_from(v["actor"].as_u64().ok_or_else(||anyhow::anyhow!("bad actor"))?)?;
 ensure!([1u32,2].contains(&actor),"bad actor");
 let p:Primitive=serde_json::from_value(v["primitive"].clone())?;
 match p{Primitive::Message{..}|Primitive::Transfer{..}|Primitive::Plan{..}|Primitive::Collaborate{..}|Primitive::Contribute{..}=>ensure!(actor==1,"owner"),
 Primitive::ProjectReply{..}=>ensure!(actor==2,"peer"),_=>bail!("unsupported primitive")}
 let actions=s.act_now(actor,"open-220-control",vec![p],s.world.now)?;
 println!("{}",serde_json::to_string(&actions)?); Ok(())
}
