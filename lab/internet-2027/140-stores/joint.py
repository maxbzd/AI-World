"""Overlay ONLY the real builder core, in a private, disposable copy. No merge or staging."""
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

BUILDER = '1dcf61eedc342431489bbd8a74a573050c7deeef'
LAB = Path('lab/internet-2027/140-stores')


def show(path):
    return subprocess.check_output(['git','show',f'{BUILDER}:{path}']).decode()


def insert(path, anchor, text):
    dest = tmp/'core/src'/path
    data = dest.read_text()
    assert data.count(anchor) == 1, (path, anchor)
    dest.write_text(data.replace(anchor, text+anchor))


with TemporaryDirectory(prefix='stores-joint-') as temp:
    tmp = Path(temp)
    # Build from the checked-in revision only. Keep the original resource pack.
    archive = tmp/'stores.tar'
    subprocess.run(['git','archive','--output',archive,'HEAD','Cargo.toml','Cargo.lock',
                    'app/Cargo.toml','app/src/main.rs','server/Cargo.toml','server/src/main.rs',
                    'core',str(LAB),'lab/world-v6/80-social','lab/idea_diversity','lab/initiatives/weights.json',
                    'lab/study-v1.json','lab/fixtures.json','data/world/kyiv-2019','data/world/cities',
                    'data/world/start_cities.toml','data/world/migration.toml',
                    'data/initiative-needs','data/initiative-needs-atlas'],check=True)
    subprocess.run(['tar','-xf',archive,'-C',tmp],check=True)
    dest=tmp/'core/src/builder'
    dest.mkdir()
    for name in ['mod.rs','journal.rs','view.rs']:
        (dest/name).write_text(show('core/src/builder/'+name))
    # Modules read verbatim from the pinned revision. The revision counter,
    # studio reconstruction and saved replay are shared, never incremented twice.
    insert('lib.rs','pub mod business;','pub mod builder;\n')
    insert('events.rs','    Stores {','    Builder { record: Box<crate::builder::Record> },\n')
    insert('events.rs','            Event::Stores { .. } => "stores",',
           '            Event::Builder { .. } => "builder",\n')
    insert('events.rs','            Event::Stores { .. } => None,',
           '            Event::Builder { .. } => None,\n')
    insert('world.rs','    pub(crate) stores:', '    pub(crate) builder: crate::builder::Index,\n')
    insert('world.rs','            Event::Stores { record } => {',
           '            Event::Builder { record } => record.apply(self, t),\n')
    insert('world.rs','        let original = if self.stores.is_empty()', '''
        let original = if self.builder.is_empty() { original } else {
            mix(original, fnv1a(&serde_json::to_vec(&self.builder).expect("builder serializes")))
        };
''')
    insert('store.rs','    pub(crate) fn stores_connection', '''
    pub(crate) fn builder_connection(&self) -> Result<&Connection> { self.stores_connection() }
''')
    insert('sim.rs','            if let Event::Stores { record } = &ev {',
           '            if let Event::Builder { record } = &ev {record.check(&sim.world, seq, t)?;}\n')
    insert('replay.rs','            Event::Stores { record } =>',
           '            Event::Builder { record } => record.check(world, seq, at)?,\n')
    with (tmp/LAB/'tests.rs').open('a') as f:
        f.write('\n#[path="joint.rs"]\nmod joint;\n')
    subprocess.run(['cargo','test','--locked','--offline','-p','aiworld-core','--test','stores',
                    '--','--nocapture','--test-threads=1'],cwd=tmp,check=True)
