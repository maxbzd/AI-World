//! Local closed-save adapter. No remote endpoint: the human operator is in explicit
//! intervention mode. A future social client must supply its own authenticated viewer.
use super::*;
use crate::{events::Event,replay::SavedReplay,time::SimTime};
use anyhow::{Context, bail};
use rusqlite::{Connection,OpenFlags,TransactionBehavior,OptionalExtension,params};
use std::path::Path;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world_id: String, pub request_id:String, pub expected_revision:i64, pub change:Change,
}
#[derive(Debug, Serialize)]
pub struct Receipt { pub replayed:bool, pub revision:i64, pub new_role:Option<Role> }
pub enum Read { Operator, Model(Person), Club{viewer:Person,club:Club} }
const INSTANCE: &str = "aliases165_instance_v1";
fn scope(c:&Connection, path:&Path)->Result<Option<String>>{
    // Distinguish copies at different locations AND different worlds restored at one location.
    // Identical byte-for-byte restoration of the original is intentionally the same save.
    let token:Option<String>=c.query_row("SELECT value FROM meta WHERE key=?1",[INSTANCE],|r|r.get(0)).optional()?;
    let Some(token)=token else {return Ok(None)};
    ensure!(token.len()==32 && token.bytes().all(|b|b.is_ascii_hexdigit()),"damaged alias instance");
    let path=path.canonicalize()?;let location=path.to_str().context("invalid world location")?;
    Ok(Some(format!("{token}:{location}")))
}
/// Explicit opt-in binds this closed save; reading a legacy save never migrates it.
pub fn init(path:&Path)->Result<()>{
    let mut c=open(path,true)?; let tx=c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    replay(&tx)?;
    if scope(&tx,path)?.is_none(){
        tx.execute("INSERT INTO meta(key,value) VALUES(?1,lower(hex(randomblob(16))))",[INSTANCE])?;
    }
    tx.commit()?;Ok(())
}
/// Called only on a newly created child, never on export/backup. Old worlds without
/// an experiment marker remain byte-semantically uninitialized (no hidden opt-in).
pub fn rotate_fork(path:&Path)->Result<()> {
    let mut c=Connection::open_with_flags(path,OpenFlags::SQLITE_OPEN_READ_WRITE)?;
    let tx=c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    if scope(&tx,path)?.is_some(){
        tx.execute("UPDATE meta SET value=lower(hex(randomblob(16))) WHERE key=?1",[INSTANCE])?;
    }
    tx.commit()?;Ok(())
}
fn open(path:&Path,write:bool)->Result<Connection>{
    ensure!(std::env::var_os("AIWORLD_LOCAL_ALIASES").as_deref()==Some(std::ffi::OsStr::new("1")), "experiment disabled");
    let c=Connection::open_with_flags(path, if write {OpenFlags::SQLITE_OPEN_READ_WRITE} else {OpenFlags::SQLITE_OPEN_READ_ONLY})?;
    c.busy_timeout(std::time::Duration::from_secs(3))?;
    Ok(c)
}
fn replay(c:&Connection)->Result<(World,i64)> {
    let pending: bool=c.query_row("SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",[],|r|r.get(0))?;
    ensure!(!pending,"roster not confirmed");
    let mut w=World::default(); let mut head=0;
    let mut check=SavedReplay::read(c)?;
    let mut s=c.prepare("SELECT seq,t,kind,payload FROM events ORDER BY seq")?;
    let mut rows=s.query([])?;
    while let Some(row)=rows.next()? {
        let seq=row.get(0)?; let t=SimTime(row.get(1)?);
        let ev:Event=serde_json::from_str(row.get_ref(3)?.as_str()?).with_context(||format!("invalid event {seq}"))?;
        ev.check_alias_row(row.get_ref(2)?.as_str()?)?;
        check.apply(&mut w,seq,t,&ev)?; head=seq;
    }
    check.finish(&mut w)?;
    Ok((w,head))
}
pub fn read(path:&Path,view:Read)->Result<serde_json::Value> {
    let mut c=open(path,false)?; let tx=c.transaction()?;
    let(w,head)=replay(&tx)?;
    let out=match view {
        Read::Operator=>{let(roles,changes)=w.aliases.counts();serde_json::json!({"world_id":scope(&tx,path)?,"revision":head,"roles":roles,"changes":changes})}
        Read::Model(actor)=>serde_json::to_value(w.aliases.own(&w,actor)?)?,
        Read::Club{viewer,club}=>serde_json::to_value(w.aliases.audience(&w,viewer,club)?)?,
    };
    tx.commit()?; Ok(out)
}
pub fn change(path:&Path,actor:Person,cmd:Command)->Result<Receipt>{
    let mut c=open(path,true)?; let tx=c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    ensure!(scope(&tx,path)?.as_ref()==Some(&cmd.world_id),"world mismatch or save not initialized");
    let (w,head)=replay(&tx)?;
    ensure!(w.residents.get(&actor).is_some_and(|r|r.alive && !r.real),"unavailable");
    if let Some(role)=w.aliases.repeated(actor,&cmd.request_id,&cmd.change)? {
        return Ok(Receipt{replayed:true,revision:head,new_role:role});
    }
    ensure!(cmd.expected_revision==head,"stale revision");
    let new_role=if matches!(cmd.change,Change::Adopt{..}) {
        let mut pick=None;
        for _ in 0..8 {
            let n=Role::try_from(tx.query_row("SELECT random() & 9007199254740991",[],|r|r.get::<_,i64>(0))?)?;
            if n>0 && !w.aliases.ever_allocated(n) {pick=Some(n);break}
        }
        if pick.is_none(){bail!("role allocation failed");} pick
    } else {None};
    let f=Fact{actor,request:cmd.request_id,change:cmd.change,new_role};
    w.aliases.check(&w,&f)?;
    let ev=Event::PrivateAlias{fact:f};
    tx.execute("INSERT INTO events(t,kind,subject,payload) VALUES (?1,?2,NULL,?3)",
          params![w.now.0,ev.kind(),serde_json::to_string(&ev)?])?;
    let revision=tx.last_insert_rowid();
    tx.commit()?;
    Ok(Receipt{revision,new_role,replayed:false})
}
