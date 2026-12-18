"""Run only from an otherwise clean DETACHED disposable worktree of the #149 candidate."""
from pathlib import Path
import subprocess as sp,shutil
A="1e15f11a5828f6fb6c096de9e5dc39e878a6a0e1";K="185d2e669735f689c3be99d30d9b14a8d69ce14c";C="cd23bcaf005d18948f0334483646df6242bb8901"
def git(*args):return sp.check_output(["git",*args],text=True)
def replace(f,old,new):
    p=Path(f);s=p.read_text();assert s.count(old)==1,(f,old);p.write_text(s.replace(old,new))
def at(f,key,addition):replace(f,key,addition+"\n"+key)
def pkg(sha,folder):
    for p in git("ls-tree","-r","--name-only",sha,"--",folder).splitlines():
        k=Path(p);k.parent.mkdir(parents=True,exist_ok=True);k.write_bytes(sp.check_output(["git","show",sha+":"+p]))
if __name__=="__main__":
    if not Path(".git").is_file() or sp.run(["git","symbolic-ref","-q","HEAD"],capture_output=True).returncode!=1 or git("status","--porcelain").strip():raise SystemExit("need clean detached disposable worktree")
    for rev,folder in [(A,"core/src/adoption"),(K,"core/src/catalog"),(C,"core/src/composer")]:pkg(rev,folder)
    at("core/src/lib.rs","pub mod agenda;","pub mod adoption;\npub mod composer;\npub mod catalog;")
    at("core/src/events.rs","    AppstoresV1 { record:","    AppMarket {entry:Box<crate::adoption::Entry>},\n    ComposerV1 {record:Box<crate::composer::Record>},")
    at("core/src/events.rs",'            Event::God { .. } => "god",','            Event::AppMarket{..}=>"app_market",\n            Event::ComposerV1{..}=>"composer_v1",')
    replace("core/src/events.rs","pub fn subject(&self) -> Option<ResidentId> {\n        match self {","pub fn subject(&self) -> Option<ResidentId> {\n        match self {\n            Event::AppMarket{..} | Event::ComposerV1{..} => None,")
    at("core/src/world.rs","    pub appstores:","    pub market: crate::adoption::Market,\n    pub market_seq:i64,")
    replace("core/src/world.rs","    pub fn apply(&mut self, t: SimTime, ev: &Event) {","    pub fn apply(&mut self, t: SimTime, ev: &Event) {\n        self.market_seq+=1;")
    at("core/src/world.rs","            Event::AppstoresV1 { record } => {","            Event::AppMarket {entry}=>{let _=crate::adoption::apply(self,t,entry);}\n            Event::ComposerV1{..}=>{}\n            Event::WorkMonthly{id,work,..} if self.market.managed(*id,*work)=>{}")
    replace("core/src/replay.rs","pub struct SavedReplay {","pub struct SavedReplay {\n    pub(crate) composer:crate::composer::Book,")
    at("core/src/replay.rs","            founders: 0,","            composer: Default::default(),")
    at("core/src/replay.rs","        world.apply(at, ev);","        crate::adoption::check(world,at,ev)?;\n        self.composer.observe(world,seq,at,ev)?;")
    at("core/src/replay.rs","        world.now = self.now;","        self.composer.finish()?;")
    at("core/src/sim.rs","        let mut check = saved.then(","        let mut composer=crate::composer::Book::default();")
    at("core/src/sim.rs","            sim.world.apply(t, &ev);\n            Ok(())","            crate::adoption::check(&sim.world,t,&ev)?;\n            composer.observe(&sim.world,seq,t,&ev)?;")
    at("core/src/sim.rs","        if let Some(check) = check {","        composer.finish()?;")
    at("core/src/sim.rs","                if self.world.appstores.shops.contains_key","                if self.world.market.managed(id,w.id){continue;}")
    patch=git("show",A+":lab/world-v7-social/86-adoption/connect.patch");a=patch.index("+    // Single SQLite statement:");b=patch.index("     /// Only used",a)
    append="\n".join(line[1:] for line in patch[a:b].splitlines() if line.startswith("+"))
    ss=git("show",K+":core/src/store.rs");stamp=ss[ss.index("    /// Read catalogue settings"):ss.index("    pub fn meta_get(")]
    at("core/src/store.rs","    pub fn meta_get(",append+"\n"+stamp)
    # The only unsupported upstream price mode is per-use commission. Deny rather
    # than replace subscription, charge again, or convert a receipt into authority.
    ad=Path("core/src/adoption/mod.rs");ad.write_text(ad.read_text()+'''
pub fn permit149(w:&World,at:i64,source:crate::appstores::Product,who:u32)->Option<(bool,bool)>{
 let p=w.market.products.values().find(|p|p.founder==Some(source.owner)&&p.work==Some(source.work))?;
 let single_owner=p.team.len()==1 && p.team[0].owner==Owner::Resident(source.owner) && p.team[0].bps==10000;
 Some((single_owner && p.status(w,at)==Status::Live, p.users.get(&who).is_some_and(|u|u.installed&&u.registered&&match p.edition().map(|v|v.price){Some(Price::Free)=>true,Some(Price::Subscription{..})=>u.paid_through>at,_=>false})))
}
''')
    marker="        let owner = person(w, r.product.owner)?;"
    gate='''        if let Some((live_owner,allowed))=crate::adoption::permit149(w,at.0,r.product,r.actor){
          ensure!(live_owner,"upstream publisher changed or paused");
          ensure!(!matches!(r.intent,Intent::OpenShop{price_minor} if price_minor!=0),"upstream handles payment");
          if matches!(r.intent,Intent::Install{..}|Intent::Switch{..}|Intent::OpenWeb{}|Intent::OpenClient{}|Intent::Reminder{}){
             ensure!(allowed,"upstream denies access");
          }
        }'''
    at("core/src/appstores/mod.rs",marker,gate)
    shutil.copyfile("lab/internet-2027/149-appstores/joint.rs","core/tests/joint149.rs")

