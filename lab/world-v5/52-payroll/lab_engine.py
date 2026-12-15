"""Build a separate R6 tree, never touching the original checkout."""
from build import HERE, ROOT, ENV, build
from pathlib import Path
import shutil
import subprocess
import json
import io
import tarfile


def staged(tmp, core=None):
    root = tmp / 'engine'
    root.mkdir()
    for name in ('Cargo.lock', 'Cargo.toml', 'providers.toml', 'lab/study-v1.json', 'lab/fixtures.json'):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, root / name)
    for name in ('.cargo', 'core', 'server', 'app', 'lab/idea_diversity', 'lab/initiatives',
                 'data/world/kyiv-2019', 'data/world/cities', 'data/initiative-needs',
                 'data/initiative-needs-atlas', 'data/taxonomy'):
        if name == 'core' and core:
            archive = subprocess.check_output(['git', 'archive', core, 'core'], cwd=ROOT)
            with tarfile.open(fileobj=io.BytesIO(archive)) as files:
                files.extractall(root, filter='data')
            continue
        shutil.copytree(ROOT / name, root / name, copy_function=shutil.copy,
                        ignore=shutil.ignore_patterns('target', '__pycache__'))
    for f in (ROOT / 'data/world').glob('*.toml'):
        shutil.copy(f, root / 'data/world')
    for flag in (['--check'], []):
        subprocess.run(['git', 'apply', *flag, str(HERE / 'replay.patch')], cwd=root, check=True)
    return root


def binaries(tmp):
    original, guard = tmp / 'original', tmp / 'guard'
    build(ROOT, original)
    build(staged(tmp), guard)
    return original, guard


def execute(exe, *args):
    command = [str(exe), *map(str, args)]
    return json.loads(subprocess.check_output(command, cwd=ROOT, env=ENV, text=True))
