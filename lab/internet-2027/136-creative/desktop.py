"""Exercise only local mock AIWorld processes and brand-new synthetic profiles."""
from contextlib import contextmanager, closing
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib import request, error


class Desktop:
    def __init__(self, profile, port, process):
        self.home = Path(profile)
        self.url = f'http://127.0.0.1:{port}'
        self.process = process

    def api(self, path, data=None, expect=200, token=None):
        headers = {'X-AIWorld': '1', 'Content-Type': 'application/json'}
        if token:
            headers['X-Creative-Token'] = token
        rq = request.Request(self.url + path, None if data is None else json.dumps(data).encode(), headers)
        try:
            res = request.urlopen(rq, timeout=30)
        except error.HTTPError as exc:
            res = exc
        with res:
            body = res.read()
            assert res.status == expect, (path, res.status, expect, body[:300])
            return json.loads(body) if expect == 200 else res.status

    def make(self, seed):
        result = self.api('/app/api/worlds', dict(name=f'Мастерская {seed}', seed=seed, residents=16))
        assert result['opened']
        return result['id']

    def close(self):
        self.api('/app/api/world/close', {})

    def load(self, world, expect=200):
        return self.api(f'/app/api/worlds/{world}/open', {}, expect)

    def db(self, world):
        return self.home / 'worlds' / world / 'world.db'

    def week(self, world):
        begin = time.perf_counter()
        self.api('/api/run', {'days': 7})
        elapsed_ms = round(1000 * (time.perf_counter() - begin), 2)
        rss = int(Path(f'/proc/{self.process.pid}/status').read_text().split('VmHWM:')[1].split()[0])
        self.close()
        with closing(sqlite3.connect(self.db(world).as_uri() + '?mode=ro', uri=True)) as db:
            db.execute("BEGIN")
            size = db.execute('PRAGMA page_count').fetchone()[0] * db.execute('PRAGMA page_size').fetchone()[0]
            rows = db.execute("SELECT t,kind,subject,payload FROM events WHERE kind!='creative_v1' ORDER BY seq").fetchall()
            count = db.execute("SELECT COUNT(*) FROM events WHERE kind='creative_v1'").fetchone()[0]
            now = int(db.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        actions = [action for _, kind, _, raw in rows if kind == 'action_resolved'
                   for action in json.loads(raw)['actions']]
        effects = [x for a in actions for _, x in a['effects']]
        return dict(ms=elapsed_ms, peak_kib=rss, pages_bytes=size, minute=now,
                    resolved_minutes=sum(a['minutes'] for a in actions),
                    action_cash_minor=sum(x['amount'] for x in effects if x['type']=='cash'),
                    relation_changes=sum(x['type']=='relation' for x in effects),
                    journal_sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
                    ordinary=len(rows), creative=count,
                    actions=sum(kind == 'action_resolved' for _, kind, _, _ in rows),
                    monthly_works=sum(kind == 'work_monthly' for _, kind, _, _ in rows))


@contextmanager
def launch(binary, profile, on=False):
    env = dict(os.environ, AIWORLD_HOME=str(Path.cwd()), AIWORLD_CREATIVE=str(int(on)))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    with subprocess.Popen([str(Path(binary).resolve()), '--no-browser', '--session-settings', '--data',
                           str(profile), '--port', str(port)], stdout=subprocess.DEVNULL, env=env) as proc:
        client = Desktop(profile, port, proc)
        try:
            for _ in range(150):
                assert proc.poll() is None
                try:
                    assert client.api('/app/api/ping')['pid'] == proc.pid
                    break
                except OSError:
                    time.sleep(.05)
            else:
                raise RuntimeError("Desktop not ready")
            client.api('/app/api/settings', {'mode': 'mock', 'check_updates': False})
            assert client.api('/app/api/state')['mode'] == 'mock'
            yield client
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    for seed in (13601, 13602):
        with tempfile.TemporaryDirectory() as f, launch(sys.argv[1], f) as h:
            wid = h.make(seed)
            status = h.api('/app/api/creative', dict(op=dict(kind='read'), world_id=wid), expect=404)
            print(json.dumps(dict(seed=seed, route=status, **h.week(wid))))
