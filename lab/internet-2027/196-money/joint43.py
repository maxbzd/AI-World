"""Disposable #43 compatibility check. Does not modify either input or publish an editor."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from desktop import ROOT

EDITOR = '0043d226f71455bd6cbc5f6815d5476aea0ea568'


def replace(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1, (path, old)
    path.write_text(text.replace(old, new))


def block(rel, start, end):
    text = (ROOT / rel).read_text()
    pos = text.index(start)
    return text[pos:text.index(end, pos)]


def overlay(root):
    # Add only our hooks. Leave #43's own Sim::god, editor, schema,
    # backup rules, epoch and Store::last_seq intact.
    for rel in ['core/src/sim/god_confirmation.rs', 'server/src/god_confirmation.rs']:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, root / rel)
    sim = root / 'core/src/sim.rs'
    replace(sim, 'const DISTRESS_COOLDOWN_DAYS:', 'pub mod god_confirmation;\nconst DISTRESS_COOLDOWN_DAYS:')
    hook = '    /// The player acts as God'
    validation = block('core/src/sim.rs', '    fn validate_god(', hook)
    # Deliberately test *only* the AddCash overlap, not a port of Edit.
    validation = validation.replace('        if targets.is_empty()', '''
        self.world.check_targets(targets)?;
        if !matches!(ops, [GodOp::AddCash { .. }]) { bail!("joint lab: AddCash only"); }
        if targets.is_empty()''')
    replace(sim, hook, validation + hook)
    store = root / 'core/src/store.rs'
    replace(store, '    in_tx: Cell<bool>,', '    in_tx: Cell<bool>,\n    opened_version: i64,')
    replace(store, '        Ok(Store { conn, in_tx:', block('core/src/store.rs',
            '        let opened_version =', 'in_tx: Cell::new') + 'in_tx:')
    hook = '    pub fn begin('
    replace(store, hook, block('core/src/store.rs', '    // An independent BEGIN', hook) + hook)
    lib = root / 'server/src/lib.rs'
    replace(lib, 'mod events_db;', 'mod events_db;\nmod god_confirmation;')
    hook = '    let before = s.db(events_db::last_seq).await?;\n    let out = s.query(Box::new(move |sim| adapter::god'
    replace(lib, hook, block('server/src/lib.rs', '    // Never ignore a malformed', hook) + hook)
    adapter = root / 'server/src/adapter.rs'
    hook = '    json!({\n        "seed": w.seed,'
    replace(adapter, hook, block('server/src/adapter.rs', '    let digest = format!', hook) + hook)
    replace(adapter, '        "digest": format!("{:016x}", w.digest()),',
            '        "digest": digest,\n        "god_context": god_context,')


if __name__ == '__main__':
    source = Path(sys.argv[1]).resolve()
    git = ['git', '-C', str(source)]
    assert subprocess.check_output(git + ['rev-parse', 'HEAD']).decode().strip() == EDITOR
    assert not subprocess.check_output(git + ['status', '--porcelain'])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'comparison'
        shutil.copytree(source, root, ignore=shutil.ignore_patterns('.git', 'target', '__pycache__'))
        overlay(root)
        target = Path(tmp) / 'target'
        subprocess.run(['cargo', 'build', '--locked', '--offline', '-j1', '-p', 'aiworld-app',
                        '--target-dir', target], cwd=root, check=True)
        subprocess.run([sys.executable, '-B', Path(__file__).with_name('editor43.py'),
                        target / 'debug' / 'AIWorld', root, sys.argv[2], '--joint'], check=True)
