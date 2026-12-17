"""Run ONLY in a disposable, clean checkout of #128 with the two pinned commits fetched.
Uses the actual files of #85 and #105, not stand-ins. No branch update."""
from pathlib import Path
import subprocess as sp
import shutil,sys

p85="3d914c850b975f9204550f41f2304071871f098b"
p105="bf4ae7232d5b95d4fd15c5825f887fa0f31043e6"
def git(*args): return sp.check_output(["git",*args])

if sys.argv[1:]!=["--disposable-copy"] or git("status","--porcelain"):
    raise SystemExit("requires --disposable-copy on a clean detached tree")
if sp.run(["git","symbolic-ref","-q","HEAD"],capture_output=True).returncode==0:
    raise SystemExit("detach the temporary checkout first")

for revision,folder in [(p85,"founders"),(p105,"library")]:
    paths=git("ls-tree","-r","--name-only",revision,"--","core/src/"+folder).decode().splitlines()
    dest=Path("core/src")/folder
    if not paths or dest.exists():raise ValueError(folder)
    dest.mkdir()
    for path in paths:
        Path(path).write_bytes(git("show",revision+":"+path))
        if git("hash-object",path)!=git("rev-parse",revision+":"+path): raise ValueError(path)
    print(revision,len(paths),folder,flush=True)

def edit(name,before,after):
    p=Path("core/src")/(name+".rs")
    text=p.read_text()
    if text.count(before)!=1:raise ValueError((name,before))
    p.write_text(text.replace(before,after))

# Use #85's stock CreateWork extraction without transferring any other changes.
patch=git("show",p85+":lab/world-v7-social/85-founders/wiring.patch")
sp.run(["git","apply","--include=core/src/judge.rs"],input=patch,check=True)
edit("lib","pub mod games;","pub mod games;\npub mod founders;\npub mod library;")
edit("events","pub enum Event {","""pub enum Event {
    Product85 { record: Box<crate::founders::Record> },
    Library { record: Box<crate::library::Record> },""")
edit("events",'Event::GameV1 { .. } => "game_v1",','''Event::Product85 { .. } => "product85",
            Event::Library { .. } => "library",
            Event::GameV1 { .. } => "game_v1",''')
edit("events","Event::GameV1 { .. } => None,","Event::Product85 { .. } | Event::Library { .. } | Event::GameV1 { .. } => None,")
edit("world","pub struct World {","""pub struct World {
    pub founders:crate::founders::Registry,
    pub(crate) library:crate::library::Library,""")
edit("world","    fn apply_delta(","    pub(crate) fn apply_delta(")
edit("world","    pub fn apply(&mut self, t: SimTime, ev: &Event) {","""    pub fn apply(&mut self, t: SimTime, ev: &Event) {
        if !crate::founders::fold(self,t,ev){return;}""")
edit("world","Event::GameV1 { record } => record.apply(self, t),","""Event::Product85 {..} => {},
            Event::Library {record} => record.apply(self,t),
            Event::GameV1 { record } => record.apply(self, t),""")
edit("sim","pub struct Sim {","pub struct Sim {\n    pub(crate) product_mode: Option<(String, crate::founders::Policy)>,")
edit("sim","Sim { reading: social::","Sim { product_mode: None, reading: social::")
edit("sim","    pub(crate) fn rebuild_queue","""    pub(crate) fn schedule_product(&mut self,b:&crate::life::Booking) {
        self.queue.push(Reverse(Task{at:b.when,kind:TaskKind::Meeting,id:b.host}));
    }
    pub(crate) fn rebuild_queue""")
edit("sim","if self.world.games.managed(id, w.id)", "if self.world.founders.managed(id,w.id)||self.world.games.managed(id, w.id)")
edit("store","    pub fn begin(&self)", """    pub(crate) fn product_connection(&self)->Result<&Connection> { self.games_connection() }
    pub(crate) fn library_connection(&self)->Result<&Connection> { self.games_connection() }
    pub fn begin(&self)""")
edit("sim","            sim.world.apply(t, &ev);","""            crate::founders::validate(&sim.world,t,&ev)?;
            if let Event::Library {record}=&ev {record.check(&sim.world,seq,t)?;}
            sim.world.apply(t, &ev);""")
edit("replay","        world.apply(at, ev);","""        crate::founders::validate(world,at,ev)?;
        if let Event::Library {record}=ev {record.check(world,seq,at)?;}
        world.apply(at, ev);""")
shutil.copyfile(Path(__file__).with_name("joint.rs"),"core/tests/joint128.rs")
