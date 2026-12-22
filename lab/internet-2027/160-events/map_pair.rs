// Temporary #156 fixture: a real native business and published map card. Not part of either game path.
use aiworld_core::{events::Event,maps as m,mind::{Brain,CacheMode},mock::MockMind,model::Delta,pack::Pack,sim::Sim};
use anyhow::{Context,Result};
use std::{collections::BTreeMap,path::Path};
fn main()->Result<()>{
 let args:Vec<_>=std::env::args().collect();
 let mut s=Sim::open_saved(Path::new(&args[1]),Pack::load(Path::new("data/world/kyiv-2019"))?,Brain::new(Box::new(MockMind),CacheMode::Record))?;let world="pair160";
 if args[2]=="prepare"{
 let mut districts=BTreeMap::<String,Vec<u32>>::new();
 for r in s.world.residents.values().filter(|r|r.city=="kyiv"&&r.age(s.world.now)>=18&&!r.real){districts.entry(r.district.clone()).or_default().push(r.id);}
 let (district,ids)=districts.iter().max_by_key(|(_,ids)|ids.len()).context("no Kyiv residents")?;let owner=ids[0];let business=s.world.next_business_id();let t=s.world.now;
 let e=Event::Effects{id:owner,cause:"Controlled map fixture".into(),effects:vec![(owner,Delta::FoundBusiness{id:business,name:"Малый зал".into(),archetype:"food_venue".into(),pitch:String::new(),fit:0.5,capital_minor:5000,city:"kyiv".into(),district:district.clone(),target_staff:1,wage_minor:1000})]};s.store.append(t,&e)?;s.world.apply(t,&e);
 let req=m::Request{world_id:world.into(),request_id:"map160".into(),expected_revision:s.world.journal_revision,expected_minute:t.0,actor:owner,business,version:0,action:m::Action::Publish{listing:m::Listing{district:district.clone(),hours:Some(m::Hours{start:0,end:720})}}};m::execute(&mut s,world,req)?;
 }
 println!("{}",m::snapshot(&s,world,"kyiv")?);Ok(())
}
