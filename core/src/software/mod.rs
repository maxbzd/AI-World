//! Local, declarative software products. A version is data, never executable code.
mod journal;
pub use journal::{Request, call};
use anyhow::{Result, bail, ensure};
use serde::{Serialize, Deserialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap as Map, BTreeSet as Set};
use crate::world::World;

type Id = i64; // native world event sequence
#[derive(Clone, Copy, Debug, Serialize, Deserialize, Eq, PartialEq, Ord, PartialOrd)]
#[serde(rename_all="snake_case")]
pub enum Capability { Count, Sort, Deduplicate }
impl Capability {
    fn apply(self, input: &[i32]) -> Value {
        match self {
            Self::Count => json!(input.len()),
            Self::Sort => { let mut v=input.to_vec(); v.sort_unstable(); json!(v) },
            Self::Deduplicate => { let mut seen=Set::new(); json!(input.iter().copied().filter(|n| seen.insert(*n)).collect::<Vec<_>>()) }
        }
    }
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag="kind", rename_all="snake_case", deny_unknown_fields)]
pub enum Op {
    Create { title:String, private:bool }, Invite { resident:u32 }, Join, Leave,
    Issue { needed:Capability }, Submit { issue:Id, features:Vec<Capability> },
    Review { version:Id, approve:bool }, Preview { version:Id }, Test { version:Id },
    Release { version:Id }, Install { version:Id },
}
impl Op {
    fn minutes(&self) -> i64 { match self {
        Self::Submit{..}=>60, Self::Create{..}|Self::Review{..}|Self::Test{..}=>20,
        Self::Issue{..}|Self::Preview{..}|Self::Release{..}=>10, _=>5
    } }
}
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
#[serde(rename_all="snake_case")]
enum Phase { Proposed, Rejected, Approved, Preview, Tested, Released }
#[derive(Debug, Serialize)]
struct Issue { author:u32, needed:Capability, delivered:Option<Id> }
#[derive(Debug, Serialize)]
struct Version {
    issue:Id, author:u32, base:Option<Id>, features:Set<Capability>, phase:Phase,
    reviewer:Option<u32>, tester:Option<u32>,
}
#[derive(Debug, Serialize)]
struct Project {
    owner:u32, title:String, private:bool, members:Set<u32>, invitations:Set<u32>,
    issues:Map<Id,Issue>, versions:Map<Id,Version>, stable:Option<Id>,
    installed:Map<u32,Id>, labor:Map<u32,i64>,
}
#[derive(Default)]
struct Board { projects:Map<Id,Project>, spent:Map<(i64,u32),i64> }

