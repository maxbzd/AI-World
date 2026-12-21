//! Invoke the actual opt-in CLI in a fresh process on independent native game saves.
//! Fixed scenarios measure correctness, not the frequency of natural behavior.
use aiworld_core::{mind::{Brain,CacheMode},mock::MockMind,model::Primitive,pack::Pack,sim::Sim};
use serde_json::{json,Value};
use std::{io::Write,path::{Path,PathBuf},process::{Command,Stdio},time::Instant};
fn pack()->Pack {Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()}
fn brain()->Brain {Brain::new(Box::new(MockMind),CacheMode::Record)}
struct Temp(PathBuf);
impl Drop for Temp {fn drop(&mut self){let _=std::fs::remove_dir_all(&self.0);}}
fn tmp(tag:&str)->Temp {let t=std::env::temp_dir().join(format!("aliases-{}-{tag}",std::process::id()));std::fs::create_dir(&t).unwrap();Temp(t)}
fn native(s:&mut Sim,id:u32,p:Primitive) {
    let a=s.act_now(id,"Локальный тест участия вымышленного жителя",vec![p],s.world.now).unwrap();assert!(a.iter().any(|a|a.ok),"{a:?}");
}
fn prepare(db:&Path,seed:u64) {
    let mut s=Sim::create(db,pack(),seed,5,brain()).unwrap();
    for i in 1..=3 {native(&mut s,1,Primitive::CreateGroup{name:format!("Клуб {i}"),topic:"игра".into()});
        native(&mut s,2,Primitive::JoinGroup{group:i});
    } native(&mut s,3,Primitive::JoinGroup{group:1});
    for author in [1,2] {native(&mut s,author,Primitive::Post{text:"Один текст".into(),topic:"Один заголовок".into()});}
    let paired=&s.world.posts[s.world.posts.len()-2..];
    assert_eq!(paired[0].at,paired[1].at);assert_eq!(paired[0].text,paired[1].text);assert_ne!(paired[0].author,paired[1].author);
}
fn cli(db:&Path,args:&[&str],body:Option<&Value>,on:bool)->Result<Value,String>{
    let mut c=Command::new(env!("CARGO_BIN_EXE_aiworld-aliases"));c.arg("--db").arg(db).args(args).env_remove("AIWORLD_LOCAL_ALIASES");
    if on{c.env("AIWORLD_LOCAL_ALIASES","1");}
    let mut child=c.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().unwrap();
    if let Some(body)=body{write!(child.stdin.take().unwrap(),"{}",body).unwrap();}
    let r=child.wait_with_output().unwrap(); if !r.status.success(){return Err(String::from_utf8_lossy(&r.stderr).into_owned())}
    Ok(serde_json::from_slice(&r.stdout).unwrap())
}
fn status(d:&Path)->Value{cli(d,&["status"],None,true).unwrap()}
fn read(d:&Path,viewer:&str,club:&str)->Result<Value,String>{cli(d,&["club","--viewer",viewer,"--club",club],None,true)}
fn env(d:&Path,key:&str,change:Value)->Value{let v=status(d);json!({"world_id":v["world_id"],"expected_revision":v["revision"],"request_id":key,"change":change})}
fn act(d:&Path,id:&str,v:&Value)->Result<Value,String>{cli(d,&["act","--actor",id],Some(v),true)}
fn send(d:&Path,id:&str,key:&str,ch:Value)->Value{act(d,id,&env(d,key,ch)).unwrap()}
fn role(d:&Path,id:&str,club:u32,nick:&str)->u64{send(d,id,&format!("adopt-{club}"),json!({"kind":"adopt","club":club,"nick":nick}))["new_role"].as_u64().unwrap()}
fn card(list:&Value,r:u64)->&Value{list.as_array().unwrap().iter().find(|x|x["role"]==r).unwrap()}
fn link(a:u64,b:u64,on:bool)->Value{json!({"kind":"disclose","left":a,"right":b,"on":on})}
fn case(seed:u64){
    let timer=Instant::now();let root=tmp(&seed.to_string());let db=root.0.join("world.db");let d=db.as_path();prepare(d,seed);
    assert!(cli(d,&["status"],None,false).unwrap_err().contains("disabled"));
    assert!(status(d)["world_id"].is_null());
    let base=cli(d,&["init"],None,true).unwrap();assert_eq!(base,status(d));
    assert_eq!(cli(d,&["init"],None,true).unwrap(),base);assert_eq!(base["roles"],0);assert_eq!(read(d,"3","1").unwrap(),json!([]));
    let nick="Одинаковый ник";let a=role(d,"1",1,nick); let b=role(d,"1",2,nick);let c=role(d,"1",3,nick);let peer=role(d,"2",1,nick);
    assert_eq!([a,b,c,peer].into_iter().collect::<std::collections::BTreeSet<_>>().len(),4);
    let v=read(d,"2","1").unwrap();assert_eq!(v.as_array().unwrap().len(),2);
    // Actual personal-photo storage used by the native R6 server (/api/photo).
    // A correctly encoded 2x2 solid RGB PNG; no external image or human face.
    const MATCHING_PNG:&[u8]=&[137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82,0,0,0,2,0,0,0,2,8,2,0,0,0,253,212,154,115,0,0,0,22,73,68,65,84,120,156,99,148,14,93,192,192,192,192,196,192,192,192,192,192,0,0,12,101,1,20,45,181,22,157,0,0,0,0,73,69,78,68,174,66,96,130];
    let photos=root.0.join("photos");std::fs::create_dir(&photos).unwrap();
    for id in [1,2] {std::fs::write(photos.join(format!("{id}.png")),MATCHING_PNG).unwrap();}
    assert_eq!(std::fs::read(photos.join("1.png")).unwrap(),std::fs::read(photos.join("2.png")).unwrap());
    assert_eq!(read(d,"2","1").unwrap(),v,"identical files must not change the audience projection");
    assert_eq!(status(d),json!({"world_id":base["world_id"],"revision":base["revision"].as_i64().unwrap()+4,"roles":4,"changes":4}));

    for card in v.as_array().unwrap(){assert_eq!(card.as_object().unwrap().len(),3);assert_eq!(card["nick"],nick);assert_eq!(card["endorsements"],0);assert!(card.get("linked_roles").is_none());}
    for (k,value) in [("image",json!("identical.png")),("text",json!("Один текст")),("at_minute",json!(1)),("snapshot",json!({"id":1})),("account_id",json!(1))] {
        let mut ch=json!({"kind":"adopt","club":1,"nick":nick});ch[k]=value;
        let packet=env(d,"spoof",ch);let before=status(d);assert!(act(d,"3",&packet).is_err());assert_eq!(status(d),before);
    }
    let deny=env(d,"foreign",link(a,peer,true));assert!(act(d,"2",&deny).is_err());
    assert!(read(d,"5","1").is_err());assert!(read(d,"3","2").is_err());
    let cross=env(d,"cross",json!({"kind":"endorse","from":peer,"to":b,"on":true}));assert!(act(d,"2",&cross).is_err());
    let good=env(d,"thumb",json!({"kind":"endorse","from":peer,"to":a,"on":true}));
    let first=act(d,"2",&good).unwrap(); assert_eq!(act(d,"2",&good).unwrap()["replayed"],true);
    assert_eq!(status(d)["revision"],first["revision"]);assert_eq!(card(&read(d,"2","1").unwrap(),a)["endorsements"],1);
    assert_eq!(card(&read(d,"2","2").unwrap(),b)["endorsements"],0);
    let mut bad=good.clone();bad["change"]["on"]=json!(false);assert!(act(d,"2",&bad).unwrap_err().contains("conflict"));
    bad["request_id"]=json!("stale");assert!(act(d,"2",&bad).unwrap_err().contains("stale"));
    send(d,"1","ab",link(a,b,true));send(d,"1","bc",link(b,c,true));
    assert_eq!(card(&read(d,"2","1").unwrap(),a)["linked_roles"],json!([b]));
    assert!(card(&read(d,"3","1").unwrap(),a).get("linked_roles").is_none());
    let own=cli(d,&["own","--actor","1"],None,true).unwrap();
    let mut bc=[a,c];bc.sort();
    let row=|club:u32,role:u64,endorsements:u32,links:Value| json!({"club":club,"card":{"role":role,"nick":nick,"endorsements":endorsements,"linked_roles":links}});
    let mut expected=vec![row(1,a,1,json!([b])),row(2,b,0,json!(bc)),row(3,c,0,json!([b]))];expected.sort_by_key(|v|v["card"]["role"].as_u64().unwrap());
    assert_eq!(own,json!(expected));
    assert_eq!(cli(d,&["own","--actor","2"],None,true).unwrap(),json!([{"club":1,"card":{"role":peer,"nick":nick,"endorsements":0}}]));
    assert_eq!(cli(d,&["own","--actor","3"],None,true).unwrap(),json!([]));

    send(d,"1","revoke",link(a,b,false));assert!(card(&read(d,"2","1").unwrap(),a).get("linked_roles").is_none());
    let stable=read(d,"2","1").unwrap();let other=root.0.join("other.db");prepare(&other,seed);cli(&other,&["init"],None,true).unwrap();
    assert!(act(&other,"2",&good).unwrap_err().contains("world mismatch"));assert_eq!(status(&other)["roles"],0);
    let mut s=Sim::open_saved(d,pack(),brain()).unwrap();assert_eq!(s.world.aliases.counts(),(4,8));
    assert_eq!(serde_json::to_value(s.world.aliases.audience(&s.world,2,1).unwrap()).unwrap(),stable);
    native(&mut s,1,Primitive::LeaveGroup{group:2});native(&mut s,1,Primitive::JoinGroup{group:2});drop(s);
    assert_eq!(read(d,"2","2").unwrap(),json!([]));assert!(card(&read(d,"2","3").unwrap(),c).get("linked_roles").is_none());
    let replacement=send(d,"1","adopt-again",json!({"kind":"adopt","club":2,"nick":nick}))["new_role"].as_u64().unwrap();assert_ne!(replacement,b);
    let last=status(d);
    // A corrupt duplicate is not an idempotent API retry: all real load paths must reject it.
    let damaged=root.0.join("damaged.db");
    {let source=rusqlite::Connection::open(d).unwrap();source.execute("VACUUM INTO ?1",[damaged.to_str().unwrap()]).unwrap();}
    {let cx=rusqlite::Connection::open(&damaged).unwrap();
     assert_eq!(cx.execute("INSERT INTO events(t,kind,subject,payload) SELECT t,kind,subject,payload FROM events WHERE kind='private_alias' ORDER BY seq DESC LIMIT 1",[]).unwrap(),1);}
    assert!(cli(&damaged,&["status"],None,true).is_err());assert!(Sim::open_saved(&damaged,pack(),brain()).is_err());
    assert!(Sim::open(&damaged,pack(),brain()).is_err());
    // A new independent world in the same file path cannot accept a queued command from its predecessor.
    std::fs::rename(d,root.0.join("original.db")).unwrap();prepare(d,seed);let replacement_world=cli(d,&["init"],None,true).unwrap();
    let mut queued=good.clone();queued["expected_revision"]=replacement_world["revision"].clone();
    assert_ne!(replacement_world["world_id"],base["world_id"]);assert!(act(d,"2",&queued).unwrap_err().contains("world mismatch"));
    println!("seed={seed} initial_seq={} final_seq={} active_roles={} accepted={} elapsed_ms={} db_bytes={}",base["revision"],last["revision"],last["roles"],last["changes"],timer.elapsed().as_millis(),std::fs::metadata(root.0.join("original.db")).unwrap().len());
}
#[test] fn primary_and_repeat(){case(16501);case(16501);case(16509);}
#[test] fn independent_holdouts(){case(16531);case(16547);}


