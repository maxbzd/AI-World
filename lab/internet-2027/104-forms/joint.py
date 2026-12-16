"""Only in a new sibling. Compile the real R6 core from four pinned trees, not a release."""
from pathlib import Path
import shutil
import subprocess
import sys

HISTORY = 'bbd2eb8b5303f1bf03f07ca97df45d8e76129bd0'
POLICY = 'cecf59ed282840a0f1580a3e5c0981c8fc394854'
BUILDER = '1dcf61eedc342431489bbd8a74a573050c7deeef'
ROOT = Path(__file__).resolve().parents[3]
LAB = Path('lab/internet-2027/104-forms')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True)


def assemble(out):
    if out.is_relative_to(ROOT):
        raise ValueError('Use a new sibling directory')
    for sha in (HISTORY, POLICY, BUILDER):
        assert git('rev-parse', sha+'^{commit}').strip() == sha
    out.mkdir()
    for name in ('Cargo.toml', 'Cargo.lock', 'server/Cargo.toml', 'app/Cargo.toml',
                 'lab/fixtures.json', 'lab/study-v1.json', 'lab/initiatives/weights.json',
                 'lab/idea_diversity/local.txt', 'lab/idea_diversity/methods.txt',
                 'lab/idea_diversity/refinements.txt', 'data/world/migration.toml',
                 'data/world/start_cities.toml'):
        (out / name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT / name, out / name)
    for name in ('core','app/src','server/src',LAB,'data/world/kyiv-2019',
                 'data/world/cities','data/initiative-needs','data/initiative-needs-atlas'):
        shutil.copytree(ROOT/name,out/name,ignore=shutil.ignore_patterns('__pycache__'))

    def put(name,contents):
        f=out/'core/src'/name
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_text(contents)

    def patch(name,needle,replacement):
        f=out/'core/src'/name
        src=f.read_text()
        if src.count(needle)!=1:
            raise ValueError(f'Check {name}: {needle}')
        put(name,src.replace(needle,replacement))

    def before(name,needle,text):
        patch(name+'.rs',needle,text+'\n'+needle)

    for sha,d in [(HISTORY,'history/digital'),(POLICY,'policy'),(BUILDER,'builder')]:
        for path in git('ls-tree','-r','--name-only',sha,'--','core/src/'+d).splitlines():
            put(path[len('core/src/'):],git('show',sha+':'+path))
    for f in ('history.rs','model.rs','replay.rs','sim.rs','world.rs','store.rs','studio.rs'):
        put(f,git('show',HISTORY+':core/src/'+f))
    before('lib','pub mod forms;', 'pub mod builder;\npub mod policy;')
    before('events','    SiteForm { record:', '    Builder { record: Box<crate::builder::Record> },')
    before('events','            Event::SiteForm { .. } => "site_form",','            Event::Builder { .. } => "builder",')
    before('events','            Event::SiteForm { .. } => None,','            Event::Builder { .. } => None,')
    before('world','    pub digital:', '''    pub(crate) builder: crate::builder::Index,
    pub(crate) forms: crate::forms::Forms,''')
    before('world','            Event::Reseeded { seed } => self.seed = *seed,','''            Event::SiteForm {record} => record.project(self,t),
            Event::Builder {record} => record.apply(self,t),''')
    before('world','        if self.pilots.is_empty() { return original; }','''        let original=if self.forms.is_empty(){original}else{mix(original,fnv1a(&serde_json::to_vec(&self.forms).unwrap()))};
        let original=if self.builder.is_empty(){original}else{mix(original,fnv1a(&serde_json::to_vec(&self.builder).unwrap()))};''')
    before('sim','            crate::history::digital::check(&sim.world, seq, t, &ev)?;', '''            if let Event::SiteForm{record}=&ev {record.check(&sim.world,seq,t)?;}
            if let Event::Builder{record}=&ev {record.check(&sim.world,seq,t)?;}''')
    before('replay','        crate::history::digital::check(world, seq, at, ev)?;', '''        if let Event::SiteForm{record}=ev {record.check(world,seq,at)?;}
        if let Event::Builder{record}=ev {record.check(world,seq,at)?;}''')
    p=git('show',POLICY+':core/src/store.rs')
    before('store','    pub fn event_counts(',p[p.index('    pub(crate) fn policy96_current'):p.index('    pub fn event_counts(')])
    before('store','    pub fn begin(','''    pub(crate) fn forms_connection(&self)-> Result<&Connection>{
        if self.in_tx.get()||!self.conn.is_autocommit(){bail!("busy");}
        Ok(&self.conn)
    }
    pub(crate) fn builder_connection(&self)-> Result<&Connection>{self.forms_connection()}''')
    before('builder/mod','mod journal;', 'pub(crate) mod forms_link;')
    put('builder/forms_link.rs',(out/LAB/'bridge.rs').read_text())
    patch('forms/mod.rs','''fn source_available(_: &World, _: &str, _: u32, terms: &Terms, _: SimTime) -> bool {
    terms.source.is_none()
}''','use crate::builder::forms_link::source_available;')
    dest=out/'core/examples/joint104.rs'
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(out/LAB/'joint.rs',dest)
    print('Core-only bridge:',HISTORY,POLICY,BUILDER,out)


if __name__=='__main__':
    assemble(Path(sys.argv[1]).resolve())