fn living(w:&World, id:u32)->Result<()> {
    ensure!(w.residents.get(&id).is_some_and(|r|r.alive && !r.real && r.away.is_none()), "resident unavailable");
    Ok(())
}
fn text_ok(s:&str)->bool { !s.trim().is_empty() && s==s.trim() && s.chars().count()<=72 && !s.chars().any(char::is_control) }
impl Board {
    fn apply(&mut self,w:&World, actor:u32, now:i64, seq:Id, project:Id, op:&Op)->Result<()> {
        living(w,actor)?;
        let cost=op.minutes();
        let r=&w.residents[&actor];
        ensure!(r.body.energy >= 15.0+cost as f32/10., "insufficient energy");
        let day=now.div_euclid(1440);
        // Reserve from the native civil day. Sleep, the resident's normal shift, study and
        // actions already in the log aren't another pool of free project time.
        let clock=crate::time::SimTime(now);
        let job=r.occupation.as_ref().map_or_else(
            || if clock.weekday()<5 && r.profession.is_some(){480}else{0},
            |j|j.schedule.minutes(clock));
        let classes=if clock.weekday()<5 && r.studying.is_some(){150}else{0};
        let free=1440-480-job-classes;
        ensure!(self.spent.get(&(day,actor)).copied().unwrap_or(0).saturating_add(cost)<=free,"day exhausted");
        ensure!(!w.paths.get(&actor).and_then(|p|p.booking.as_ref()).is_some_and(|b|
            b.when.0 < now+cost && now < b.when.0+90), "scheduled meeting");
        if let Op::Create{title,private}=op {
            ensure!(project==0 && text_ok(title),"invalid new project");
            self.projects.insert(seq,Project{owner:actor,title:title.clone(),private:*private,
                members:Set::from([actor]),invitations:Set::new(),issues:Map::new(),versions:Map::new(),
                stable:None,installed:Map::new(),labor:Map::from([(actor,cost)])});
        } else {
            let unavailable=if matches!(op,Op::Install{..}){"product unavailable"}else{"project unavailable"};
            let p=self.projects.get_mut(&project).ok_or_else(||anyhow::anyhow!(unavailable))?;
            let member=p.members.contains(&actor);
            let owner=p.owner==actor;
            if p.private && !member && !matches!(op,Op::Install{..})
               && !(p.invitations.contains(&actor) && matches!(op,Op::Join)) { bail!("project unavailable"); }
            match op {
                Op::Invite{resident}=>{
                    ensure!(owner,"project unavailable"); living(w,*resident)?;
                    ensure!(!p.members.contains(resident) && p.invitations.insert(*resident),"already invited or joined");
                }
                Op::Join=>{ensure!(p.invitations.remove(&actor),"project unavailable"); p.members.insert(actor);}
                Op::Leave=>{ensure!(member && !owner,"cannot leave"); p.members.remove(&actor);}
                Op::Issue{needed}=>{
                    ensure!(member,"project unavailable");
                    ensure!(!p.issues.values().any(|i|i.needed==*needed && i.delivered.is_none()),"issue already open");
                    ensure!(!p.stable.is_some_and(|id| p.versions[&id].features.contains(needed)),"already delivered");
                    p.issues.insert(seq,Issue{author:actor,needed:*needed,delivered:None});
                }
                Op::Submit{issue,features}=>{
                    ensure!(member,"project unavailable");
                    ensure!(p.issues.get(issue).is_some_and(|i|i.delivered.is_none()),"issue unavailable");
                    let fs:Set<_>=features.iter().copied().collect();
                    ensure!(fs.len()==features.len() && fs.len()<=3,"invalid capability manifest");
                    p.versions.insert(seq,Version{issue:*issue,author:actor,base:p.stable,features:fs,
                        phase:Phase::Proposed,reviewer:None,tester:None});
                }
                Op::Install{version}=>{
                    ensure!(p.stable==Some(*version),"product unavailable");
                    ensure!(p.installed.insert(actor,*version)!=Some(*version),"already installed");
                }
                Op::Review{version,..}|Op::Preview{version}|Op::Test{version}|Op::Release{version}=>{
                    ensure!(member,"project unavailable");
                    let current=p.stable.and_then(|id|p.versions.get(&id)).map(|v|v.features.clone()).unwrap_or_default();
                    let v=p.versions.get_mut(version).ok_or_else(||anyhow::anyhow!("version unavailable"))?;
                    let i=p.issues.get_mut(&v.issue).ok_or_else(||anyhow::anyhow!("issue unavailable"))?;
                    ensure!(v.base==p.stable && i.delivered.is_none(),"stale proposal");
                    match op {
                        Op::Review{approve,..}=>{
                            ensure!(v.phase==Phase::Proposed && actor!=v.author,"independent review required");
                            if *approve { ensure!(v.features.contains(&i.needed) && current.is_subset(&v.features),"manifest fails issue or drops delivered feature"); }
                            v.reviewer=Some(actor); v.phase=if *approve { Phase::Approved } else { Phase::Rejected };
                        }
                        Op::Preview{..}=>{ensure!(owner && v.phase==Phase::Approved,"preview unavailable");v.phase=Phase::Preview;}
                        Op::Test{..}=>{
                            ensure!(actor!=v.author && v.phase==Phase::Preview,"independent preview test required");
                            let fixture=[3,1,3];
                            for cap in &v.features {
                                let expected=match cap {Capability::Count=>json!(3),Capability::Sort=>json!([1,3,3]),Capability::Deduplicate=>json!([3,1])};
                                ensure!(cap.apply(&fixture)==expected,"preview failed");
                            }
                            v.tester=Some(actor); v.phase=Phase::Tested;
                        }
                        Op::Release{..}=>{ensure!(owner && v.phase==Phase::Tested,"tested preview required");v.phase=Phase::Released;i.delivered=Some(*version);p.stable=Some(*version);}
                        _=>unreachable!()
                    }
                }
                Op::Create{..}=>unreachable!()
            }
            // Only the people who actually worked earn historical credit. An install isn't authorship.
            if !matches!(op,Op::Install{..}|Op::Join|Op::Leave) { *p.labor.entry(actor).or_default()+=cost; }
        }
        *self.spent.entry((day,actor)).or_default()+=cost;
        Ok(())
    }
    fn view(&self,w:&World,actor:u32)->Result<Value>{
        living(w,actor)?;
        let mut work=vec![]; let mut offers=vec![]; let mut products=vec![];
        for (&id,p) in &self.projects {
            if p.invitations.contains(&actor){offers.push(id);}
            if p.members.contains(&actor)||!p.private{
                work.push(json!({"project":id,"title":p.title,"owner":p.owner,"members":p.members.iter().filter(|id|w.residents.get(*id).is_some_and(|r|r.alive && !r.real)).collect::<Vec<_>>(),
                    "issues":p.issues,"versions":p.versions,"labor_minutes":p.labor,"private":p.private}));
            }
            if let Some(v)=p.stable {
                products.push(json!({"product":id,"stable":v,"features":p.versions[&v].features,"installed":p.installed.get(&actor)}));
            }
        }
        Ok(json!({"repositories":work,"invitations":offers,"products":products,"energy":w.residents[&actor].body.energy}))
    }
    fn run(&self,w:&World,actor:u32,product:Id,cap:Capability,input:&[i32])->Result<Value>{
        living(w,actor)?;ensure!(input.len()<=512,"input too long");
        // Resolve only the viewer's installation. Missing product and inaccessible unreleased
        // source are identical externally, including the error wording.
        let Some(v)=self.projects.get(&product).and_then(|p|
            p.installed.get(&actor).and_then(|id|p.versions.get(id))) else { bail!("not installed") };
        ensure!(v.features.contains(&cap),"installed version lacks capability");Ok(cap.apply(input))
    }
}

