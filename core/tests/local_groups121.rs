use aiworld_core::{
    local_groups::io,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};
static ID: AtomicU32 = AtomicU32::new(0);
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn fresh() -> (Temp, PathBuf, Sim) {
    let p = std::env::temp_dir().join(format!(
        "aiworld121-{}-{}",
        std::process::id(),
        ID.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir(&p).unwrap();
    let f = p.join("world.db");
    let pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    let sim = Sim::create(
        &f,
        pack,
        121212,
        18,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap();
    (Temp(p), f, sim)
}
fn req(db: &Path, a: u32, key: &str, op: Value) -> Value {
    let v = io::view(db, 0).unwrap();
    json!({"world":v["world"],"revision":v["revision"],"actor":a,"key":key,"action":op})
}
fn act(db: &Path, v: Value) -> anyhow::Result<Value> {
    io::act(db, serde_json::from_value(v)?)
}
fn found(db: &Path) -> Value {
    req(
        db,
        1,
        "create",
        json!({"op":"found","name":"Клуб","surface":"facebook","topic":"garden"}),
    )
}
#[test]
fn duplicate_is_idempotent_and_stale_simulation_fails_closed() {
    let (_d, f, mut sim) = fresh();
    io::switch(&f, true).unwrap();
    let r = found(&f);
    let v = act(&f, r.clone()).unwrap();
    assert_eq!(v["event"], 20);
    assert_eq!(v["event_refs"][0]["seq"], v["revision"]);
    assert_eq!(v["accepted"], true);
    assert_eq!(act(&f, r).unwrap()["replayed"], true);
    assert!(sim.run_until(SimTime(1440)).is_err());
    assert_eq!(io::view(&f, 0).unwrap()["revision"], 20);
}
#[test]
fn old_save_needs_no_migration_to_view() {
    let (_d, f, _) = fresh();
    let v = io::view(&f, 0).unwrap();
    assert_eq!(v["enabled"], false);
    let c = Connection::open(&f).unwrap();
    let n: i64 = c
        .query_row(
            "select count(*) from meta where key like 'local121.%'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(n, 0);
}
#[test]
fn privacy_fail_closed_corrupt_subject_or_cost() {
    let (_d, f, _) = fresh();
    io::switch(&f, true).unwrap();
    act(&f, found(&f)).unwrap();
    let c = Connection::open(&f).unwrap();
    c.execute("update events set subject=1 where kind='local121'", [])
        .unwrap();
    assert!(io::view(&f, 1).is_err());
    c.execute("update events set subject=null,payload=json_set(payload,'$.record.spent',321) where kind='local121'",[]).unwrap();
    assert!(io::view(&f, 1).is_err());
}
#[test]
fn changed_request_key_or_foreign_world_is_not_an_ack() {
    let (d, f, sim) = fresh();
    io::switch(&f, true).unwrap();
    let r = found(&f);
    act(&f, r.clone()).unwrap();
    let other = d.0.join("other.db");
    sim.fork(&other, None).unwrap();
    assert!(act(&other, r.clone()).is_err());
    let mut changed = r;
    changed["action"]["name"] = json!("Другое");
    assert!(act(&f, changed).is_err());
}

#[test]
fn corrupt_flag_or_identity_is_not_a_silent_feature_toggle() {
    let (_d,f,mut sim)=fresh();
    io::switch(&f,true).unwrap();
    let c=Connection::open(&f).unwrap();
    c.execute("update meta set value='x' where key='local121.on'",[]).unwrap();
    assert!(io::view(&f,1).is_err());
    assert!(io::switch(&f,true).is_err());
    c.execute("update meta set value='1' where key='local121.on'",[]).unwrap();
    c.execute("delete from meta where key='local121.scope'",[]).unwrap();
    assert!(sim.run_until(SimTime(1440)).is_err());
    assert!(io::switch(&f,true).is_err());
}
#[test]
fn disabling_does_not_let_an_old_simulation_overwrite_new_history(){
    let (_d,f,mut sim)=fresh(); io::switch(&f,true).unwrap();
    act(&f,found(&f)).unwrap(); io::switch(&f,false).unwrap();
    assert!(sim.run_until(SimTime(1440)).is_err());
    assert_eq!(io::view(&f,0).unwrap()["revision"],20);
}

#[test]
fn attendance_checks_entire_interval_budget_and_actual_presence() {
    use aiworld_core::{local_groups::{Ledger,Request},life::Booking,model::{Primitive,ResolvedAction},world::World};
    let (_d,_f,mut sim)=fresh();
    let w=&mut sim.world;
    let mut seq=19i64;
    fn prepare(w:&mut World,seq:&mut i64,at:i64,op:Value)->i64{
        *seq+=1;
        let r=Request{actor:1,world:"0123456789abcdef0123456789abcdef".into(),key:format!("u{seq}"),revision:*seq-1,action:serde_json::from_value(op).unwrap()};
        let v=Ledger::proposed(w,at,*seq,&r).unwrap();Ledger::apply(w,at,&v);*seq
    }
    let now=w.now.0;
    let g=prepare(w,&mut seq,now,json!({"op":"found","name":"Дежурство","topic":"garden","surface":"vk"}));
    let begin=now+530; // Tuesday 08:50, a 45-minute appointment overlaps the 09:00 shift.
    let m=prepare(w,&mut seq,now,json!({"op":"plan","club":g,"task":"Полив","slots":[[begin,"park"],[begin+1440,"library"]],"minutes":45,"fee":90,"offline_board":false}));
    prepare(w,&mut seq,now,json!({"op":"vote","meeting":m,"slot":0}));
    prepare(w,&mut seq,now,json!({"op":"confirm","meeting":m}));
    prepare(w,&mut seq,now,json!({"op":"respond","meeting":m,"reply":"yes"}));
    let r=Request{actor:1,world:"0123456789abcdef0123456789abcdef".into(),key:"enter".into(),revision:seq,action:serde_json::from_value(json!({"op":"arrive","meeting":m})).unwrap()};
    let arrives=|w:&World,t|Ledger::proposed(w,t,seq+1,&r);
    let person=w.residents.get_mut(&1).unwrap();
    person.cash_minor=90;person.profession=Some("teacher".into());assert!(arrives(w,begin).is_err());
    w.residents.get_mut(&1).unwrap().profession=None;
    w.residents.get_mut(&1).unwrap().cash_minor=89;assert!(arrives(w,begin).is_err());
    w.residents.get_mut(&1).unwrap().cash_minor=90;
    w.residents.get_mut(&1).unwrap().deployed=true;assert!(arrives(w,begin).is_err());
    w.residents.get_mut(&1).unwrap().deployed=false;
    w.paths.entry(1).or_default().booking=Some(Booking{host:1,guest:2,when:SimTime(begin+44),place:"club".into()});
    assert!(arrives(w,begin).is_err());
    w.paths.get_mut(&1).unwrap().booking.as_mut().unwrap().when=SimTime(begin+45);
    assert!(arrives(w,begin-1).is_err());assert!(arrives(w,begin+1).is_err());assert!(arrives(w,begin).is_ok());
    let mut action=ResolvedAction::new(Primitive::Say{to:2,text:"Привет".into()});action.ok=true;action.minutes=2;
    w.local121.native_action(1,begin-1,&[action]);
    assert!(arrives(w,begin).is_err());assert_eq!(w.residents[&1].cash_minor,90);
}


#[test]
fn founding_does_not_clear_native_time_already_spent(){
    use aiworld_core::{local_groups::{Ledger,Request},model::{Primitive,ResolvedAction}};
    let (_d,_f,mut sim)=fresh(); let w=&mut sim.world; let t=w.now.0;
    w.residents.get_mut(&1).unwrap().profession=None;
    let mut native=ResolvedAction::new(Primitive::Say{to:2,text:"Давняя договорённость".into()});
    native.ok=true; native.minutes=10; w.local121.native_action(1,t,&[native]);
    let scope="0123456789abcdef0123456789abcdef";
    for (seq,op) in [(20,json!({"op":"found","name":"Соседи","topic":"garden","surface":"vk"})),
        (21,json!({"op":"plan","club":20,"task":"Уборка","slots":[[t+5,"park"],[t+20,"library"]],"minutes":15,"fee":0,"offline_board":false})),
        (22,json!({"op":"vote","meeting":21,"slot":0})),(23,json!({"op":"confirm","meeting":21})),
        (24,json!({"op":"respond","meeting":21,"reply":"yes"}))] {
        let r=Request{actor:1,world:scope.into(),key:format!("q{seq}"),revision:seq-1,action:serde_json::from_value(op).unwrap()};
        let v=Ledger::proposed(w,t+1,seq,&r).unwrap(); Ledger::apply(w,t+1,&v);
    }
    let r=Request{actor:1,world:scope.into(),key:"arrive".into(),revision:24,action:serde_json::from_value(json!({"op":"arrive","meeting":21})).unwrap()};
    let msg=Ledger::proposed(w,t+5,25,&r).unwrap_err().to_string();
    assert!(msg.contains("Уже занято действием"),"{msg}");
}
