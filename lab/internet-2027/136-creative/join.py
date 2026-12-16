"""Reproducible temporary *core* assembly. Never invoke git merge or modify an input branch."""
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from io import BytesIO

HERE=Path(__file__).resolve().parent
PINNED = {
    'builder': '2ea6f52b3ceb0e9dc3ea063aa905c236d8b0559e',
    'library': 'bf4ae7232d5b95d4fd15c5825f887fa0f31043e6'
}
root=Path.cwd()
dest=Path(sys.argv[1]).resolve()
if dest.exists():
    raise SystemExit('Choose a new directory outside input trees')
sources=[Path(p).resolve() for p in sys.argv[2:4]] or [root,root]
assert len(sources)==2 and root not in dest.parents
assert all(src not in dest.parents for src in sources)
dest.mkdir()

def git(repo,*args):
    return subprocess.run(['git',*args],cwd=repo,check=True,stdout=subprocess.PIPE).stdout

def extract(repo,commit,*paths):
    data=git(repo,'archive',commit,'--',*paths)
    with tarfile.open(fileobj=BytesIO(data)) as tar:
        tar.extractall(dest,filter='data')

def edit(name,old,new):
    p=dest/name
    content=p.read_text()
    assert content.count(old)==1,(name,old)
    p.write_text(content.replace(old,new))

def append(name,text):
    with (dest/name).open('a') as f:
        f.write('\n'+text+'\n')

extract(root,'HEAD','Cargo.*','.cargo','core','app/Cargo.toml','app/build.rs','app/src',
        'server/Cargo.toml','server/src','data/world/kyiv-2019','data/world/start_cities.toml',
        'data/world/migration.toml','data/world/cities','data/initiative-needs','data/initiative-needs-atlas',
        'lab/initiative*/weights.json','lab/study-v1.json','lab/fixtures.json','lab/idea_diversity/*.txt',
        'lab/world-v6/80-social/*.rs','lab/internet-2027/136-creative')
for (key,sha),src in zip(PINNED.items(),sources):
    source=f'core/src/{key}'
    extract(src,sha,source)
    for path in git(src,'ls-tree','-r','--name-only',sha,source).decode().splitlines():
        assert (dest/path).read_bytes()==git(src,'show',f'{sha}:{path}')
    cls=key.capitalize()
    kind='Index' if key=='builder' else 'Library'
    edit('core/src/lib.rs','pub mod creative;',f'pub mod {key};\npub mod creative;')
    edit('core/src/store.rs','    pub(crate) fn creative_connection(',f'''    pub(crate) fn {key}_connection(&self) -> Result<&Connection> {{
        self.creative_connection()
    }}
    pub(crate) fn creative_connection(''')
    edit('core/src/events.rs','pub enum Event {', 'pub enum Event {\n    '+cls+' { record: Box<crate::'+key+'::Record> },')
    edit('core/src/events.rs','Event::Creative { .. } => "creative_v1",',
         'Event::'+cls+' { .. } => "'+key+'",\n            Event::Creative { .. } => "creative_v1",')
    edit('core/src/events.rs','Event::Creative { .. } => None,',
         'Event::'+cls+' { .. } | Event::Creative { .. } => None,')
    edit('core/src/world.rs','pub struct World {','pub struct World {\n    pub(crate) '+key+': crate::'+key+'::'+kind+',')
    edit('core/src/world.rs','Event::Creative { record } => record.apply(self),',
         'Event::'+cls+' { record } => {record.apply(self, t);crate::creative::invalidate(self,t);},\n            Event::Creative { record } => record.apply(self),')
    edit('core/src/world.rs','        if self.pilots.is_empty()',
         '        let original = if self.'+key+'.is_empty() {original} else {mix(original,fnv1a(&serde_json::to_vec(&self.'+key+').unwrap()))};\n        if self.pilots.is_empty()')
    edit('core/src/replay.rs','Event::Creative { record } => record.check(world, seq, at)?,',
         'Event::'+cls+' { record } => record.check(world, seq, at)?,\n            Event::Creative { record } => record.check(world, seq, at)?,')
    edit('core/src/sim.rs','            if let Event::Creative { record } = &ev {',
         '            if let Event::'+cls+' { record } = &ev { record.check(&sim.world, seq, t)?; }\n            if let Event::Creative { record } = &ev {')
    # Even if someone starts a server from this test tree, never serve the extra payloads.
    edit('server/src/events_db.rs','        if kind == "creative_v1"',
         '        if kind == "'+key+'" || payload["type"] == "'+key+'" { last=seq; continue; }\n        if kind == "creative_v1"')

# The public APIs normally use w.now. Replay uses the event time instead:
# w.now is only restored at the end of the saved journal. Keep the same
# edition/permit checks. Avoid creating new creative source material.
append('core/src/builder/mod.rs','''
pub(crate) fn for_case(w:&World,scope:&str,who:u32,site:u64,id:u64,v:u64,at:SimTime)->Option<String>{
    if !w.builder.belongs(scope){return None}
    let p=w.builder.pages.get(&id)?;
    if p.site_id!=site || p.version()!=v{return None}
    let (edition,owner)=p.public_edition(w,scope,v,at)?;
    if owner!=Some(who) || edition.draft.author!=who {return None}
    let [Block::Portfolio{title,..}]=edition.draft.content.blocks.as_slice() else{return None};
    Some(title.clone())
}
''')
append('core/src/library/mod.rs','''
pub(crate) fn for_case(w:&World,scope:&str,who:u32,id:i64,version:u32,at:SimTime)->Option<String>{
    let (d,e)=w.library.entry(Key{id,version})?;
    let local=w.library.receipts.get(scope)?;
    if !local.values().any(|n|*n==e.seq) || !local.values().any(|n|*n==id)
       || !eligible(w,who,at) || d.author!=who || e.permit!=Permit::Reuse
       || e.minute>at.0 || e.work_id.is_some() || e.file.is_none(){return None}
    Some(e.title.clone())
}
''')
(dest/'core/src/creative/catalog.rs').write_text('''
use super::*;
pub(super) fn approved(w:&World,scope:&str,author:u32,source:Source,at:SimTime)->Option<String>{
    match source {
        Source::Document{id,version}=>crate::library::for_case(w,scope,author,id,version,at),
        Source::Page{site,id,version}=>crate::builder::for_case(w,scope,author,site,id,version,at),
        _=>None
    }
}
''')
append('core/src/creative/mod.rs','''
// A reinstated source grant must not revive an old case or invitation.
pub(crate) fn invalidate(w:&mut World,at:SimTime){
    let Some(scope)=w.creative.scope.as_deref() else{return};
    let holds=w.creative.boards.iter().filter(|(_,b)|
        !b.retired && !w.creative.available(w,scope,b,at)).map(|(&id,_)|id).collect::<Vec<_>>();
    for id in holds{w.creative.boards.get_mut(&id).unwrap().retired=true;}
}
''')
shutil.copyfile(dest/'lab/internet-2027/136-creative/joint.rs',dest/'core/tests/joint136.rs')
print('temporary joint core',git(root,'rev-parse','HEAD^{tree}').decode().strip(),PINNED)
