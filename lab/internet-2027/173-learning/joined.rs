#[test]
fn learning173_shared_world() {
    use crate::{learn::{Action as CourseAction,FileOwner,Request},learning::{Op,game},sources::{Access,Admission,Command,Origin,Operation}};
    let mut trial=Trial::new();
    let invite=trial.invite();trial.advance(12);trial.send(2,invite.with(Kind::No));
    assert!(trial.s.world.paths[&1].booking.is_none());
    let now=trial.s.world.now;
    let a=trial.s.act_now(1,"Вымышленная заметка семинара",vec![Primitive::Post{text:"Как в мастерской проверяют копии.".into(),topic:"редактура".into()}],now).unwrap();assert!(a[0].ok);
    let site="173-test";let target=trial.s.own_publication(site,1,trial.s.world.post_count).unwrap();
    trial.advance(40);
    for (actor,op) in [(1,Operation::Attribute{origin:Origin::Primary{subject:3,supports:true}}),(2,Operation::Read)]{
        let rev=trial.s.world.sources.revision();let world=trial.s.world.now;
        let admission=Admission{viewer:Access{active_world:site,actor,public:&|_|true},free_minutes:30,approves:&|_|true};
        let cmd=Command{world_id:site.into(),actor,expected_revision:rev,expected_minute:world.0,request_id:format!("join173-{actor}"),target:target.clone(),payload:op};
        assert!(trial.s.confirm_source(&admission,cmd).unwrap().accepted);trial.advance(60);
    }
    assert!(trial.s.source_path(&Access{active_world:site,actor:2,public:&|_|false},&target).is_err());
    let db=trial.tmp.0.join("world.db");
    let mut accepted=None;let mut busy_days=0;
    for day in 0..8 {
        trial.s.run_until(SimTime(day*1440+1260)).unwrap();
        let owner=FileOwner::open(&db,&pack(),2,true).unwrap();let desk=owner.desk().unwrap();
        let req=Request{actor:2,expected_revision:desk.revision,expected_minute:desk.now_minute,world_id:desk.world_id,request_id:format!("assignment173-{day}"),action:CourseAction::Submit{course:1,module:1,copy:"Свободно: 25".into(),quoted_minor:0}};
        let out=owner.submit(req).unwrap();
        if out.accepted {accepted=out.receipt;break}
        assert_eq!(out.reason,"Busy");busy_days+=1;
    }
    assert!(busy_days>=1,"do not ignore the real first occupied day");
    let graded=accepted.expect("no available course slot in eight evenings");assert_eq!(graded.passed,Some(true));
    let pp=std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    // Trial's pack clears start_cities in memory only, and retains the original disk pack identity.
    let (id,_,_)=game::enable(&db,&pp).unwrap();
    let act=|actor,req:&str,op|{let (w,rev,at)=game::status(&db).unwrap();game::execute(&db,&pp,&w.unwrap(),rev,at,actor,req,op)};
    let source=act(1,"lesson-note",Op::Introduce{learner:2,sourced:true}).unwrap();
    assert!(act(3,"not-mine",Op::Enroll{peer:1,sourced:true,origin:source.seq}).is_err());
    // Same pupil really worked on #134 today. Native busy state must preclude charging a new
    // course; never turn #134's grade, #112's public reading or #65's decline into #173 consent.
    assert!(act(2,"already-busy",Op::Enroll{peer:1,sourced:true,origin:source.seq}).is_err());
    assert!(game::view(&db,&pp,&id,3).unwrap().is_empty());
    assert!(game::view(&db,&pp,&id,2).unwrap().iter().any(|v|v["shared"]==source.seq));
    let s=Sim::open_saved(&db,Pack::load(&pp).unwrap(),mind()).unwrap();assert!(s.world.paths[&1].booking.is_none());
    println!("busy evenings: {busy_days}; #134 receipt: {}; shared: 65 declined; 112 read + revoked view; 134 credited native writing; 173 wrong actor & double occupancy refused; source #{} visible to pupil only",graded.seq,source.seq);
}
