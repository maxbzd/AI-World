//! Disposable Cargo example; this file is not part of the shipped engine.
use aiworld_core::{sim::Sim,pack::Pack,mind::{Brain,CacheMode},mock::MockMind,model::Primitive};
use anyhow::{Result,ensure,bail};
use serde_json::{Value,json};
use std::{env,path::Path,io::{self,Read}};
fn brain()->Brain { Brain::new(Box::new(MockMind),CacheMode::Replay) }
fn state(s:&Sim)->Value {
  let actors:Vec<_>=s.world.residents.iter().map(|(id,r)| json!({"id":id,"cash":r.cash_minor,"inbox":r.inbox,
    "plans":s.world.agendas.get(id).map(|a|a.active.clone()).unwrap_or_default(),
    "sent":r.life.messages_sent,"received":r.life.messages_received})).collect();
  json!({"actors":actors,"digest":s.world.digest(),"clock":s.world.now.0,"seed":s.world.seed})
}
fn main()->Result<()> {
 let args:Vec<_>=env::args().collect();ensure!(args.len()==5,"usage: probe PACK init|read|apply DB SEED");
 let pack=||Pack::load(Path::new(&args[1]));
 let path=Path::new(&args[3]);let seed=args[4].parse::<u64>()?;
 match args[2].as_str(){
   "init"=>{let s=Sim::create(path,pack()?,seed,4,brain())?; println!("{}",state(&s));},
   "read"=>{let s=Sim::open_saved(path,pack()?,brain())?; println!("{}",state(&s));},
   "apply"=>{let mut buf=String::new();io::stdin().take(32769).read_to_string(&mut buf)?;ensure!(buf.len()<=32768,"input too large");
     let input:Value=serde_json::from_str(&buf)?;let prims:Vec<Primitive>=serde_json::from_value(input["primitives"].clone())?;
     let mut s=Sim::open_saved(path,pack()?,brain())?;ensure!(s.world.seed==seed,"wrong seed");
     if !prims.is_empty(){s.act_now(1,input["intent"].as_str().ok_or_else(||anyhow::anyhow!("no intent"))?,prims,s.world.now)?;}
     println!("{}",state(&s));
   },_=>bail!("unknown command")
 }; Ok(())
}

