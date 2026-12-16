"""Prepare a new isolated checkout for three real modules. Does not run other PR scripts."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = 'ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e'
ADDRESS = 'adbee3f6a642a713d0453d8220cc146ef2ecaa34'
LAB = Path("lab/internet-2027/102-builder")


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def assemble(out):
    if out.is_relative_to(ROOT):
        raise ValueError('use an empty sibling, not the working repository')
    out.mkdir()
    for name in ('Cargo.toml', 'Cargo.lock', 'server/Cargo.toml', 'app/Cargo.toml',
                 'lab/fixtures.json', 'lab/study-v1.json', 'lab/initiatives/weights.json',
                 'lab/idea_diversity/local.txt', 'lab/idea_diversity/methods.txt',
                 'lab/idea_diversity/refinements.txt', 'data/world/migration.toml',
                 'data/world/start_cities.toml'):
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, out / name)
    for name in ('core', 'app/src', 'server/src', LAB, 'data/world/kyiv-2019',
                 'data/world/cities', 'data/initiative-needs', 'data/initiative-needs-atlas'):
        shutil.copytree(ROOT/name, out/name, ignore=shutil.ignore_patterns('__pycache__'))

    def put(name, content):
        dest = out / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding='utf8')

    def patch(name, old, new):
        src = (out/name).read_text(encoding='utf8')
        if src.count(old) != 1:
            raise ValueError(f'unexpected source: {name} {old}')
        put(name, src.replace(old, new))

    def before(module, marker, insertion):
        patch('core/src/'+module+'.rs', marker, insertion+'\n'+marker)

    for ref, module, tag, ledger, typ in (
            (REGISTRY, 'registry', 'Registry', 'registry', 'Registry'),
            (ADDRESS, 'addresses', 'Address', 'addresses', 'Book')):
        if git('rev-parse', ref+'^{commit}').decode().strip() != ref:
            raise ValueError('wrong dependency')
        for f in git('ls-tree','-r','--name-only',ref,'--','core/src/'+module).decode().splitlines():
            put(f,git('show',f'{ref}:{f}').decode())
        before('lib','pub mod builder;',f'pub mod {module};')
        before('events','    Builder { record:', f'    {tag} {{ record: Box<crate::{module}::Record> }},')
        before('events','            Event::Builder { .. } => "builder",',
               f'            Event::{tag} {{ .. }} => "{tag.lower()}",')
        before('events','            Event::Builder { .. } => None,',f'            Event::{tag} {{ .. }} => None,')
        before('replay','            Event::Builder { record }',f'            Event::{tag} {{ record }} => record.check(world, seq, at)?,')
        before('sim','            if let Event::Builder { record }',
               f'            if let Event::{tag} {{ record }} = &ev {{ record.check(&sim.world, seq, t)?; }}')
        before('world','    pub(crate) builder:',f'    pub(crate) {ledger}: crate::{module}::{typ},')
        before('world','            Event::Builder { record }',f'            Event::{tag} {{ record }} => record.apply(self,t),')
        before('world','        if self.pilots.is_empty() { return original; }',
               f'        let original=if self.{ledger}.is_empty() {{original}} else {{mix(original,fnv1a(&serde_json::to_vec(&self.{ledger}).unwrap()))}};')
        before('store','    pub(crate) fn builder_connection',
               f'    pub(crate) fn {tag.lower()}_connection(&self) -> Result<&Connection> {{ self.builder_connection() }}')
        marker = 'if kind == "builder" ||'
        patch('server/src/events_db.rs',marker,
              f'if kind == "{tag.lower()}" || payload["type"]=="{tag.lower()}" {{ payload=json!({{"type":"{tag.lower()}"}}); ("{tag.lower()}".to_owned(),None) }} else '+marker)

    # Keep #100's permanent-name support but never reinterpret a post ID as a page ID.
    bridge = git('show',ADDRESS+':lab/internet-2027/100-addresses/bridge.rs').decode()
    put('core/src/registry/bridge.rs',bridge + """
pub(crate) fn builder_site(w: &World, scope: &str, site: u64, owner: u32) -> crate::builder::SiteAccess {
    use crate::builder::SiteAccess::{Closed, Public, PublicWithOwner};
    if !issued(w,scope,site) {
        return Closed;
    }
    let Some(site) = w.registry.assets.get(&site) else {
        return Closed;
    };
    if site.kind()!=Kind::Site || !site.is_public() || site.controller(w)!=Some(owner) {
        return Closed;
    }
    if site.visibility==Visibility::PublicWithOwner && site.owner==Owner::Resident(owner) {
        PublicWithOwner
    } else {
        Public
    }
}
""")
    marker='    let site_id = target.site_id.unwrap_or(target.id);'
    patch('core/src/registry/bridge.rs',marker,
          '    if target.kind==addr::Kind::Page {return crate::builder::addressable(w,target,controller,at);}\n'+marker)
    before('registry/mod','mod journal;','pub(crate) mod bridge;')
    patch('core/src/registry/mod.rs','if registry.names.contains_key(&name) || domains.len() >= 32 {',
          'if w.addresses.occupied(&name, at) || registry.names.contains_key(&name) || domains.len() >= 32 {')
    patch('core/src/addresses/resources.rs','pub(super) const CATALOG: Option<Catalog> = None;',
          '''use crate::registry::bridge;
pub(super) const CATALOG:Option<Catalog>=Some(Catalog{
    permanent:bridge::permanent,reserved:bridge::reserved,published:bridge::published
});''')
    patch('core/src/builder/mod.rs','fn registered_access(_: &World, _: &str, _: u64, _: u32) -> SiteAccess {\n    SiteAccess::Closed\n}',
          '''use crate::registry::bridge::builder_site as registered_access;
pub(crate) fn addressable(w: &World, k: &crate::addresses::ObjectRef, actor: Option<u32>, at: SimTime) -> bool {
    w.builder.belongs(&k.world_id) && w.builder.pages.get(&k.id).is_some_and(|p|
        p.registered && Some(p.site_id)==k.site_id &&
        actor.is_none_or(|id|p.owner_id==id) &&
        p.public_edition(w,&k.world_id,k.version,at).is_some())
}''')
    put('core/examples/joint102.rs',
        '#[path="../../lab/internet-2027/102-builder/run.rs"] mod lab;\n'
        'fn main()->anyhow::Result<()>{ lab::joint::check() }\n')
    with (out / LAB / 'run.rs').open('a', encoding='utf8') as f:
        f.write('\n#[path="joint.rs"] pub mod joint;\n')
    print(f'Prepared #92 {REGISTRY} + #100 {ADDRESS} + #102 in {out}')


if __name__=='__main__':
    assemble(Path(sys.argv[1]).resolve())
