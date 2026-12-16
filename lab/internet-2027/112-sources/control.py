"""Measure the actual R6 CLI without intervention. Run from repo root."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import perf_counter

exe = Path(sys.argv[1]).resolve()
env = {k: v for k, v in os.environ.items() if not k.startswith('AIWORLD_')}


def run(seed, path):
    def cli(command, *args):
        subprocess.run([exe, command, '--db', path, *args], env=env,
                       check=True, stdout=subprocess.DEVNULL)

    cli('new', '--seed', str(seed), '--residents', '32')
    start = perf_counter()
    cli('run', '--days', '14', '--parallel', '0')
    elapsed = perf_counter() - start
    cli('report', '--sample', '0')
    digest = hashlib.sha256()
    posts = follows = marked = 0
    with sqlite3.connect(path) as conn:
        for row in conn.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'):
            digest.update(json.dumps(row, separators=(',', ':')).encode() + b'\n')
            ev = json.loads(row[-1])
            for a in ev.get('actions', []):
                for _, effect in a['effects']:
                    posts += effect['type'] == 'post'
                    follows += effect['type'] == 'follow'
            marked += 'source_receipt' in row[-1]
        minute = int(conn.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
    return dict(seed=seed, minute=minute, events=row[0], posts=posts,
                follows=follows, marked=marked, sha256=digest.hexdigest(),
                ms=round(elapsed * 1000, 2))


for seed in map(int, sys.argv[2:]):
    with tempfile.TemporaryDirectory() as d:
        first = run(seed, Path(d, 'a.db'))
        repeat = run(seed, Path(d, 'aa.db'))
        assert {**first, 'ms': 0} == {**repeat, 'ms': 0}
        print(json.dumps({**first, 'repeat_ms': repeat['ms']}))
