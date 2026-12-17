"""Create only a disposable source tree. Assert overlapping registrations, never merge refs."""
import subprocess as sp
import sys, shutil
from pathlib import Path

root=Path(__file__).resolve().parents[3]
out=Path(sys.argv[1]).resolve()
assert not out.exists() and not out.is_relative_to(root)
out.mkdir()
def git(*args):return sp.check_output(['git',*args],cwd=root)
def extract(rev,paths):
    sp.run(['tar','-x','-C',str(out)],input=git('archive',rev,'--',*paths),check=True)
def edit(file,needle,value):
    f=out/'core/src'/file
    s=f.read_text()
    assert s.count(needle)==1,file
    f.write_text(s.replace(needle,value))
base='5f3e190d7498f94ad6a0635a7e2181822f46b224'
registry='ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e'
index='c2e19bf752a52200379b87626b0de2ed3134493a'
for rev in [base,registry,index]:
    assert git('rev-parse',rev+'^{commit}').decode().strip()==rev
extract(registry,['Cargo.lock','Cargo.toml','app/Cargo.toml','app/src','server/Cargo.toml','server/src',
   'core','data/world/kyiv-2019','data/world/cities','data/world/migration.toml','data/world/start_cities.toml',
   'data/initiative-needs','data/initiative-needs-atlas','lab/initiatives/weights.json','lab/study-v1.json',
   'lab/fixtures.json','lab/idea_diversity','lab/world-v6/80-social'])
extract(index,['core/src/index'])
edit('lib.rs','pub mod market;','pub mod index;\npub mod maps;\npub mod market;')
edit('store.rs','struct LlmRow {','#[path = "index/r6_store.rs"]\nmod index108;\n\nstruct LlmRow {')
def code(file):return (root/'core/src'/file).read_text()
def before(file,needle,hook):
    src=code(file)
    start=src.index(hook)
    stop=src.index(needle,start)
    edit(file,needle,src[start:stop]+needle)
before('store.rs','    pub fn append(&self,','    pub fn map_revision(')
before('sim.rs','            if let Event::WorldCreated','            if let Event::MapV1')
# Register both event variants without modifying their logic.
edit('events.rs','pub enum Event {','pub enum Event {\n    MapV1 { entry: Box<crate::maps::Request> },')
edit('events.rs','    pub fn kind(&self) -> &\'static str {\n        match self {','    pub fn kind(&self) -> &\'static str {\n        match self {\n            Event::MapV1 { .. } => "map_v1",')
edit('events.rs','            Event::Born { id, .. }','            Event::MapV1 { .. } => None,\n            Event::Born { id, .. }')
edit('world.rs','pub struct World {','pub struct World {\n    pub maps: crate::maps::Places,')
before('world.rs','            Event::WorldCreated { seed, start, home_city, .. } => {','            Event::MapV1 { entry }')
shutil.copyfile(root/'core/src/maps.rs',out/'core/src/maps.rs')
shutil.copyfile(Path(__file__).with_name('joint.rs'),out/'core/examples/joint156.rs')
print('Prepared',registry,index,out)
