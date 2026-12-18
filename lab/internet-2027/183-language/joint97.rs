// Compile only in the temporary checkout that contains №97 and №114.
use aiworld_core::{catalog::{Language,Scope},mind::{Brain,CacheMode},mock::MockMind,pack::Pack,sim::Sim};
use anyhow::{Result,ensure};
use std::path::Path;
fn main()->Result<()> {
 let args:Vec<_>=std::env::args().collect();
 let s=Sim::open_saved(Path::new(&args[1]),Pack::load(Path::new("data/world/kyiv-2019"))?,Brain::new(Box::new(MockMind),CacheMode::Record))?;
 let scope=Scope::current(&s,"lang183")?;
 let before=s.store.load_events()?;
 for q in ["Твиттер","Твіттер","Twitter","x","Икс","Ікс"] {
   let a=scope.inspect(Language::Ru,Some(q))?;let b=scope.inspect(Language::Uk,Some(q))?;
   ensure!(a.len()==1&&b.len()==1&&a[0].service_key=="x"&&b[0].service_key=="x"
     &&a[0].name==b[0].name&&a[0].purpose!=b[0].purpose);
   println!("{}",serde_json::json!({"q":q,"key":a[0].service_key,"name":b[0].name,"ru":a[0].purpose,"uk":b[0].purpose}));
 }
 ensure!(scope.inspect(Language::Ru,Some("@Twitter"))?.is_empty()&&before==s.store.load_events()?);
 Ok(())
}
