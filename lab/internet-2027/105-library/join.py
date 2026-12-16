"""Prepare a disposable integration checkout; no branches, merges or pushes."""
import io
import shutil
import tarfile
import subprocess
import sys
from pathlib import Path

BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
REG='ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e'
POL='cecf59ed282840a0f1580a3e5c0981c8fc394854'
BUILDER='1dcf61eedc342431489bbd8a74a573050c7deeef'
LAB='lab/internet-2027/105-library'
dest=Path(sys.argv[1]).resolve()
if dest.exists():
    raise SystemExit('Use a new, empty location')
root=Path.cwd()


def cmd(*args, where=root, data=None):
    return subprocess.run(args,cwd=where,input=data,check=True,stdout=subprocess.PIPE).stdout


def replace(path, old, new):
    p=dest/path
    s=p.read_text()
    assert s.count(old)==1,(p,s.count(old))
    p.write_text(s.replace(old,new))


for sha in [REG,POL,BUILDER]:
    cmd('git','merge-base','--is-ancestor',BASE,sha)
assert not cmd('git','status','--porcelain','--untracked-files=no')
head=cmd('git','rev-parse','HEAD').decode().strip()
def extract(version,*paths):
    archive=cmd('git','archive',version,'--',*paths)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest,filter='data')


# Avoid nested Git alternates when the source itself is a shared clean clone.
dest.mkdir()
extract(head,'Cargo.toml','Cargo.lock','.cargo','app/Cargo.toml','app/src','app/build.rs',
        'server/Cargo.toml','server/src','core','data/world/kyiv-2019','data/world/cities',
        'data/world/migration.toml','data/world/start_cities.toml','data/initiative-needs',
        'data/initiative-needs-atlas','lab/study-v1.json','lab/fixtures.json',
        'lab/initiatives/weights.json','lab/idea_diversity/*.txt',LAB,'lab/world-v6/80-social/*.rs')
for version, path in [(REG,'core/src/registry'),(POL,'core/src/policy'),(BUILDER,'core/src/builder')]:
    extract(version,path)
    for filename in cmd('git','ls-tree','-r','--name-only',version,path).decode().splitlines():
        assert (dest/filename).read_bytes()==cmd('git','show',version+':'+filename)
cmd('git','apply','--whitespace=error','-',where=dest,
    data=cmd('git','diff',BASE,POL,'--','core/src/store.rs'))
# Single cursor for the shared journal. The draft replacement hook coincides.
assert (dest/'core/src/studio.rs').read_bytes()==cmd('git','show',REG+':core/src/studio.rs')
replace('core/src/lib.rs','pub mod library;', 'pub mod library;\npub mod registry;\npub mod policy;')
replace('core/src/store.rs','    pub(crate) fn library_connection(',
        '''    pub(crate) fn registry_connection(&self) -> Result<&Connection> {
        self.library_connection()
    }

    pub(crate) fn library_connection(''')
replace('core/src/events.rs','pub enum Event {',
        'pub enum Event {\n    Registry { record: Box<crate::registry::Record> },')
replace('core/src/events.rs','Event::Library { .. } => "library",',
        'Event::Registry { .. } => "registry",\n            Event::Library { .. } => "library",')
replace('core/src/events.rs','Event::Library { .. } => None,',
        'Event::Registry { .. } | Event::Library { .. } => None,')
replace('core/src/world.rs','pub struct World {',
        'pub struct World {\n    pub(crate) registry: crate::registry::Registry,')
replace('core/src/world.rs','Event::Library { record } => record.apply(self, t),',
        'Event::Registry { record } => record.apply(self, t),\n            Event::Library { record } => record.apply(self, t),')
replace('core/src/world.rs','        if self.pilots.is_empty() { return original; }',
        '''        let original = if self.registry.is_empty() { original } else {
            mix(original, fnv1a(&serde_json::to_vec(&self.registry).expect("registry serializes")))
        };
        if self.pilots.is_empty() { return original; }''')
replace('core/src/replay.rs','Event::Library { record } => record.check(world, seq, at)?,',
        'Event::Registry { record } => record.check(world, seq, at)?,\n            Event::Library { record } => record.check(world, seq, at)?,')
replace('core/src/sim.rs','            if let Event::Library { record } = &ev {',
        '''            if let Event::Registry { record } = &ev {
                record.check(&sim.world, seq, t)?;
            }
            if let Event::Library { record } = &ev {''')
replace('server/src/events_db.rs','let (kind, subject) = if kind == "library"',
        '''let (kind, subject) = if kind == "registry" || payload["type"] == "registry" {
            payload = json!({"type":"registry"});
            ("registry".to_owned(), None)
        } else if kind == "library"''')
# Optional #102: replace only its documented disabled site-ownership hook.
replace('core/src/lib.rs','pub mod library;', 'pub mod builder;\npub mod library;')
replace('core/src/store.rs','    pub(crate) fn library_connection(',
        '''    pub(crate) fn builder_connection(&self) -> Result<&Connection> {
        self.library_connection()
    }

    pub(crate) fn library_connection(''')
replace('core/src/events.rs','pub enum Event {',
        'pub enum Event {\n    Builder { record: Box<crate::builder::Record> },')
replace('core/src/events.rs','Event::Library { .. } => "library",',
        'Event::Builder { .. } => "builder",\n            Event::Library { .. } => "library",')
replace('core/src/events.rs','Event::Library { .. } => None,',
        'Event::Builder { .. } | Event::Library { .. } => None,')
replace('core/src/world.rs','pub struct World {',
        'pub struct World {\n    pub(crate) builder: crate::builder::Index,')
replace('core/src/world.rs','Event::Library { record } => record.apply(self, t),',
        'Event::Builder { record } => record.apply(self, t),\n            Event::Library { record } => record.apply(self, t),')
replace('core/src/world.rs','        if self.pilots.is_empty() { return original; }',
        '''        let original = if self.builder.is_empty() { original } else {
            mix(original, fnv1a(&serde_json::to_vec(&self.builder).expect("builder serializes")))
        };
        if self.pilots.is_empty() { return original; }''')
replace('core/src/replay.rs','Event::Library { record } => record.check(world, seq, at)?,',
        'Event::Builder { record } => record.check(world, seq, at)?,\n            Event::Library { record } => record.check(world, seq, at)?,')
replace('core/src/sim.rs','            if let Event::Library { record } = &ev {',
        '''            if let Event::Builder { record } = &ev {
                record.check(&sim.world, seq, t)?;
            }
            if let Event::Library { record } = &ev {''')
replace('server/src/events_db.rs','} else if kind == "library"',
        '''} else if kind == "builder" || payload["type"] == "builder" {
            payload = json!({"type":"builder"});
            ("builder".to_owned(), None)
        } else if kind == "library"''')
replace('core/src/builder/mod.rs','fn registered(_: &World, _: &str, _: u64, _: u32) -> bool {\n    false\n}',
        'use crate::registry::library_site as registered;')
with (dest/'core/src/registry/mod.rs').open('a') as f:
    f.write('''
pub(crate) fn library_site(w:&World, scope:&str, site:u64, owner:u32)->bool {
    w.registry.requests.get(scope).is_some_and(|ids|ids.values().any(|&id|id==site as i64))
    && w.registry.assets.get(&site).is_some_and(|s|s.kind()==Kind::Site && s.is_public() && s.controller(w)==Some(owner))
}
''')
shutil.copy(dest/LAB/'joint.rs',dest/'core/tests/library105_joint.rs')
print('Joint core only:',head,REG,POL,BUILDER)
