use aiworld_core::{sim::Sim, pack::Pack, mind::{Brain, CacheMode}, mock::MockMind, model::Primitive, bench215_search, time::SimTime};
use anyhow::{Result, ensure};
use std::{env, path::Path};
use serde_json::{json,Value};

fn brain() -> Brain { Brain::new(Box::new(MockMind),CacheMode::Replay) }
fn measure(s:&Sim,start:i64)->Result<Value>{
    let lookup=|actor, offset, key:&str|->Result<Vec<String>>{
        let t=SimTime(start+offset);
        bench215_search(&s.store,&s.world,&s.world.view(actor,t),t,key)
    };
    let a=lookup(1,5,"saffron215")?;
    let p=lookup(3,5,"saffron215")?;
    let early=lookup(2,0,"saffron215")?;
    let recv=lookup(2,5,"saffron215")?;
    let year=lookup(2,525600,"saffron215")?;
    let no=lookup(2,5,"absent215")?;
    ensure!(!a.is_empty() && !recv.is_empty() && !year.is_empty() && early.is_empty() && p.is_empty() && no.is_empty(),"recall boundary mismatch");
    Ok(json!({"sender":a,"recipient":recv,"other":p,"before_delivery":early,"absence":no,"year_later_clock_only":year}))
}
fn main()->Result<()> {
    let args:Vec<_>=env::args().collect();
    ensure!(args.len()==3,"usage: bench215 PACK NEW_DB");
    let path=Path::new(&args[2]);ensure!(!path.exists(),"synthetic DB must not exist");
    let pack=|| Pack::load(Path::new(&args[1]));
    let mut s=Sim::create(path,pack()?,215,3,brain())?;
    let start=s.world.now.0;
    let result=s.act_now(1,"notify",vec![Primitive::Message{to:2,text:"saffron215: library moved".into()}],SimTime(start+1))?;
    ensure!(result.len()==1 && result[0].ok,"message not delivered");
    let before=measure(&s,start)?;drop(s);
    let after=measure(&Sim::open_saved(path,pack()?,brain())?,start)?;
    ensure!(before==after,"reopen mismatch");
    println!("{}",json!({"actor":"rules","environment":"core","seed":215,"same_on_reopen":true,"lookups":before}));
    Ok(())
}
