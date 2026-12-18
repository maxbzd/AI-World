//! Only compiled in a disposable checkout of the three exact pins.
use aiworld_core::{mind::{Brain,CacheMode},mock::MockMind,model::{GodOp,Primitive},sim::Sim,pack::Pack,
support as a,subscriptions as b,payments::{Account,Admission,Basis,Command,Operation,Terms,Viewer}};
use std::path::{Path,PathBuf};
use serde_json::{json,Value};
fn pack()->Pack{Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()}
fn brain()->Brain{Brain::new(Box::new(MockMind),CacheMode::Record)}
fn sim(path:&Path)->Sim{Sim::open_saved(path,pack(),brain()).unwrap()}
fn support(path:&Path,actor:u32,ch:Option<i64>,quote:i64,act:a::Action)->i64{
    let mut d=a::Desk::open(path,&pack(),a::Access::Player(actor)).unwrap();
    let req=a::Request{world_id:d.world_id().into(),request_id:format!("a{}",d.revision()),expected_minute:d.minute(),expected_revision:d.revision(),actor,channel:ch,quote_minor:quote,action:act};
    let r=d.send(req).unwrap();assert!(r.accepted,"{}",r.reason);r.event_refs[0]
}
fn send(path:&Path,who:u32,action:Value,quote:i64,good:bool)->Option<b::Receipt>{
    let mut d=b::Desk::open(path,&pack(),who,true).unwrap();let v=d.inspect().unwrap();
    let r=serde_json::from_value(json!({"world_id":v["world_id"],"request_id":format!("b{}",v["revision"]),"expected_revision":v["revision"],"expected_minute":v["minute"],"actor":who,"quote_minor":quote,"action":action})).unwrap();
    if good{Some(d.send(r).unwrap())}else{assert!(d.send(r).unwrap_err().to_string().contains("insufficient funds"));None}
}
fn go(seed:u64,path:PathBuf){
    let mut s=Sim::create(&path,pack(),seed,12,brain()).unwrap();
    let ids=s.world.alive_ids();let(payer,provider,other)=(ids[0],ids[1],ids[2]);
    let org=s.world.next_business_id();s.god(vec![other],vec![GodOp::SetCash{uah:100_000.}],"joint scenario").unwrap();
    assert!(s.act_now(other,"fictional settlement office",vec![Primitive::StartBusiness{name:"Settlement".into(),archetype:"consulting".into(),pitch:"fictional billing".into(),capital_uah:50_000.}],s.world.now).unwrap()[0].ok);
    s.god(vec![payer],vec![GodOp::SetCash{uah:10.0}],"exact scenario funds").unwrap();let t=s.world.now.0;drop(s);
    // Genuine #129 paid member fee 101; audience is not a family seat.
    let ch=support(&path,provider,None,0,a::Action::Open{service:a::Service::Substack,name:"Synthetic club".into(),member_minor:101,patron_minor:304});
    support(&path,provider,Some(ch),0,a::Action::Promise{title:"July issue".into(),tier:a::Tier::Member,due_minute:t+2*1440});
    let old=support(&path,payer,Some(ch),101,a::Action::Join{tier:a::Tier::Member});let s=sim(&path);
    assert_eq!(s.world.residents[&payer].cash_minor,899);drop(s);
    let offer=send(&path,provider,json!({"kind":"offer","service":"saas","single_minor":800,"family_minor":900,"trial_days":0}),0,true).unwrap().event_ref;
    // Actual #142 hold of 100 (not an imaginary wallet). 899-100=799, so #146 must refuse 800.
    let mut s=sim(&path);let scope="joint146";let terms=Terms{basis_ref:Basis{world_id:scope.into(),kind:"order".into(),id:ch,version:1},
        payer:Account::Resident(payer),recipient:Account::Resident(provider),service:org,currency:"UAH".into(),amount_minor:100,fee_minor:1};
    let mk=|s:&Sim,kind,key:&str|Command{world_id:scope.into(),request_id:key.into(),actor:payer,expected_revision:s.world.journal_revision,expected_minute:s.world.now.0,kind,terms:terms.clone()};
    let admit=|kind|Admission{active_world:scope,actor:payer,allowed:true,available:true,terms:&terms,operation:kind};
    let hold=mk(&s,Operation::Hold,"joint-hold");let h=s.confirm_payment(&admit(hold.kind),hold).unwrap();assert!(h.accepted,"{:?}",h.reason);drop(s);
    let single=json!({"kind":"start","offer":offer,"tier":"single"});send(&path,payer,single.clone(),800,false);
    let mut s=sim(&path);assert_eq!(s.world.residents[&payer].cash_minor,799);let cancel=mk(&s,Operation::Cancel{transaction_id:h.transaction_id.unwrap()},"joint-cancel");
    let c=s.confirm_payment(&admit(cancel.kind),cancel).unwrap();assert!(c.accepted);let credit=s.world.residents[&provider].cash_minor;drop(s);
    let r=send(&path,payer,single,800,true).unwrap();let s=sim(&path);
    let v=Viewer{active_world:scope,actor:payer,allowed:true};let stmt=s.payment_statement(&v,Account::Resident(payer),None,20).unwrap().unwrap();
    assert_eq!((stmt.spendable_minor,stmt.held_minor),(99,0));assert_eq!(s.world.residents[&provider].cash_minor,credit+800);
    assert!(b::access(&s.world,r.event_ref,payer));assert!(!b::access(&s.world,r.event_ref,other));drop(s);
    let d=a::Desk::open(&path,&pack(),a::Access::Player(payer)).unwrap();let av=d.view(Some(ch),0).unwrap();assert_eq!(av["membership"]["period"],old);assert_eq!(av["cash_minor"],99);
    let mut bd=b::Desk::open(&path,&pack(),payer,false).unwrap();let bv=bd.inspect().unwrap();assert_eq!(av["revision"],bv["revision"]);assert_eq!(bv["wallet_minor"],99);
    println!("seed={seed} #129 membership={old} #142 hold={} cancel={} #146 paid={} before=1000 after129=899 held=799 released=899 final=99 due129={} due146={}",h.event_refs[0],c.event_refs[0],r.event_ref,av["membership"]["until"],bv["calendar"][0]["through_exclusive"]);
}
#[test]fn joint_wallet_and_periods(){
    for seed in [14601,14691,14693]{let dir=std::env::temp_dir().join(format!("subs146-{}-{seed}",std::process::id()));std::fs::create_dir(&dir).unwrap();go(seed,dir.join("world.db"));}
}

