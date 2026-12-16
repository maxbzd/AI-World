"""Local Desktop probe, isolated synthetic profiles only."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request


class Local:
    def __init__(self, profile, port, proc):
        self.profile, self.proc = Path(profile), proc
        self.url = f'http://127.0.0.1:{port}'

    def api(self, path, body=None, expect=200, token=None):
        q = urllib.request.Request(self.url + path,
            None if body is None else json.dumps(body).encode(),
            {'Content-Type': 'application/json', 'X-AIWorld': '1'})
        if token:
            q.add_header('X-Library-Token', token)
        try:
            response = urllib.request.urlopen(q, timeout=25)
        except urllib.error.HTTPError as e:
            response = e
        with response:
            raw = response.read()
            assert response.status == expect, (path, response.status, raw[:300])
            return json.loads(raw) if expect == 200 else raw

    def make(self, seed):
        r = self.api('/app/api/worlds', dict(seed=seed, residents=16, name=f'Test-{seed}'))
        assert r['opened'], r
        return r['id']

    def db(self, wid):
        return self.profile / 'worlds' / wid / 'world.db'

    def run(self, wid):
        start = time.monotonic()
        self.api('/api/run', {'days': 7})
        ms = round((time.monotonic() - start) * 1000, 2)
        rss = int(Path(f'/proc/{self.proc.pid}/status').read_text().split('VmHWM:')[1].split()[0])
        self.api('/app/api/world/close', {})
        db = self.db(wid)
        with contextlib.closing(sqlite3.connect(f'file:{db}?mode=ro', uri=True)) as c:
            # A world-close reply may precede the SQLite WAL checkpoint.
            # Count pages in the same read snapshot as the compared rows.
            # The main-file sample is diagnostic only, NOT total storage.
            c.execute("BEGIN")
            page_size = c.execute("PRAGMA page_size").fetchone()[0]
            pages = c.execute("PRAGMA page_count").fetchone()[0]
            rows = c.execute("select t,kind,subject,payload from events where kind <> 'library' order by seq").fetchall()
            return dict(events=len(rows), sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
                        ms=ms, peak_kib=rss, db_bytes=db.stat().st_size,
                        sqlite_pages_bytes=page_size*pages)


@contextlib.contextmanager
def desktop(binary, profile, enable):
    env = dict(os.environ, AIWORLD_HOME=str(Path.cwd()), AIWORLD_LIBRARY='1' if enable else '0')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    with subprocess.Popen([str(binary), '--session-settings', '--no-browser',
                           '--data', str(profile), '--port', str(port)],
                          env=env, stdout=subprocess.DEVNULL) as p:
        h = Local(profile, port, p)
        try:
            for _ in range(200):
                if p.poll() is not None:
                    raise RuntimeError('Desktop stopped')
                try:
                    assert h.api('/app/api/ping')['pid'] == p.pid
                    break
                except OSError:
                    time.sleep(.05)
            else:
                raise TimeoutError('Desktop failed to start')
            h.api('/app/api/settings', {'mode': 'mock', 'check_updates': False})
            assert h.api('/app/api/state')['mode'] == 'mock'
            yield h
        finally:
            p.terminate()
            p.wait(timeout=10)


if __name__ == '__main__':
    import sys
    with tempfile.TemporaryDirectory() as d, desktop(sys.argv[1], d, False) as h:
        wid = h.make(10501)
        h.api('/app/api/library', {'op':'shelf', 'world_id':wid}, expect=404)
        print(json.dumps(dict(seed=10501, library=404, **h.run(wid))))
