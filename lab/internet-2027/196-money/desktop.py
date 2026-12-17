"""Local-only integration helpers: always use the caller's disposable profile."""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import time

ROOT = Path(__file__).resolve().parents[3]


class Desktop:
    def __init__(self, exe, directory, root=ROOT):
        self.exe, self.root, self.data = Path(exe).resolve(), root, Path(directory)
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / 'settings.json').write_text('{"mode":"mock","check_updates":false}')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        self.url = f'http://127.0.0.1:{self.port}'
        self.proc = None

    def __enter__(self):
        self.proc = subprocess.Popen(
            [self.exe, '--no-browser', '--data', self.data, '--port', str(self.port)],
            cwd=self.root, env={**os.environ, 'AIWORLD_HOME': str(self.root)},
            stdout=subprocess.DEVNULL)
        try:
            for _ in range(300):
                assert self.proc.poll() is None, 'Desktop stopped'
                try:
                    if self.call('/app/api/ping')['pid'] == self.proc.pid:
                        return self
                except OSError:
                    pass
                time.sleep(.05)
            raise TimeoutError('Desktop startup')
        except BaseException:
            self.stop()
            raise

    def __exit__(self, *_):
        self.stop()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)

    def send(self, path, body):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        data = None if body is None else json.dumps(body).encode()
        conn.request('GET' if data is None else 'POST', path, data,
                     {'Content-Type': 'application/json', 'X-AIWorld': '1'})
        return conn

    def call(self, path, body=None, status=200):
        with closing(self.send(path, body)) as conn:
            res = conn.getresponse()
            out = json.loads(res.read())
            assert res.status == status, (path, res.status, out)
            return out

    def create(self, seed):
        new = self.call('/app/api/worlds', dict(name='Lab 196', residents=12, seed=seed))
        assert new['opened'], new
        return new['id']

    def copy(self, src):
        return self.call(f'/app/api/worlds/{src}/duplicate',
                         dict(name='Lab 196 copy', reseed=False))['id']

    def open(self, wid):
        assert self.call(f'/app/api/worlds/{wid}/open', {})['id'] == wid

    def db(self, wid):
        return self.data / 'worlds' / wid / 'world.db'

    def journal(self, wid):
        with closing(sqlite3.connect(self.db(wid).as_uri() + '?mode=ro', uri=True)) as db:
            return db.execute('SELECT seq,t,kind,payload FROM events ORDER BY seq').fetchall()

    def snap(self):
        return self.call('/api/world')

    def cash(self):
        return round(self.snap()['residents'][0]['cash_uah'] * 100)

    def lost(self, wid, body):
        n = len(self.journal(wid))
        # Do not read any HTTP response. Observe commit through a different SQLite connection.
        with closing(self.send('/api/god', body)):
            for _ in range(300):
                if len(self.journal(wid)) == n + 1:
                    self.stop()
                    return
                time.sleep(.01)
            raise TimeoutError('commit was not observed')


def cash_request(minor):
    return dict(targets=[1], ops=[dict(op='add_cash', uah=minor / 100)], note='Lab 196')
