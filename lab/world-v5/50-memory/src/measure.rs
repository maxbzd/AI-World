//! Paired observations. The JSON stream is for a local, disposable experiment.
use crate::{cases::{self,Truth},choice::{self,Context,Decision,Mode,Query},memory,stage};
use aiworld_core::sim::Sim;
use anyhow::{Result, ensure, Context as _};
use std::{hint::black_box,time::Instant};

#[derive(PartialEq,Eq,Debug)]
struct Point {
    mode:Mode,context:Context,action:Decision,hit:bool
}

// Verifying the negative control here is deliberately independent of the
// policy. Removing an unseen row must not change even a source ordinal.
fn snapshot(s:&Sim,truth:&Truth,timed:bool) -> Result<Vec<Point>> {
    let at=s.world.now;
    let v=s.world.view(1,at);
    let q=Query::from_view(&v,at,1);
    let start=Instant::now();
    let mut log=s.store.load_events()?;
    let loaded=start.elapsed();
    let start=Instant::now();
    let projection=memory::read(&log,1,at);
    let projected=start.elapsed();
    ensure!(projection.cards.iter().all(|c|c.at<=at));
    let count=log.len();
    log.retain(|(t,e)|*t<=at && !matches!(e,aiworld_core::events::Event::ActionResolved{id,actions,..}
        if *id!=1 && !actions.iter().any(|a|a.effects.iter().any(|(_,d)|matches!(d,aiworld_core::model::Delta::Message{to:1,..})))));
    ensure!(log.len()<count,"missing hidden control");
    ensure!(memory::read(&log,1,at).cards==projection.cards,"invisible input affected projection");
    let expected=projection.cards.iter().filter(|&&c|truth.matches(c)).count();
    ensure!(expected==1,"gold event missing/ambiguous ({expected}): {:?} at {} by {} key {:?} in {:?}",truth.kind,truth.at,truth.from,truth.key,projection.cards);
    let mut modes=choice::MODES;
    let n=(s.world.seed%4) as usize;
    modes.rotate_left(n);
    let mut points=Vec::new();
    for mode in modes {
        let run=|| -> Result<_> {
            let context=choice::retrieve(mode,s,&v,q,&truth.goal,&projection)?;
            let action=choice::decide(q,context);
            Ok((context,action))
        };
        let (context,action)=run()?;
        let hit=context.0.iter().flatten().any(|&c|truth.matches(c));
        if timed {
            let start=Instant::now();
            for _ in 0..5 {ensure!(black_box(run()?)==(context,action),"repeat mismatch")}
            let ns=start.elapsed().as_nanos()/5;
            let expected=truth.decision;
            use Decision::*;
            let stale=matches!(action,Go|Practice|Move) && action!=expected;
            let false_yes=action==Go && expected!=Go;
            let duplicate=matches!(expected,Settle(_)|Stop) && matches!(action,Go|Practice|Move);
            let eligible=matches!(expected,Go|Practice|Move);
            let record=serde_json::json!({
                "mode":format!("{mode:?}"),"action":format!("{action:?}"),"hit":hit,
                "right":action==expected,"eligible":eligible,"stale":stale,
                "false_yes":false_yes,"repeat_proposal":duplicate,
                "ctx_bytes":size_of::<Context>(),"index_bytes":size_of_val(&projection.cards[..]),
                "index_cards":projection.cards.len(),"ns":ns,"load_ns":loaded.as_nanos(),
                "project_ns":projected.as_nanos(),
                "returned":context.0.iter().flatten().count(),
                "first":context.0[0].is_some_and(|c|truth.matches(c))
            });
            print!("{record} ");
        }
        points.push(Point{mode,context,action,hit});
    }
    Ok(points)
}

pub fn series(start:u64,n:u64) -> Result<()> {
    let mut pack=stage::pack()?;
    for seed in start..start+n {
        for days in [1,7,30] {
            for case in cases::ALL {
                let tmp=stage::Scratch::new()?;
                let mut s=stage::build(&tmp.db(),seed,pack)?;
                let truth=cases::arrange(&mut s,case,days)
                    .with_context(||format!("{case:?}, seed {seed}, {days} d"))?;
                print!("{seed} {days} {case:?} {:?} ",truth.decision);
                let before=snapshot(&s,&truth,true)?;
                let digest=s.world.digest();
                let s=stage::reload(s,&tmp.db())?;
                ensure!(digest==s.world.digest(),"world changed on restart");
                ensure!(before==snapshot(&s,&truth,false)?,"retrieval changed on restart");
                println!("OK");
                pack=s.pack;
            }
        }
    }
    Ok(())
}
