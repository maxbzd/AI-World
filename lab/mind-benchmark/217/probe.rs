//! Isolated local laboratory binary; links the unmodified pinned game.
use aiworld_core::{sim::Sim,pack::Pack,mind::{Brain,CacheMode},mock::MockMind,
    studio::Founder,model::{Primitive,GodOp,Occupation},life::{field,effective}};
use anyhow::{Result,ensure};
use serde_json::{Value,json};
use std::{io::{self,Read},path::Path};
fn brain()->Brain {Brain::new(Box::new(MockMind),CacheMode::Record)}
fn state(s:&Sim)->Value{
    let rows:Vec<_>=s.world.residents.values().map(|r|{
        let f=field(r);let j=&r.occupation;
        json!({"id":r.id,"title":r.profession,"field":f,"day_shift_minutes":j.as_ref().map(|x|x.schedule.minutes(s.world.now)),
        "skill":effective(&s.world,r,f,s.world.now),"wage":r.wage_minor,"cash":r.cash_minor,
        "energy":r.body.energy,"mood":r.body.mood,"wages_paid":r.life.earned_wages,
        "creator_paid":r.life.earned_creator,"firms_founded":r.life.businesses_founded,"employer":r.employer,
        "project_entries":s.world.projects.for_member(r.id).flat_map(|p|p.entries.iter().map(|e|(&e.author,&e.minutes))).collect::<Vec<_>>()})
    }).collect();
    json!({"clock":s.world.now.0,"seed":s.world.seed,"day":s.world.now.date_string(),"actors":rows,
        "firms":s.world.businesses.values().map(|b|json!([b.id,b.owner,b.cash_minor,b.open])).collect::<Vec<_>>()})
}
fn main()->Result<()>{
    let a=std::env::args().collect::<Vec<_>>();ensure!(a.len()==4,"PACK FILE COMMAND");
    let pack=|| Pack::load(Path::new(&a[1]));let path=Path::new(&a[2]);
    let mut body=String::new();io::stdin().take(64001).read_to_string(&mut body)?;
    ensure!(body.len()<=64000,"test input size");let input:Value=serde_json::from_str(&body)?;
    if a[3]=="init"{
        ensure!(!path.exists(),"requires fresh database");
        let roles=input.as_array().ok_or_else(||anyhow::anyhow!("need roles"))?;
        ensure!((2..=12).contains(&roles.len()),"roster bound");
        let mut s=Sim::create_studio(path,pack()?,21719,roles.len() as u32,brain())?;
        s.store.meta_set("studio","pending")?;
        let mut people=Vec::new();
        for (i,v) in roles.iter().enumerate(){
            let id=i as u32+1;let mut p=Founder::from_resident(&s.world.residents[&id],s.world.now);
            p.name=format!("Resident {id}");p.age=31;p.real=false;p.cash=65000.;p.city="kyiv".into();
            p.district=s.studio_districts()[&p.city][0].clone();p.skill=40.;p.body.energy=70.;p.body.mood=50.;
            ensure!(v["title"].is_null() || v["title"].as_str().is_some_and(|s| !s.trim().is_empty() && s.len()<=160),"invalid fixture title");
            let field_id=v["field"].as_str().filter(|s| !s.is_empty() && s.len()<80).ok_or_else(||anyhow::anyhow!("invalid fixture field"))?;
            p.profession=v["title"].as_str().map(String::from);
            p.occupation=if p.profession.is_some(){Some(Occupation{field:field_id.into(),schedule:serde_json::from_value(v["schedule"].clone())?})}else{None};
            p.wage=v["wage"].as_u64().filter(|&x|x<=1000000).ok_or_else(||anyhow::anyhow!("invalid fictional wage"))? as f64;people.push(p);
        }
        s.start_cast(people,&format!("{:016x}",s.world.digest()))?;
        for (u,v) in [(1,4),(4,1),(10,9),(9,10),(11,9),(9,11),(11,2),(2,11),(10,2),(2,10)]{
            if (u as usize)<=roles.len()&&(v as usize)<=roles.len(){s.god(vec![u],vec![GodOp::SetRelation{with:v,value:0.8}],"scenario: established contact")?;}
        }
    }else if a[3]=="run" {
        let mut s=Sim::open_saved(path,pack()?,brain())?; let mut log=Vec::new();
        let steps=input.as_array().ok_or_else(||anyhow::anyhow!("need steps"))?;
        ensure!(steps.len()<=32,"step bound");
        for step in steps{
            if let Some(d)=step["days"].as_i64(){ensure!((1..=35).contains(&d),"horizon");s.chunk_days=Some(1);s.prefetch=0;s.run_until(s.world.now.plus_days(d))?;continue}
            let id=u32::try_from(step["who"].as_u64().ok_or_else(||anyhow::anyhow!("invalid resident id"))?)?;
            ensure!(s.world.residents.contains_key(&id),"unknown resident");
            let p:Primitive=serde_json::from_value(step["act"].clone())?;
            let actions=s.act_now(id,"217 scripted action",vec![p],s.world.now)?;
            let x=&actions[0];log.push(json!({"who":id,"ok":x.ok,"minutes":x.minutes,"note":x.note,"kind":step["act"]["kind"],"cash_delta":x.cash_delta_for(id)}));
        }
        drop(s);let reopened=Sim::open_saved(path,pack()?,brain())?;
        println!("{}",json!({"state":state(&reopened),"actions":log}));return Ok(())
    }else{ensure!(a[3]=="read","unknown mode");}
    let s=Sim::open_saved(path,pack()?,brain())?;println!("{}",state(&s)); Ok(())
}
