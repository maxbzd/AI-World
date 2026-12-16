"""Build a temporary integration tree from this checkout and three pinned inputs.

Usage: python3 join.py NEW_DIR [REPO_WITH_DEPENDENCY_OBJECTS]
Never writes into an existing tree. Fetch the three SHAs yourself first.
"""
from pathlib import Path
import shutil
import subprocess
import sys

att = "999e8dddaae40769256a62ccea79f330ca9d4575"
voice = "d4a1059971d73c63318cafdc63483007afcbfe86"
source = "0a1951e91063fcd0a099b30a9560766257c3b351"
dst = Path(sys.argv[1]).resolve()
repo = Path(sys.argv[2] if len(sys.argv) > 2 else '.').resolve()


def git(*args):
    return subprocess.check_output(['git', '-C', str(repo), *args])


def take(sha, name):
    path = dst / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(git('show', f'{sha}:{name}'))


def alter(name, anchor, prefix):
    path = dst / ('core/src/' + name + '.rs')
    s = path.read_text()
    if s.count(anchor) != 1:
        raise ValueError((name, anchor))
    path.write_text(s.replace(anchor, prefix + anchor))


dst.mkdir()
for name in ('Cargo.lock', 'Cargo.toml', 'core', 'app/Cargo.toml', 'app/src/main.rs',
             'server/Cargo.toml', 'server/src', 'data/world/kyiv-2019', 'data/world/cities',
             'data/world/migration.toml', 'data/world/start_cities.toml', 'data/taxonomy',
             'data/initiative-needs/needs.jsonl', 'data/initiative-needs-atlas/needs.jsonl',
             'lab/fixtures.json', 'lab/study-v1.json', 'lab/idea_diversity',
             'lab/initiatives/weights.json', 'lab/world-v6/80-social/run.rs',
             'lab/internet-2027/130-trends'):
    if Path(name).is_dir():
        shutil.copytree(name, dst / name)
    else:
        (dst / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(name, dst / name)

for sha, prefix in [(att, 'core/src/social/reading/attention.rs'),
                    (att, 'core/src/social/reading/attention/'),
                    (voice, 'core/src/social/voices/'),
                    (source, 'core/src/sources/'),
                    (source, 'server/src/events_db/sources.rs')]:
    for item in git('ls-tree', '-r', '--name-only', sha, prefix).decode().splitlines():
        take(sha, item)
for name in ('lib', 'model', 'sim', 'replay', 'studio', 'world', 'store'):
    take(source, 'core/src/' + name + '.rs')

# Keep both modules' independent validators and revisions. These are the
# same hooks as #130, but #112 already selects kind and subject from SQLite.
alter('social', 'pub mod reading;', 'pub mod voices;\n')
alter('social/reading', 'use crate::{', 'pub mod attention;\n')
alter('model', '    pub effects: Vec<(ResidentId, Delta)>,',
      '    #[serde(default, skip_serializing_if = "Option::is_none")]\n'
      '    pub trend: Option<Box<crate::social::trends::Receipt>>,\n')
alter('model', 'follow_origin: None, effects:', 'trend: None, ')
alter('world', '    pub posts: Vec<PostRec>,', '    pub trends: crate::social::trends::Trends,\n')
alter('world', '        self.sources.observe(ev, POSTS_KEEP);',
      '        if crate::social::trends::observe(self, t, ev).is_err() { return; }\n')
alter('world', '        if self.pilots.is_empty() { return original; }',
      '        let original = self.trends.fingerprint().map_or(original, |v| mix(original, v));\n')
alter('replay', '    founders: u32,', '    trends: Option<u64>,\n')
alter('replay', '            founders: 0,', '            trends: crate::social::trends::manifest(c)?,\n')
alter('replay', '        crate::sources::check(world, seq, at, ev)?;',
      '        crate::social::trends::check(world, seq, at, ev)?;\n'
      '        ensure!(at <= self.now || !crate::social::trends::marked(ev), "future");\n')
alter('replay', '        world.now = self.now;',
      '        ensure!(self.trends == world.trends.fingerprint(), "trends");\n')
alter('sim', '            crate::sources::check(&sim.world, seq, t, &ev)?;',
      '            social::trends::check(&sim.world, seq, t, &ev)?;\n')
alter('sim', '        if !saved && crate::sources::count',
      '        anyhow::ensure!(social::trends::manifest(sim.store.trend_db())? == sim.world.trends.fingerprint(), "trends");\n')
alter('store', '    pub(crate) fn sources_db', '    pub(crate) fn trend_db(&self) -> &Connection { &self.conn }\n')
alter('store', 'crate::sources::receipt(&event).is_some()', 'crate::social::trends::marked(&event) || ')
alter('studio', '        self.world.residents.clear();',
      '        self.world.trends.revision = self.world.sources.revision;\n')
server = dst / 'server/src/events_db.rs'
server.write_text(server.read_text().replace('use crate::adapter', 'mod sources;\nuse crate::adapter')
                  .replace('        public_effects(&mut payload);',
                           '        if sources::private(&payload) {\n'
                           '            out.push(json!({"seq":seq, "t":t, "date":format_time(t), "kind":"private", "subject":null, "payload":{"type":"private"}}));\n'
                           '            last=seq;continue;\n'
                           '        }\n        public_effects(&mut payload);'))
shutil.copy2('lab/internet-2027/130-trends/joint.rs', dst / 'core/examples/joint130.rs')
print('Temporary tree:', dst)
