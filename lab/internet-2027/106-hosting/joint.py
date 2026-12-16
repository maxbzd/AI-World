"""Materialize an isolated core-only joint test. No merge, no edits to the source."""
from pathlib import Path
import argparse
import shutil
import subprocess

REG = 'ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e'
ATT = 'b99ff5819f25509c6d4db66ca18753ff99857859'
LAB = Path('lab/internet-2027/106-hosting')
parser = argparse.ArgumentParser()
parser.add_argument('temporary', type=Path, help="new temporary directory outside the repository")
dst = parser.parse_args().temporary.resolve()
if dst.is_relative_to(Path.cwd().resolve()):
    raise SystemExit('select a new directory outside the repository')
dst.mkdir()
for path in ['core/src','lab/idea_diversity',str(LAB),'data/world/kyiv-2019',
             'data/initiative-needs','data/initiative-needs-atlas']:
    shutil.copytree(path,dst/path)
for path in ['Cargo.lock','Cargo.toml','core/Cargo.toml','app/Cargo.toml',
             'server/Cargo.toml','lab/initiatives/weights.json','lab/study-v1.json',
             'lab/world-v6/80-social/run.rs','data/world/migration.toml','data/world/start_cities.toml']:
    (dst/path).parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(path,dst/path)
for package in ['app','server']:
    (dst/package/'src').mkdir()
    for entry in ['lib','main']:
        path = Path(package)/'src'/f'{entry}.rs'
        if path.is_file():
            shutil.copyfile(path,dst/path)

def git(*args):
    return subprocess.check_output(['git',*args])
for sha,part in [(REG,'registry'),(ATT,'attention')]:
    for path in git('ls-tree','-r','--name-only',sha,f'core/src/{part}').decode().splitlines():
        (dst/path).parent.mkdir(exist_ok=True,parents=True)
        (dst/path).write_bytes(git('show',f'{sha}:{path}'))

src=dst/'core/src'
def replace(file,before,after):
    p=src/f'{file}.rs'
    s=p.read_text()
    if s.count(before)!=1:
        raise SystemExit(f'Unexpected registration in {file}: {before!r}')
    p.write_text(s.replace(before,after))

for file in ['judge','sim']:
    (src/f'{file}.rs').write_bytes(git('show',f'{ATT}:core/src/{file}.rs'))
replace('sim','            sim.world.apply(t, &ev);','''            if let Event::Registry { record } = &ev { record.check(&sim.world, seq, t)?; }
            if let Event::Hosting { record } = &ev { record.check(&sim.world, t, seq)?; }
            sim.world.apply(t, &ev);''')
replace('lib','pub mod hosting;','''pub mod hosting;
pub mod registry;
pub mod attention;
#[path="../../lab/internet-2027/106-hosting/bridge.rs"]
pub mod test106;''')
replace('events','pub enum Event {','''pub enum Event {
    Registry { record: Box<crate::registry::Record> },
    Attention { record: Box<crate::attention::Record> },''')
replace('events','Event::Hosting { .. } => "hosting",','''Event::Hosting { .. } => "hosting",
            Event::Registry { .. } => "registry",
            Event::Attention { .. } => "attention",''')
replace('events','Event::Hosting { .. } => None,','''Event::Registry { .. } => None,
            Event::Attention { record } => Some(record.intent.actor),
            Event::Hosting { .. } => None,''')
replace('world','pub struct World {','''pub struct World {
    pub attention: crate::attention::Timeline,
    pub(crate) registry: crate::registry::Registry,''')
replace('world','    pub fn apply(&mut self, t: SimTime, ev: &Event) {','''    pub fn apply(&mut self, t: SimTime, ev: &Event) {
        if let Event::Attention { record } = ev
            && self.check_attention_record(t, self.attention.revision() + 1, record).is_err() {return;}
        self.attention.observe(t, ev);''')
replace('world','Event::Hosting { record } => record.apply(self, t),','''Event::Hosting { record } => record.apply(self, t),
            Event::Registry { record } => record.apply(self, t),
            Event::Attention { .. } => {},''')
replace('world','let original = self.hosting.digest(original);','''let original = self.hosting.digest(original);
        let original = self.attention.digest(original);
        let original = if self.registry.is_empty() { original } else {
            mix(original, fnv1a(&serde_json::to_vec(&self.registry).expect("registry serializes")))
        };''')
replace('studio','self.world.residents.clear();','''self.world.attention = crate::attention::Timeline::from_draft_header(self.world.journal_revision);
        self.world.residents.clear();''')
replace('store','use crate::events::Event;','''#[path="attention/commit.rs"]
mod attention_commit;
use crate::events::Event;''')
replace('store','    pub fn begin(&self) -> Result<()> {','''    pub(crate) fn registry_connection(&self) -> Result<&Connection> { self.hosting_connection() }
    pub fn begin(&self) -> Result<()> {''')
replace('store',"""'consumption'))""","""'consumption','attention'))""")
replace('store','kind == "hosting" || matches!(event, Event::Hosting { .. })',
        'matches!(kind,"hosting"|"attention"|"registry") || matches!(event, Event::Hosting { .. }|Event::Attention { .. }|Event::Registry { .. })')
replace('replay','Event::Hosting { record } => record.check(world, at, seq)?,','''Event::Hosting { record } => record.check(world, at, seq)?,
            Event::Registry { record } => record.check(world, seq, at)?,
            Event::Attention { record } => world.check_attention_record(at, seq, record)?,''')
(dst/'core/examples').mkdir()
shutil.copyfile(LAB/'joint.rs',dst/'core/examples/hosting106_joint.rs')
print('Temporary core only:',dst,'registry',REG,'attention',ATT)
