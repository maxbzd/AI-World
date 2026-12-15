#!/usr/bin/env python3
"""№43: synthetic group editor, atomic refusal, concurrent confirms and rollback.

Requires aiworld and aiworld-server from the branch. Standard library only.
"""
import argparse
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDITOR = '/api/god/editor'


def seq(db):
    with closing(sqlite3.connect(db)) as conn:
        return conn.execute('select max(seq) from events').fetchone()[0]


def check(base, db, count):
    def request(path=EDITOR, body=None, expected=200):
        url = base + path
        if body is not None:
            url = urllib.request.Request(url, data=json.dumps(body).encode(),
                                         headers={'Content-Type': 'application/json'})
        start = time.monotonic()
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                code, content = response.status, response.read()
        except urllib.error.HTTPError as exc:
            with exc:
                code, content = exc.code, exc.read()
        elapsed = round(time.monotonic() - start, 3)
        if expected is not None:
            assert code == expected, (code, content[:120])
        return code, json.loads(content), elapsed

    targets = list(range(1, count + 1))
    old = seq(db)
    _, snap, elapsed = request(body={'targets': targets})
    current = {f['key']: f for f in snap['fields']}
    assert current['name']['mixed'] and current['name']['value'] is None
    assert len(snap['names']) == count
    print(f'Group {count}, {len(current)} common fields; snapshot {elapsed} s')
    edit = {'targets': targets, 'revision': snap['revision'], 'changes': {'followers': 431}}
    request(body={**edit, 'changes': {'followers': 431, 'age': -1}, 'apply': True},
            expected=400)
    assert old == seq(db) and not list(db.parent.glob('before-edit-*.db'))
    _, view, elapsed = request(body=edit)
    assert any(r['key'] == 'followers' and r['after'] == 431 for r in view['rows'])
    print(f'Preview {elapsed} s; {len(view["rows"])} rows')

    def confirm():
        return request(body={**edit, 'apply': True}, expected=None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(confirm) for _ in range(2)]
        replies = [c.result() for c in calls]
    print('Two confirms (status, s):', [(s, t) for s, _, t in replies])
    assert sorted(s for s, _, _ in replies) == [200, 409]
    _, final, _ = request(body={'targets': targets})
    fields = {f['key']: f for f in final['fields']}
    assert fields['followers']['value'] == 431 and not fields['followers']['mixed']
    assert fields['name']['mixed'] and snap['names'] == final['names']
    backups = list(db.parent.glob('before-edit-*.db'))
    assert len(backups) == 1 and seq(db) == old + 1
    with closing(sqlite3.connect(backups[0])) as conn:
        assert conn.execute('pragma integrity_check').fetchone()[0] == 'ok'
    assert seq(backups[0]) == old
    _, feed, _ = request(f'/api/events?after={old}&limit=5')
    public = json.dumps(feed)
    assert '"changes"' not in public and '"fields": 1' in public
    print('All names unchanged; one event, one valid backup, no changes in feed')


def run(binaries, count):
    env = dict(os.environ, AIWORLD_MIND='mock')
    env.pop('AIWORLD_LLM_LOG', None)
    suffix = '.exe' if os.name == 'nt' else ''
    with tempfile.TemporaryDirectory(prefix='god43-group-') as home:
        db = Path(home) / 'source.db'
        subprocess.run([binaries / ('aiworld' + suffix), 'new', '--db', db,
                        '--seed', '4367', '--residents', str(count)], cwd=ROOT,
                       env=env, check=True, stdout=subprocess.DEVNULL)
        with subprocess.Popen([binaries / ('aiworld-server' + suffix), '--db', db, '--port', '0'],
                              cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE) as server:
            try:
                base = server.stdout.readline().strip().split()[-1].rstrip('/')
                assert base.startswith('http://127.0.0.1:')
                check(base, db, count)
            finally:
                server.terminate()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--bin', type=Path, required=True)
    parser.add_argument('--residents', type=int, default=150)
    args = parser.parse_args()
    if not 5 <= args.residents <= 1000:
        parser.error('expected 5–1000 residents')
    run(args.bin.resolve(), args.residents)
