"""Prepare a NON-SHIPPING isolated join from exact upstream files.

From a clean №134 root after fetching pins with --depth 1. Every destination is
inside a new directory. No working tree is modified, and no merge occurs.
"""
from pathlib import Path
import shutil, subprocess, sys, hashlib
A='b99ff5819f25509c6d4db66ca18753ff99857859'
B='bf4ae7232d5b95d4fd15c5825f887fa0f31043e6'
L=Path("lab/internet-2027/134-learn")
dest=Path(sys.argv[1]).resolve()
dest.mkdir()
for name in ['Cargo.toml','Cargo.lock']:
    shutil.copy2(name,dest/name)
for name in ['core','app','server']:
    (dest/name).mkdir()
    shutil.copy2(name+'/Cargo.toml',dest/name/'Cargo.toml')
    shutil.copytree(name+'/src',dest/name/'src')
(dest/'data').symlink_to(Path('data').resolve(),target_is_directory=True)
(dest/'lab').symlink_to(Path('lab').resolve(),target_is_directory=True)
def git(*args):
    return subprocess.check_output(['git',*args])
def at(pin,path):
    body=git('show',f'{pin}:{path}')
    sha=hashlib.sha1(f'blob {len(body)}\0'.encode()+body).hexdigest()
    assert sha==git('rev-parse',f'{pin}:{path}').decode().strip()
    return body
for pin,name in [(A,'attention'),(B,'library')]:
    for f in git('ls-tree','-r','--name-only',pin,'core/src/'+name).decode().splitlines():
        out=dest/f
        out.parent.mkdir(exist_ok=True)
        out.write_bytes(at(pin,f))
src=dest/'core/src'
def insert(file,marker,replacement):
    f=src/(file+'.rs')
    s=f.read_text()
    assert s.count(marker)==1,(file,marker,s.count(marker))
    f.write_text(s.replace(marker,replacement))
# Preserve all attention scheduler/old save guards. For the studio both pins
# return a header watermark; use №95 and run the №105 counter update too.
for file in ['store','studio','judge','sim']:
    (src/(file+'.rs')).write_bytes(at(A,'core/src/'+file+'.rs'))
insert('store','if (kind == "attention" || matches!(event, Event::Attention { .. }))','if (kind == "attention" || kind == "learn_v1" || matches!(event, Event::Attention { .. } | Event::LearnV1 { .. }))')
insert('sim','        let mut clock = t;', '        let mut clock = self.world.school.after_lesson(id, t);')
insert('sim','        if t < self.world.now && self.world.attention.last_slot(id, self.world.now).is_some() {','''        if let Some(blocked) = self.world.school.conflict(id, t) { return Ok(vec![blocked]); }
        if t < self.world.now && self.world.attention.last_slot(id, self.world.now).is_some() {''')
libstore=at(B,'core/src/store.rs').decode()
section=libstore[libstore.index("    pub(crate) fn library_connection"):libstore.index("    pub fn begin(")]
insert('store','    pub fn begin(',section+'    pub fn begin(')
insert('studio','        self.world.attention =','        self.world.journal_revision = header_seq;\n        self.world.attention =')
insert('lib','pub mod learn;','pub mod attention;\npub mod library;\npub mod learn;')
insert('events','pub enum Event {','''pub enum Event {
    Attention { record: Box<crate::attention::Record> },
    Library { record: Box<crate::library::Record> },''')
insert('events','            Event::LearnV1 { .. } => "learn_v1",','''            Event::Library { .. } => "library",
            Event::Attention { .. } => "attention",
            Event::LearnV1 { .. } => "learn_v1",''')
insert('events','            Event::LearnV1 { .. } => None,','''            Event::Library { .. } | Event::LearnV1 { .. } => None,
            Event::Attention { record } => Some(record.intent.actor),''')
insert('sim','            sim.world.apply(t, &ev);','''            if let Event::Library { record } = &ev { record.check(&sim.world, seq, t)?; }
            if let Event::LearnV1 { record } = &ev { record.check(&sim.world, t, seq)?; }
            sim.world.apply(t, &ev);''')
insert('replay','        match ev {','''        match ev {
            Event::Attention { record } => world.check_attention_record(at, seq, record)?,
            Event::Library { record } => record.check(world, seq, at)?,''')
insert('world','pub struct World {','''pub struct World {
    pub journal_revision: i64,
    pub(crate) library: crate::library::Library,
    pub attention: crate::attention::Timeline,''')
insert('world','    pub fn apply(&mut self, t: SimTime, ev: &Event) {\n        match ev {','''    pub fn apply(&mut self, t: SimTime, ev: &Event) {
        if let Event::Attention { record } = ev
            && self.check_attention_record(t, self.attention.revision() + 1, record).is_err() { return; }
        self.attention.observe(t, ev);
        match ev {
            Event::Library { record } => record.apply(self, t),
            Event::Attention { .. } => {}''')
insert('world','        let touched: Vec<ResidentId> = match ev {','        self.journal_revision += 1;\n        let touched: Vec<ResidentId> = match ev {')
insert('world','        let original = self.school.digest(original);','''        let original = self.attention.digest(original);
        let original = if self.library.is_empty() { original } else {
            mix(original, fnv1a(&serde_json::to_vec(&self.library).expect("library serializes")))
        };
        let original = self.school.digest(original);''')
(dest/'core/examples').mkdir()
shutil.copy2(L/'joint.rs',dest/'core/examples/joint134.rs')
print("Only for experiments:",dest)
