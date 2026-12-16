"""Linux pre/post, off by default. No previous user save is opened or modified."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from time import perf_counter


def invoke(binary, path, command, *args):
    flags = [binary, command, '--db', path, *args]
    start = perf_counter()
    with subprocess.Popen(flags, stdout=subprocess.DEVNULL,
                          env={k: v for k, v in os.environ.items() if not k.startswith('AIWORLD_')}) as p:
        _, status, usage = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
        if p.returncode:
            raise subprocess.CalledProcessError(p.returncode, flags)
    return {'rss_kib': usage.ru_maxrss, 'ms': round(1000 * (perf_counter() - start), 2)}


def state(db):
    data = hashlib.sha256()
    total = posts = 0
    with sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True) as conn:
        rows = conn.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq')
        for row in rows:
            data.update(json.dumps(row, ensure_ascii=False, separators=(',', ':')).encode() + b'\n')
            total += 1
            if row[2] == 'action_resolved':
                for action in json.loads(row[-1])['actions']:
                    if 'trend' in action:
                        raise ValueError("unexpected automatic intervention")
                    posts += sum(d['type'] == 'post' for _, d in action['effects'])
        if not total or conn.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'trends130.%'").fetchone()[0]:
            raise ValueError("empty run or mutated legacy receipt")
    return {'sha256': data.hexdigest(), 'events': total, 'posts': posts}


def check(base, off, folder, seed):
    legacy = folder / 'created-by-base.db'
    invoke(base, legacy, 'new', '--seed', str(seed), '--residents', '24')
    invoke(base, legacy, 'run', '--days', '7', '--parallel', '0')
    original = state(legacy)
    variants = [('base', base), ('off', off), ('aa', base), ('bb', off)]
    result = {}
    expected = None
    for name, binary in variants[::1 if seed % 2 else -1]:
        path = folder / (name + '.db')
        shutil.copyfile(legacy, path)
        invoke(binary, path, 'report', '--sample', '0')
        if state(path) != original:
            raise ValueError('opening modified original')
        result[name] = invoke(binary, path, 'run', '--days', '7', '--parallel', '0')
        after = state(path)
        if expected is not None and after != expected:
            raise ValueError(f'journal mismatch {seed} {name}')
        expected = after
        invoke(binary, path, 'report', '--sample', '0')
        if state(path) != after:
            raise ValueError('reopening modified result')
    return dict(seed=seed, **expected, **result)


if __name__ == '__main__':
    if len(sys.argv) < 4:
        raise SystemExit('compare.py /path/to/base /path/to/off SEED [SEED...]')
    for s in map(int, sys.argv[3:]):
        with tempfile.TemporaryDirectory() as tmp:
            print(json.dumps(check(sys.argv[1], sys.argv[2], Path(tmp), s)))
