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
            Event::ActionResolved{id,intent,actions} if intent.starts_with("Без сети · ") =>{
                ensure!(actions.len()==1,"unexpected compound offline action");
                let a=&actions[0]; if let Primitive::Meet{who,..}=a.primitive {
                    if !a.ok {ensure!(a.effects.is_empty(),"refused meeting emitted effects");None} else {
                        ensure!(*id!=who && a.minutes>0,"invalid participant or duration");
                        let changed=|src,dst,pos:bool|a.effects.iter().any(|(i,d)|*i==src &&
                            matches!(d,Delta::Relation{with,d} if *with==dst && (if pos {*d>0.0} else {*d<0.0})));
                        let attended=changed(*id,who,true) && changed(who,*id,true);
                        let missed=changed(*id,who,false) && !changed(*id,who,true) && !changed(who,*id,true);
                        ensure!(attended!=missed,"unclassified relationship outcome at {}",t.0);
                        let mut busy:Vec<_>=a.effects.iter().filter_map(|(i,d)|matches!(d,Delta::Life{record} if matches!(record.as_ref(),Change::Busy)).then_some(*i)).collect();
                        let mut expected=vec![*id];if attended{expected.push(who);}
                        busy.sort();expected.sort();ensure!(busy==expected,"wrong Busy parties at {}",t.0);
                        if attended {Some((*id,who,a.minutes))} else {None}
                    }
                }else{None}
            },_=>None
        };
        let preceding=target.map(|(_,peer,_)|guard(&w,peer,t,1));
        w.apply(t,&e);
        if let Some((actor,peer,n))=target{
            ensure!(!guard(&w,actor,t,1) && !guard(&w,peer,t,1) && !guard(&w,actor,t.plus_minutes(n-1),1) && !guard(&w,peer,t.plus_minutes(n-1),1),"participant not protected");
            ensure!(preceding==Some(true),"peer already occupied at {}",t.0);checked+=1;println!("{}",serde_json::json!({"actor":actor,"peer":peer,"at":t.0,"minutes":n,"before_free":true,"after_free":false,"last_minute_free":false}));
        }
    }
    ensure!(checked>0,"no real eligible before/after meeting witness");Ok(())
}
