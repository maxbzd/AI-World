//! Disposable baseline R6 regression: two Posts inside one genuine ActionResolved.
use aiworld_core::{mind::{Brain,CacheMode},mock::MockMind,model::Primitive,pack::Pack,sim::Sim};
use anyhow::{Context,Result,ensure};
use std::path::Path;
fn main()->Result<()> {
    let file=std::env::args().nth(1).context("unused destination WORLD.db")?;
    ensure!(!Path::new(&file).exists(),"refuse to replace an existing world");
    let pack=Pack::load(Path::new("data/world/kyiv-2019"))?;
    let mut s=Sim::create(Path::new(&file),pack,115601,32,Brain::new(Box::new(MockMind),CacheMode::Record))?;
    let batch=["Репетиция кружка в субботу","Воскресный показ новых работ"].map(|text|
        Primitive::Post{text:text.into(),topic:"Расписание".into()});
    let actions=s.act_now(1,"Два объявления кружка",batch.into(),s.world.now)?;
    ensure!(actions.len()==2 && actions.iter().all(|a|a.ok));
    ensure!(s.world.posts.len()==2 && s.world.posts[0].id+1==s.world.posts[1].id);
    Ok(())
}