#[test]
fn fork_is_distinct_while_backup_at_original_location_can_resume() {
    let dir=tmp("fork");let d=dir.0.join("world.db");prepare(&d,16553);
    cli(&d,&["init"],None,true).unwrap();let a=role(&d,"1",1,"Начало");
    let child=dir.0.join("branch.db");{let sim=Sim::open_saved(&d,pack(),brain()).unwrap();sim.fork(&child,None).unwrap();}
    // Same seed, different actions, equal revisions.
    send(&d,"1","original",json!({"kind":"rename","role":a,"nick":"Исходник"}));
    send(&child,"1","branch",json!({"kind":"rename","role":a,"nick":"Ветка"}));
    let old=env(&d,"later",json!({"kind":"rename","role":a,"nick":"Следующий"}));
    assert_eq!(old["expected_revision"],status(&child)["revision"]);
    let backup=dir.0.join("backup.db");
    {let c=rusqlite::Connection::open(&d).unwrap();c.execute("VACUUM INTO ?1",[backup.to_str().unwrap()]).unwrap();}
    std::fs::rename(&d,dir.0.join("retained.db")).unwrap();std::fs::rename(&child,&d).unwrap();
    let moved=status(&d);assert_ne!(moved["world_id"],old["world_id"]);assert_eq!(moved["revision"],old["expected_revision"]);
    assert!(act(&d,"1",&old).unwrap_err().contains("world mismatch"));assert_eq!(card(&read(&d,"2","1").unwrap(),a)["nick"],"Ветка");
    std::fs::rename(&d,&child).unwrap();std::fs::rename(&backup,&d).unwrap();
    assert_eq!(status(&d)["world_id"],old["world_id"]);assert!(act(&d,"1",&old).is_ok());
    // Metadata mismatches touching the new private type are rejected by all reload paths.
    for (id,from,to) in [("public-as-private","born","private_alias"),("private-as-public","private_alias","reflected")] {
        let bad=dir.0.join(format!("{id}.db"));
        {let c=rusqlite::Connection::open(&d).unwrap();c.execute("VACUUM INTO ?1",[bad.to_str().unwrap()]).unwrap();}
        {let cx=rusqlite::Connection::open(&bad).unwrap();assert_eq!(cx.execute("UPDATE events SET kind=?1 WHERE seq=(SELECT min(seq) FROM events WHERE kind=?2)",[to,from]).unwrap(),1);}
        assert!(cli(&bad,&["status"],None,true).is_err());assert!(Sim::open(&bad,pack(),brain()).is_err());assert!(Sim::open_saved(&bad,pack(),brain()).is_err());
    }
    // Leave legacy non-alias kind handling exactly as on the original base.
    {let cx=rusqlite::Connection::open(&d).unwrap();cx.execute("UPDATE events SET kind='legacy_non_alias_label' WHERE seq=2",[]).unwrap();}
    assert!(Sim::open_saved(&d,pack(),brain()).is_ok());assert!(cli(&d,&["status"],None,true).is_ok());
}
