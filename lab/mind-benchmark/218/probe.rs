//! Isolated synthetic laboratory process. Never writes to an existing real save.
use aiworld_core::{sim::Sim,pack::Pack,mind::{Brain,CacheMode},mock::MockMind,studio::Founder,model::Primitive};
use anyhow::{Result,ensure}; use serde_json::{Value,json};
use std::{path::Path,io::{self,Read}};
fn brain()->Brain{Brain::new(Box::new(MockMind),CacheMode::Record)}
fn snapshot(s:&Sim)->Value{json!({
 "coffee_leaf":s.pack.classify("coffee cafe").map(|c|&c.id),"clock":s.world.now.0, "date":s.world.now.date_string(),
 "people":s.world.residents.values().map(|r|json!({"id":r.id,"cash":r.cash_minor,"deposit":r.deposit_minor,"loans":r.loans,"items":r.items.len(),"employer":r.employer,"wage":r.wage_minor,"earned_wages":r.life.earned_wages})).collect::<Vec<_>>(),
 "firms":s.world.businesses.values().map(|b|json!({"id":b.id,"open":b.open,"cash":b.cash_minor,"sales":b.sales_month,"stakes":b.stakes,"owner":b.owner,"staff":b.employees,"products":b.products,"closed":b.closed})).collect::<Vec<_>>()
})}
fn main()->Result<()>{
 let args=std::env::args().collect::<Vec<_>>();ensure!(args.len()==4,"PACK db mode");
 let path=Path::new(&args[2]);let pack=||Pack::load(Path::new(&args[1]));let mode=&args[3];
 if mode=="init"{ensure!(!path.exists(),"new database required");let mut s=Sim::create_studio(path,pack()?,21821,4,brain())?;
 s.store.meta_set("studio","pending")?;let mut founders=vec![];
 for id in 1..=4 {let mut p=Founder::from_resident(&s.world.residents[&id],s.world.now);p.name=format!("Ledger {id}");p.real=false;p.age=35;p.cash=90000.;p.city="kyiv".into();p.district=s.studio_districts()[&p.city][0].clone();p.profession=Some("engineer".into());p.occupation=None;p.wage=42000.;founders.push(p);}
 s.start_cast(founders,&format!("{:016x}",s.world.digest()))?;s.store.meta_set("bench218_fictional","seed21821")?;
 } else {let mut s=Sim::open_saved(path,pack()?,brain())?;ensure!(s.store.meta_get("bench218_fictional")?.as_deref()==Some("seed21821"),"not a synthetic bench218 copy");if mode=="step"{let mut body=String::new();io::stdin().take(8193).read_to_string(&mut body)?;ensure!(body.len()<=8192,"too large");let v:Value=serde_json::from_str(&body)?;
 if let Some(days)=v["days"].as_i64(){ensure!((1..=32).contains(&days),"invalid days");s.chunk_days=Some(1);s.prefetch=0;s.run_until(s.world.now.plus_days(days))?;}
 else {let id=u32::try_from(v["who"].as_u64().ok_or_else(||anyhow::anyhow!("missing person"))?)?;let op:Primitive=serde_json::from_value(v["op"].clone())?;s.act_now(id,"scripted bench218",vec![op],s.world.now)?;}
 }else {ensure!(mode=="read","unknown command");}}
 let s=Sim::open_saved(path,pack()?,brain())?;println!("{}",snapshot(&s));Ok(())
}
