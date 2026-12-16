"""From the repository root, run a local R6 CLI twice per seed (Linux)."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import perf_counter


def run(binary, seed, path):
    def cli(command, *args):
        subprocess.run([binary, command, '--db', path, *args],
                       env={k: v for k, v in os.environ.items() if not k.startswith('AIWORLD_')},
                       stdout=subprocess.DEVNULL, check=True)

    cli('new', '--seed', str(seed), '--residents', '24')
    start = perf_counter()
    cli('run', '--days', '14', '--parallel', '0')
    ms = round(1000 * (perf_counter() - start), 2)
    cli('report', '--sample', '0')
    h = hashlib.sha256()
    posts = linked = with_app = minutes = count = 0
    with sqlite3.connect(path) as db:
        for row in db.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'):
            h.update(json.dumps(row, ensure_ascii=False, separators=(',', ':')).encode() + b'\n')
            count += 1
            for action in json.loads(row[-1]).get('actions', []):
                for _, delta in action['effects']:
                    if delta['type'] == 'post':
                        posts += 1
                        minutes += action['minutes']
                        linked += 'origin_post_id' in delta or 'trend' in action
                        with_app += 'app_id' in delta or 'trend' in action
    if not count or linked or with_app:
        raise ValueError("empty baseline or unexpected feature enabled")
    return dict(seed=seed, events=count, posts=posts, minutes=minutes, linked=linked,
                with_app=with_app, sha256=h.hexdigest()), ms


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit('baseline.py /path/to/aiworld SEED [SEED...]')
    for s in map(int, sys.argv[2:]):
        with tempfile.TemporaryDirectory() as tmp:
            a, t = run(sys.argv[1], s, Path(tmp, 'a.db'))
            aa, tt = run(sys.argv[1], s, Path(tmp, 'aa.db'))
            if a != aa:
                raise ValueError('A/A mismatch')
            print(json.dumps(dict(a, ms=t, repeat_ms=tt)))
