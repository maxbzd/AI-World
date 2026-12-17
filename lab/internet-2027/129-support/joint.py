#!/usr/bin/env python3
"""Build a temporary *core-only* assembly, never inside the caller's checkout.
Run from the root with both pinned objects available in local Git.
"""
from pathlib import Path
from subprocess import check_output
import argparse, shutil, hashlib

P86="1e15f11a5828f6fb6c096de9e5dc39e878a6a0e1"
P105="bf4ae7232d5b95d4fd15c5825f887fa0f31043e6"
parser=argparse.ArgumentParser()
parser.add_argument("destination",type=Path)
args=parser.parse_args()
out=args.destination.resolve()
assert not out.exists() and Path.cwd() not in out.parents
out.mkdir(parents=True)
for file in ["Cargo.toml","Cargo.lock","app/Cargo.toml","server/Cargo.toml","lab/fixtures.json","lab/study-v1.json",
    "data/world/migration.toml","data/world/start_cities.toml"]:
    (out/file).parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(file,out/file)
for tree in ["core","server/src","app/src","data/world/kyiv-2019","data/world/cities",
    "data/initiative-needs","data/initiative-needs-atlas","data/taxonomy","lab/world-v6/80-social",
    "lab/idea_diversity","lab/initiatives"]:
    if Path(tree).is_dir():shutil.copytree(tree,out/tree)
for pin,subdir in [(P86,"adoption"),(P105,"library")]:
    base="core/src/"+subdir
    lines=check_output(["git","ls-tree","-r",pin,"--",base],text=True).splitlines()
    assert len(lines)==4
    (out/base).mkdir()
    for line in lines:
        mode,kind,sha,path=line.split()
        assert mode=="100644" and kind=="blob" and path.startswith(base+"/") and path.endswith(".rs")
        raw=check_output(["git","cat-file","blob",sha])
        assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==sha
        (out/path).write_bytes(raw)
        print(path,sha)

def change(file,old,new):
    p=out/"core/src"/file
    text=p.read_text();assert text.count(old)==1,(file,old)
    p.write_text(text.replace(old,new))

change("lib.rs","pub mod support;","pub mod support;\npub mod adoption;\npub mod library;")
change("events.rs","pub enum Event {","""pub enum Event {
    AppMarket { entry: Box<crate::adoption::Entry> },
    Library { record: Box<crate::library::Record> },""")
change("events.rs",'Event::SupportV1 { .. } => "support_v1",','''Event::SupportV1 { .. } => "support_v1",
            Event::Library { .. } => "library",
            Event::AppMarket { .. } => "app_market",''')
change("events.rs","Event::SupportV1 { .. } => None,","Event::AppMarket {..} | Event::Library {..} | Event::SupportV1 { .. } => None,")
change("world.rs","pub struct World {","""pub struct World {
    pub market: crate::adoption::Market,
    pub market_seq: i64,
    pub journal_revision: i64,
    pub(crate) library: crate::library::Library,""")
change("world.rs","pub fn apply(&mut self, t: SimTime, ev: &Event) {","""pub fn apply(&mut self, t: SimTime, ev: &Event) {
        self.market_seq += 1;""")
change("world.rs","Event::SupportV1 { record } => record.apply(self, t),","""Event::SupportV1 { record } => record.apply(self, t),
            Event::AppMarket { entry } => { crate::adoption::apply(self,t,entry).unwrap(); }
            Event::Library { record } => record.apply(self,t),
            Event::WorkMonthly { id, work, .. } if self.market.managed(*id,*work) => {}""")
change("world.rs","        // Peaks of wealth","        self.journal_revision += 1;\n        // Peaks of wealth")
change("sim.rs","            sim.world.apply(t, &ev);","""            crate::adoption::check(&sim.world,t,&ev)?;
            if let Event::Library{record}=&ev {record.check(&sim.world,seq,t)?;}
            sim.world.apply(t,&ev);""")
change("sim.rs","                let Some(k) = crate::works::kind(&w.kind) else { continue };","""                if self.world.market.managed(id,w.id){continue;}
                let Some(k) = crate::works::kind(&w.kind) else { continue };""")
change("replay.rs","        world.apply(at, ev);","""        crate::adoption::check(world,at,ev)?;
        if let Event::Library{record}=ev{record.check(world,seq,at)?;}
        world.apply(at,ev);""")
# Reuse the pinned writers rather than reproducing their payment logic.
patch=check_output(["git","show",P86+":lab/world-v7-social/86-adoption/connect.patch"],text=True)
market=patch.split("+++ b/core/src/store.rs",1)[1].split("diff --git",1)[0]
writer="\n".join(x[1:] for x in market.splitlines() if x.startswith("+"))
store=check_output(["git","show",P105+":core/src/store.rs"],text=True)
connector=store[store.index("    pub(crate) fn library_connection"):store.index("    pub fn begin(")]
change("store.rs","impl Store {","impl Store {\n"+writer+"\n"+connector)
# Small local adapter at the projection boundary. Never mirror library files.
change("library/mod.rs","pub use view::*;","""pub use view::*;
pub(crate) fn support_article(w:&World,d:&crate::support::Document,author:u32,at:SimTime)->bool {
    let key=Key{id:d.id,version:d.version};
    let Some((doc,e))=w.library.entry(key) else {return false};
    doc.author==author && eligible(w,author,at) && e.permit==Permit::Reuse && e.seq==d.source_seq && e.minute<=at.0
}""")
change("support/mod.rs","""fn reusable(_w: &World, _channel: &Channel, _document: &Document, _at: SimTime) -> bool {
    false
}""","""fn reusable(w:&World,c:&Channel,d:&Document,at:SimTime)->bool{
    crate::library::support_article(w,d,c.author,at)
}""")
shutil.copyfile(Path(__file__).with_name("joint129.rs"),out/"core/tests/joint129.rs")
print("Temporary core ready:",out)
