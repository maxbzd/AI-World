"""Build a pinned, disposable acceptance tree. Does not merge or patch anyone's branch."""
import ast
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[2]
BASE = '5f3e190d7498f94ad6a0635a7e2181822f46b224'
DOC = Path('lab/internet-2027')
PINS = {int(n): v['sha'] for n, v in json.loads((LAB/'manifest.json').read_text()).items()}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def source(n, path):
    return git('show', f'{PINS[n]}:{path}').decode()


def assemble(dst):
    if dst.is_relative_to(ROOT) or dst.exists():
        raise ValueError('Use a new folder outside the checkout')
    for n in (92, 96, 99, 100, 101, 102, 103, 104, 105, 106):
        sha = PINS[n]
        if git('rev-parse', sha+'^{commit}').decode().strip() != sha:
            raise ValueError(f'Wrong object for {n}')
        git('merge-base', '--is-ancestor', BASE, sha)
    dst.mkdir()

    def extract(n, *paths):
        data = git('archive', PINS[n], '--', *paths)
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(dst, filter='data')

    def write(path, body):
        (dst/path).write_text(body)

    def patch(path, needle, replacement):
        body = (dst/path).read_text()
        if body.count(needle) != 1:
            raise ValueError(f'Source changed: {path} {needle}')
        write(path, body.replace(needle, replacement))

    def before(name, needle, extra):
        patch('core/src/'+name+'.rs', needle, extra+'\n'+needle)

    extract(102, 'Cargo.toml', '.cargo', 'core/src', 'core/Cargo.toml', 'server',
            'providers.toml', 'data/world/kyiv-2019', 'data/world/cities', 'data/world/migration.toml',
            'data/world/start_cities.toml', 'data/initiative-needs', 'data/initiative-needs-atlas',
            'lab/fork_lab', 'lab/initiatives/weights.json', 'lab/study-v1.json', 'lab/fixtures.json',
            'lab/idea_diversity/*.txt', 'lab/world-v6/80-social/*.rs', 'viewer', ':(exclude)viewer/data')
    extract(105, 'app', 'Cargo.lock')
    extract(99, DOC/'99-baseline')
    extract(96, 'core/src/policy')
    extract(103, 'core/src/templates')
    extra = source(96, 'core/src/store.rs')
    before('store', '    pub fn event_counts(', extra[extra.index('    pub(crate) fn policy96_current'):
                                                     extra.index('    pub fn event_counts(')])
    before('lib', 'pub mod builder;', 'pub mod policy;\npub mod templates;')
    # Keep a single journal cursor, roster replacement and serial replay.
    registrations = [
        (92, 'registry', 'Registry', 'registry', 'Registry'),
        (100, 'addresses', 'Address', 'addresses', 'Book'),
        (104, 'forms', 'SiteForm', 'forms', 'Forms'),
        (105, 'library', 'Library', 'library', 'Library'),
        (106, 'hosting', 'Hosting', 'hosting', 'Projection'),
    ]
    for n, module, tag, field, typ in registrations:
        extract(n, 'core/src/'+module)
        kind = 'site_form' if n == 104 else tag.lower()
        connection = 'address' if n == 100 else module
        before('lib', 'pub mod builder;', f'pub mod {module};')
        before('events', '    Builder { record:', f'    {tag} {{ record: Box<crate::{module}::Record> }},')
        before('events', '            Event::Builder { .. } => "builder",',
               f'            Event::{tag} {{ .. }} => "{kind}",')
        before('events', '            Event::Builder { .. } => None,', f'            Event::{tag} {{ .. }} => None,')
        order = 'at, seq' if n == 106 else 'seq, at'
        before('replay', '            Event::Builder { record }',
               f'            Event::{tag} {{ record }} => record.check(world, {order})?,')
        before('sim', '            if let Event::Builder { record }',
               f'            if let Event::{tag} {{ record }} = &ev {{ record.check(&sim.world, {order.replace("at","t")})?; }}')
        before('world', '    pub(crate) builder:', f'    pub(crate) {field}: crate::{module}::{typ},')
        action = ('{ if record.check(self, self.journal_revision + 1, t).is_err() { return; } record.project(self, t); }'
                  if n == 104 else 'record.apply(self, t)')
        before('world', '            Event::Builder { record }', f'            Event::{tag} {{ record }} => {action},')
        digest = ('self.hosting.digest(original)' if n == 106 else
                  f'if self.{field}.is_empty() {{original}} else {{mix(original,fnv1a(&serde_json::to_vec(&self.{field}).unwrap()))}}')
        before('world', '        if self.pilots.is_empty() { return original; }', f'        let original={digest};')
        before('store', '    pub(crate) fn builder_connection',
               f'    pub(crate) fn {connection}_connection(&self) -> Result<&Connection> {{ self.builder_connection() }}')
        key = 'if kind == "builder" ||'
        patch('server/src/events_db.rs', key,
              f'if kind == "{kind}" || payload["type"]=="{kind}" {{payload=json!({{"type":"{kind}"}}); ("{kind}".to_owned(),None)}} else '+key)
    # Preserve indexed event checks for forms and hosting, extend to all six.
    store = source(106, 'core/src/store.rs')
    stmt = '        let mut st = self.conn.prepare("SELECT t, payload, seq'
    path = 'core/src/store.rs'
    old = (dst/path).read_text()
    segment = lambda text: text[text.index(stmt):text.index('        Ok(())', text.index(stmt))]
    kinds = 'matches!(kind, "registry"|"address"|"builder"|"site_form"|"library"|"hosting")'
    check = kinds+' || '+kinds.replace('kind,', 'event.kind(),')
    patch(path, segment(old), segment(store).replace('kind == "hosting" || matches!(event, Event::Hosting { .. })', check))

    # Extract only the two literal bridge fragments from the pinned #102 recipe.
    # Never execute its Python code or copy a substitute registry into this PR.
    recipe = source(102, DOC/'102-builder/joint.py')
    strings = [x.value for x in ast.walk(ast.parse(recipe)) if isinstance(x, ast.Constant) and isinstance(x.value, str)]
    def fragment(match):
        found, = [s for s in strings if match in s]
        return found
    write('core/src/registry/bridge.rs', source(100, DOC/'100-addresses/bridge.rs') +
          fragment('pub(crate) fn builder_site'))
    # №92 Public alone does not grant identity visibility. The №102 contract
    # serializes owner_id: exclude this route until disclosure is restored.
    patch('core/src/registry/bridge.rs',
          'a.kind()==Kind::Site && a.is_public() && a.controller(w)==Some(owner)',
          'a.kind()==Kind::Site && a.is_public() && a.visibility==Visibility::PublicWithOwner && a.controller(w)==Some(owner)')
    before('registry/bridge', '    let site_id = target.site_id.unwrap_or(target.id);',
           fragment('if target.kind==addr::Kind::Page').rstrip())
    before('registry/mod', 'mod journal;', 'pub(crate) mod bridge;')
    patch('core/src/registry/mod.rs', 'if registry.names.contains_key(&name) || domains.len() >= 32 {',
          'if w.addresses.occupied(&name, at) || registry.names.contains_key(&name) || domains.len() >= 32 {')
    patch('core/src/addresses/resources.rs', 'pub(super) const CATALOG: Option<Catalog> = None;',
          fragment('CATALOG:Option<Catalog>=Some'))
    patch('core/src/builder/mod.rs', 'fn registered(_: &World, _: &str, _: u64, _: u32) -> bool {\n    false\n}',
          fragment('pub(crate) fn addressable'))
    before('builder/mod', 'mod journal;', 'pub(crate) mod forms_link;')
    write('core/src/builder/forms_link.rs', source(104, DOC/'104-forms/bridge.rs'))
    patch('core/src/forms/mod.rs', '''fn source_available(_: &World, _: &str, _: u32, terms: &Terms, _: SimTime) -> bool {
    terms.source.is_none()
}''', 'use crate::builder::forms_link::source_available;')

    # Server registrations from their actual SHA. Host #101 receives #100's resolver.
    for n, mod in [(101, 'browser'), (103, 'templates'), (104, 'forms')]:
        if n == 101:
            extract(n, 'server/src/browser', 'viewer/app/browser', 'viewer/app/core/router.js',
                    'viewer/app/main.js', 'viewer/app/pages/social.js', 'viewer/app/ui/shell.js')
            write('server/src/browser/addresses.rs', source(101, DOC/'101-browser/resolver100.rs'))
        else:
            extract(n, 'server/src/'+mod+'.rs', 'viewer/'+mod+'.html', 'viewer/app/'+mod)
            person = 'viewer/app/ui/resident.js'
            anchor = next(line for line in (dst/person).read_text().splitlines() if 'R.world.value?.builder ?' in line)
            link, = [v for v in source(n, person).splitlines() if 'R.world.value?.'+mod in v]
            patch(person, anchor, anchor+'\n'+link)
        lib = 'server/src/lib.rs'
        for marker, match in [('mod builder;', f'mod {mod};'), ('        .route("/api/builder",', f'.route("/api/{mod}'),
                              ('        if self.world_id.is_some() && builder::enabled()', f'&& {mod}::enabled()')]:
            additional = [line for line in source(n, lib).splitlines() if match in line]
            if not additional and not (n == 101 and 'enabled' in match):
                raise ValueError(match)
            if additional:
                patch(lib, marker, '\n'.join(additional)+'\n'+marker)

    (dst/'core/examples').mkdir(exist_ok=True)
    shutil.copyfile(LAB/'owner.rs', dst/'core/examples/owner107.rs')
    # Do not modify any pinned source. Only add our Viewer and explicit shell registration.
    shutil.copytree(ROOT/'viewer/app/webcheck', dst/'viewer/app/webcheck')
    shutil.copyfile(ROOT/'viewer/webcheck.html', dst/'viewer/webcheck.html')
    shell = 'viewer/app/ui/shell.js'
    for line in (ROOT/shell).read_text().splitlines():
        if 'webcheck' in line:
            marker = "  { id: 'stats',"
            patch(shell, marker, line+'\n'+marker)
    (dst/'pins.json').write_bytes((LAB/'manifest.json').read_bytes())


if __name__ == '__main__':
    assemble(Path(sys.argv[1]).resolve())
