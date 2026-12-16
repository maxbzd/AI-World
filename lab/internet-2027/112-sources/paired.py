"""Compare real old and new R6 binaries on matched saves with AIWORLD_* unset.

Linux: wait4 gives peak RSS of each child, including process start and DB open.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from time import perf_counter

env = {k: v for k, v in os.environ.items() if not k.startswith('AIWORLD_')}


def call(argv, output=subprocess.DEVNULL):
    start = perf_counter()
    with subprocess.Popen(argv, env=env, stdout=output) as p:
        _, rc, usage = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(rc)
        if p.returncode:
            raise RuntimeError((argv, rc))
    return {'ms': round(1000 * (perf_counter() - start), 3),
            'peak_kib': usage.ru_maxrss}


def digest(path):
    h = hashlib.sha256()
    with sqlite3.connect(path) as db:
        for row in db.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'):
            h.update(json.dumps(row, separators=(',', ':')).encode() + b'\n')
            if 'source_receipt' in row[-1]:
                raise ValueError('unexpected intervention')
        minute = int(db.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
    if minute != 20160:
        raise ValueError(minute)
    return {'events': row[0], 'sha256': h.hexdigest()}


def compare(base, patched, seed, path):
    old = path / 'legacy.db'
    call([base, 'new', '--seed', str(seed), '--residents', '32', '--db', old])
    call([base, 'run', '--db', old, '--days', '7', '--parallel', '0'])
    result = {'seed': seed}
    versions = [('base', base), ('off', patched)]
    if seed % 2:
        versions.reverse()
    for variant, exe in versions:
        db = path / (variant + '.db')
        shutil.copy2(old, db)
        result[variant] = call([exe, 'run', '--db', db, '--days', '7', '--parallel', '0'])
        call([exe, 'report', '--db', db, '--sample', '0'])
        log = digest(db)
        if log != result.setdefault('journal', log):
            raise ValueError('different continuation')
    return result


if __name__ == '__main__':
    if len(sys.argv) < 4:
        raise ValueError('BASE_BINARY PATCHED_BINARY SEED [SEED...]')
    base, patched = map(Path, sys.argv[1:3])
    for seed in map(int, sys.argv[3:]):
        with tempfile.TemporaryDirectory() as d:
            print(json.dumps(compare(base, patched, seed, Path(d))))
