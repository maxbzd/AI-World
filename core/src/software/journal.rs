use super::*;
use crate::{events::Event, model::{Delta,Stat}, replay::SavedReplay, time::SimTime};
use anyhow::Context;
use rusqlite::{params, Connection, OpenFlags, TransactionBehavior};
use std::{hash::{Hash,Hasher}, path::Path, time::Duration};

const CAUSE:&str="software_137_v1";
#[derive(Debug,Deserialize)]
#[serde(tag="method",rename_all="snake_case",deny_unknown_fields)]
pub enum Request {
    View{actor:u32},
    Run{scope:String,actor:u32,product:Id,capability:Capability,input:Vec<i32>},
    Act{scope:String,actor:u32,request_id:String,expected_revision:Id,project:Id,op:Op},
}
#[derive(Debug)]
struct Past{actor:u32,project:Id,op:Op,seq:i64}
fn native(actor:u32,cost:i64)->Event{
    Event::Effects{id:actor,cause:CAUSE.into(),effects:vec![(actor,Delta::Stat{stat:Stat::Energy,d:-(cost as f32)/10.0})]}
}
// A freshness guard for the selected local save, not account authentication or a new world id.
fn guard(path:&Path,header:&str)->Result<String>{
    let mut h=std::collections::hash_map::DefaultHasher::new();
    path.canonicalize()?.hash(&mut h);header.hash(&mut h);
    let meta=path.metadata()?;
    #[cfg(unix)] {use std::os::unix::fs::MetadataExt; meta.ino().hash(&mut h);meta.dev().hash(&mut h);}
    if let Ok(t)=meta.created(){t.hash(&mut h);}
    Ok(format!("local:{:016x}",h.finish()))
}
fn key_ok(k:&str)->bool{(1..=80).contains(&k.len()) && k.bytes().all(|b|b.is_ascii_alphanumeric()||b"_.:-".contains(&b))}
fn load(tx:&Connection)->Result<(World,Board,Id,Map<String,Past>)>{
    let mut world=World::default();let mut board=Board::default();let mut seen=Map::new();
    let mut replay=SavedReplay::read(tx)?;let mut rev=0;
    let tbl:bool=tx.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='software_137_data')",[],|r|r.get(0))?;
    let mut st=tx.prepare(if tbl{
        "SELECT e.seq,e.t,e.kind,e.subject,e.payload,d.request,d.project,d.op FROM events e LEFT JOIN software_137_data d ON e.seq=d.seq ORDER BY e.seq"
    }else{"SELECT seq,t,kind,subject,payload,NULL,NULL,NULL FROM events ORDER BY seq"})?;
    let mut rows=st.query([])?;
    while let Some(row)=rows.next()?{
        rev=row.get(0)?;let t=SimTime(row.get(1)?);let kind:String=row.get(2)?;let subject:Option<u32>=row.get(3)?;
        let ev:Event=serde_json::from_str(row.get_ref(4)?.as_str()?)?;
        let request:Option<String>=row.get(5)?;
        if let Event::Effects{id,cause,..}=&ev && cause==CAUSE{
            let key=request.context("missing private software attachment")?;
            let project:i64=row.get(6)?;let op:Op=serde_json::from_str(row.get_ref(7)?.as_str()?)?;
            ensure!(key_ok(&key)&&subject==Some(*id)&&kind=="effects"&&ev==native(*id,op.minutes()),"invalid software receipt");
            board.apply(&world,*id,t.0,rev,project,&op).with_context(||format!("invalid software transition #{rev}"))?;
            ensure!(seen.insert(key,Past{actor:*id,project,op,seq:rev}).is_none(),"duplicate receipt");
        }else{
            ensure!(request.is_none(),"attachment on unrelated event");
            if let Event::ActionResolved{id,actions,..}=&ev{
                let v=board.spent.entry((t.0.div_euclid(1440),*id)).or_default();
                for a in actions.iter().filter(|a|a.ok){*v=v.saturating_add(a.minutes.max(0));}
            }
        }
        replay.apply(&mut world,rev,t,&ev)?;
    }
    replay.finish(&mut world)?;
    if tbl {let n:i64=tx.query_row("SELECT count(*) FROM software_137_data",[],|r|r.get(0))?;ensure!(n==seen.len() as i64,"orphaned software attachment");}
    Ok((world,board,rev,seen))
}
/// Trusted local player/operator entrypoint. Normal world reads never create module state.
pub fn call(path:&Path,req:Request)->Result<Value>{
    let write=matches!(&req,Request::Act{..});
    let flags=if write{OpenFlags::SQLITE_OPEN_READ_WRITE}else{OpenFlags::SQLITE_OPEN_READ_ONLY};
    let mut cn=Connection::open_with_flags(path,flags|OpenFlags::SQLITE_OPEN_NO_MUTEX)?;
    cn.busy_timeout(Duration::from_secs(5))?;
    let tx=cn.transaction_with_behavior(if write{TransactionBehavior::Immediate}else{TransactionBehavior::Deferred})?;
    let pending:bool=tx.query_row("SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",[],|r|r.get(0))?;
    ensure!(!pending,"pending roster");
    let header:String=tx.query_row("SELECT payload FROM events WHERE seq=1",[],|r|r.get(0))?;
    let sc=guard(path,&header)?;
    let (w,mut b,rev,seen)=load(&tx)?;
    let result=match req{
        Request::View{actor}=>{let mut v=b.view(&w,actor)?;v["scope"]=json!(sc);v["revision"]=json!(rev);v["at_minute"]=json!(w.now.0);v}
        Request::Run{scope,actor,product,capability,input}=>{ensure!(scope==sc,"wrong save");json!({"value":b.run(&w,actor,product,capability,&input)?,"revision":rev})}
        Request::Act{scope,actor,request_id,expected_revision,project,op}=>{
            ensure!(scope==sc,"wrong save");ensure!(key_ok(&request_id),"invalid request id");living(&w,actor)?;
            let (seq,replayed)=if let Some(old)=seen.get(&request_id){
                ensure!(old.actor==actor && old.project==project && old.op==op,"request id already bound");(old.seq,true)
            }else{
                ensure!(expected_revision==rev,"stale revision");let seq=rev.checked_add(1).context("revision exhausted")?;
                b.apply(&w,actor,w.now.0,seq,project,&op)?;
                let ev=native(actor,op.minutes());
                tx.execute("INSERT INTO events(t,kind,subject,payload) VALUES (?1,?2,?3,?4)",params![w.now.0,ev.kind(),ev.subject(),serde_json::to_string(&ev)?])?;
                ensure!(tx.last_insert_rowid()==seq,"sequence mismatch");
                tx.execute_batch("CREATE TABLE IF NOT EXISTS software_137_data(seq INTEGER PRIMARY KEY, request TEXT NOT NULL UNIQUE, project INTEGER NOT NULL, op TEXT NOT NULL)")?;
                tx.execute("INSERT INTO software_137_data(seq,request,project,op) VALUES (?1,?2,?3,?4)",params![seq,request_id,project,serde_json::to_string(&op)?])?;
                (seq,false)
            };
            json!({"accepted":true,"event_seq":seq,"revision":if replayed{rev}else{seq},"replayed":replayed,"cost_minutes":op.minutes(),"debited_now_minutes":if replayed{0}else{op.minutes()},"amount_minor":0,"labor_scope":"software_daily_budget","native_clock_advanced_minutes":0})
        }
    };
    tx.commit()?;Ok(result)
}

