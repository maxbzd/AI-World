#!/usr/bin/env python3
"""Run #48's original assertions against #76 without patching the checkout.

Requires a separate *unchanged* clone/worktree of b585133f (not a parent
branch at some later date). Compiles two transient copies, comparing actual
old database files from the first with the second.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[3]
PIN = 'b585133fb3e12fe931af9c99dfe0e8f66b4f4dd7'
LAB = 'lab/world-v5/48-relationships'


def stage(root, destination):
    spec = importlib.util.spec_from_file_location('prev', root / LAB / 'run.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.stage(destination, False)


def build(path, target, example):
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL='0',
               CARGO_BUILD_JOBS='1', CARGO_PROFILE_RELEASE_LTO='false',
               CARGO_PROFILE_RELEASE_CODEGEN_UNITS='256')
    # copytree preserves mtimes. These two path packages have identical
    # names/versions: an old lib can otherwise look fresh in a shared cache.
    # Touch only the private snapshots; separate their core fingerprints too.
    (path / 'core/src/lib.rs').touch()
    historical = example == 'reference'
    if (path / 'core/src/relationships.rs').exists() == historical:
        raise ValueError('wrong snapshot')
    units = 255 if historical else 256
    sp.run(['cargo', '--config', 'profile.release.package.aiworld-core.opt-level=0',
            '--config', f'profile.release.package.aiworld-core.codegen-units={units}',
            'build', '--locked', '--release', '-p', 'aiworld-core', '--example', example],
           cwd=path, env=env, check=True)
    return target / 'release/examples' / (example + ('.exe' if os.name == 'nt' else ''))


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument('old', type=Path)
    old = arg.parse_args().old.resolve()
    if (sp.check_output(['git', 'rev-parse', 'HEAD'], cwd=old, text=True).strip() != PIN
            or sp.check_output(['git', 'status', '--porcelain'], cwd=old)):
        raise ValueError('expected an untouched b585133f checkout')
    with tempfile.TemporaryDirectory(prefix='compare76-') as temp:
        out = Path(temp)
        target = Path(os.environ.get('CARGO_TARGET_DIR', out / 'target')).resolve()
        stage(old, out / 'old')
        previous = build(out / 'old', target, 'reference')
        before = sp.check_output([previous], cwd=out, text=True).splitlines()
        stage(ROOT, out / 'now')
        examples = out / 'now/core/examples'
        # One namespace change + the two new features explicitly OFF.
        # The historical filenames and all assertions are preserved.
        for src, dest in [('experiment', 'check76'), ('checks', 'checks')]:
            data = (old / LAB / (src + '.rs')).read_text(encoding='utf8')
            data = data.replace('lab48::', 'relationships::').replace('.lab48', '.relationships')
            data = data.replace('let options = Options {',
                                'let options = Options { activities:false, express:false,')
            data = data.replace('Sim::create_trial(db, pack()?, seed, n, brain(), options)',
                                'Sim::create_with_relationships(db, pack()?, seed, n, brain(), true, options)')
            (examples / (dest + '.rs')).write_text(data, encoding='utf8')
        current = build(out / 'now', target, 'check76')
        sp.run([current, 'checks'], cwd=out, check=True)
        result = sp.check_output([current, 'legacy'], cwd=out, text=True).strip()
        data = ''.join(f'{480001+i} {16 if i % 2 == 0 else 48} '
                       f'{90 if i % 4 < 2 else 180} A\n' for i in range(8))
        import json
        rows = map(json.loads, sp.check_output([current], cwd=out, text=True, input=data).splitlines())
        after = [f"{r['seed']} {r['digest']} {r['journal']}" for r in rows]
        if before != after or result != before[0]:
            raise ValueError('different reference or legacy journal')
        print('OK: seven #48 groups, eight R6 controls and both old files byte-preserved')


if __name__ == '__main__':
    main()
