"""Disposable builds and newly created worlds. Never access a player profile."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from contextlib import closing

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[2]
BASE = '0fa13f31caf0718bbce20ee7916ca72a648cbe9b'
ENV = {k: v for k, v in os.environ.items() if not k.startswith('AIWORLD_')}
SOURCES = ('Cargo.lock', 'Cargo.toml', 'providers.toml', 'lab/study-v1.json',
           'lab/fixtures.json', '.cargo', 'core', 'server', 'app', 'lab/idea_diversity',
           'lab/initiatives', 'data/world/kyiv-2019', 'data/world/cities',
           'data/initiative-needs', 'data/initiative-needs-atlas', 'data/taxonomy',
           'data/world/migration.toml', 'data/world/start_cities.toml')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fingerprint(db, limit=2**63-1):
    h = hashlib.sha256()
    with closing(sqlite3.connect(db)) as c:
        for row in c.execute('SELECT seq,t,kind,subject,payload FROM events '
                             'WHERE seq<=? ORDER BY seq', (limit,)):
            h.update(json.dumps(row, separators=(',', ':')).encode() + b'\n')
    return h.hexdigest()


def run(args, cwd, **opts):
    return subprocess.run(args, cwd=cwd, check=True, env=ENV, **opts)


def stage(tmp, name):
    clone = tmp / name
    clone.mkdir()
    for f in SOURCES:
        src, dst = ROOT / f, clone / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, copy_function=shutil.copy,
                            ignore=shutil.ignore_patterns('target', '__pycache__'))
        else:
            shutil.copy(src, dst)
    for patch in {'base': (), 'safe': ('guard.patch',),
                  'lab': ('guard.patch', 'prototype.patch')}[name]:
        for args in (['--check'], []):
            run(['git', 'apply', *args, str(LAB / patch)], clone)
    if name == 'lab':
        shutil.copy(LAB / 'period.rs', clone / 'core/src/period.rs')
    if name == 'safe':
        return clone
    with (clone / 'core/Cargo.toml').open('a', encoding='utf-8') as stream:
        stream.write('\n[features]\nperiod71 = []\n')
    example = clone / 'core/examples/payroll71'
    example.mkdir()
    for source in ('main.rs', 'audit.rs', 'cases.rs'):
        shutil.copy(LAB / source, example / source)
    return clone


def build(tmp, name):
    root = stage(tmp, name)
    args = ['cargo', 'build', '--release', '--locked', '-j1', '-p', 'aiworld-core',
            '--example', 'payroll71', '--message-format=json-render-diagnostics']
    if name == 'lab':
        args += ['--features', 'period71']
    result = run(args, root, text=True, stdout=subprocess.PIPE)
    paths = [item['executable'] for item in map(json.loads, result.stdout.splitlines())
             if item.get('executable') and item['target']['name'] == 'payroll71']
    require(len(paths) == 1, 'no unique executable')
    exe = tmp / ('observer-' + name)
    shutil.copy(paths[0], exe)
    return exe


def core_tests(tmp):
    root = stage(tmp, 'safe')
    run(['cargo', 'test', '--release', '--locked', '-p', 'aiworld-core', '-j1', '--lib',
         '--test', 'engine', '--test', 'scale_replay', '--test', 'studio_next',
         '--test', 'personal', '--', '--test-threads=1'], root)
    run(['git', 'apply', '-R', str(LAB / 'guard.patch')], root)
    require((root / 'core/src/replay.rs').read_bytes() ==
            (ROOT / 'core/src/replay.rs').read_bytes(), 'reverse patch')


def execute(exe, *args):
    p = run([str(exe), *map(str, args)], ROOT, text=True, stdout=subprocess.PIPE)
    return json.loads(p.stdout)
