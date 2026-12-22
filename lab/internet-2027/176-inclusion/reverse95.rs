//! Test driver exists only in the temporary joined checkout. Replays events of a
//! completed synthetic studio world, never appends to its source.
use aiworld_core::{events::Event, life::Change, model::{Delta,Primitive}, world::World, sim::Sim, mind::{Brain,CacheMode}, mock::MockMind,pack::Pack};
use anyhow::{Result,ensure};
use std::path::Path;
fn main()->Result<()> {
    let args:Vec<_>=std::env::args().collect();ensure!(args.len()==2);
    let source=Path::new(&args[1]);ensure!(source.is_file());
    let s=Sim::open_saved(source,Pack::load(Path::new("data/world/kyiv-2019"))?,Brain::new(Box::new(MockMind),CacheMode::Record))?;
    let guard=s.inclusion_window.expect("wired temporary host");
    let events=s.store.load_events()?; drop(s);
    let mut w=World::default();let mut checked=0;
    for (t,e) in events {
        let target=match &e {
            Event::ActionResolved{id,intent,actions} if intent.starts_with("Без сети · ") && actions.len()==1=>{
                let a=&actions[0]; if let Primitive::Meet{who,..}=a.primitive {
                    if a.ok && a.effects.iter().any(|(i,d)|*i==who && matches!(d,Delta::Life{record} if matches!(record.as_ref(),Change::Busy))) {
                        Some((*id,who,a.minutes))
                    }else{None}
                }else{None}
            },_=>None
        };
        let preceding=target.map(|(_,peer,_)|guard(&w,peer,t,1));
        w.apply(t,&e);
        if let Some((actor,peer,n))=target{
            ensure!(!guard(&w,actor,t,1) && !guard(&w,peer,t,1) && !guard(&w,peer,t.plus_minutes(n-1),1),"participant not protected");
            if preceding==Some(true){checked+=1;println!("{}",serde_json::json!({"actor":actor,"peer":peer,"at":t.0,"minutes":n,"before_free":true,"after_free":false,"last_minute_free":false}));}
        }
    }
    ensure!(checked>0,"no real eligible before/after meeting witness");Ok(())
}
