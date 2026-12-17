//! Construct new private temporary worlds only. Read two proposals, fork before execution,
//! resolve both through the real judge, persist, reopen and compare. No model-generated actions.
use aiworld_core::{mind::{Brain,CacheMode},mock::MockMind,model::Primitive,pack::Pack,sim::Sim};
use anyhow::{ensure,Result};
use serde_json::{json, Value};
use std::{env,fs,path::Path};
fn brain()->Brain{Brain::new(Box::new(MockMind),CacheMode::Record)}
fn snap(s:&Sim)->Value{
    let agenda=s.world.agendas.get(&1).map(|x|&x.active);
    json!({"plans":agenda.into_iter().flatten().map(|p|json!({"id":p.id,"goal":p.goal,"next":p.next,"steps":p.steps})).collect::<Vec<_>>(),
        "cash_minor":s.world.residents[&1].cash_minor,"events":s.store.load_events().unwrap().len(),"digest":format!("{:016x}",s.world.digest())})
}
fn main()->Result<()>{
 let args:Vec<_>=env::args().collect();
 let pack=Path::new(&args[1]);let output=Path::new(&args[2]);fs::create_dir(output)?;
 let rows:Vec<Value>=serde_json::from_slice(&fs::read(&args[3])?)?;
 for row in rows{
  let id=row["key"].as_str().unwrap();let dir=output.join(id);fs::create_dir(&dir)?;
  let path=dir.join("start.db");let seed=row["seed"].as_u64().unwrap();
  let mut sim=Sim::create_studio(&path,Pack::load(pack)?,seed,5,brain())?;
  let t=sim.pack.start;
  if !row["setup"].is_null(){let p:Primitive=serde_json::from_value(row["setup"].clone())?;ensure!(sim.act_now(1,"setup",vec![p],t)?[0].ok);}
  let before=snap(&sim);let mut arms=vec![];
  for i in 0..2{
   let f=dir.join(format!("branch{}.db",i));sim.fork(&f,None)?;
   let mut s=Sim::open(&f,Pack::load(pack)?,brain())?;ensure!(snap(&s)==before);
   let p:Primitive=serde_json::from_value(row["arms"][i].clone())?;
   let act=s.act_now(1,"226",vec![p],t.plus_minutes(6))?;let after=snap(&s);drop(s);
   let replay=Sim::open(&f,Pack::load(pack)?,brain())?;ensure!(after==snap(&replay));
   ensure!(act.len()==1);arms.push(json!({"ok":act[0].ok,"note":act[0].note,"minutes":act[0].minutes,"after":after}));
  }
  ensure!(before==snap(&sim)); drop(sim);ensure!(before==snap(&Sim::open(&path,Pack::load(pack)?,brain())?));
  println!("{}",json!({"key":id,"seed":seed,"before":before,"arms":arms}));
 }
 Ok(())
}
