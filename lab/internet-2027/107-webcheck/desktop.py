"""Synthetic R6 profiles only. Bind each run to its own loopback Desktop."""
import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.error
import urllib.request


class Host:
    def __init__(self, origin, proc):
        self.origin = origin
        self.proc = proc

    def api(self, path, data=None, headers=None, expected=200):
        assert path.startswith('/') and not path.startswith('//')
        req = urllib.request.Request(self.origin + path,
                                     None if data is None else json.dumps(data).encode(),
                                     {'Content-Type': 'application/json', 'X-AIWorld': '1', **(headers or {})})
        try:
            res = urllib.request.urlopen(req, timeout=10)
        except urllib.error.HTTPError as error:
            res = error
        with res:
            body = res.read()
            assert res.status == expected, (path, res.status, body[:160])
            if res.status == 200:
                return json.loads(body)
            return res.status

    def create(self, seed):
        save = self.api('/app/api/worlds', dict(name=f'Стенд {seed}', residents=16, seed=seed, studio=False))
        assert save['opened']
        return save['id']

    def snapshot(self):
        state = self.api('/api/world')
        return dict(digest=state['digest'], minute=state['now_minutes'],
                    balance_minor=sum(round(r['cash_uah'] * 100) for r in state['residents']),
                    head=self.api('/api/events?limit=1')['head_seq'])

    def rss_kib(self):
        status = Path(f'/proc/{self.proc.pid}/status')
        if status.exists():
            return int(status.read_text().split('VmRSS:')[1].split()[0])


@contextlib.contextmanager
def desktop(profile, binary, enabled=True):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    flag = '1' if enabled else '0'
    env = dict(os.environ, AIWORLD_HOME=str(Path.cwd()), AIWORLD_SOCIAL='OFF',
               AIWORLD_LIBRARY=flag, AIWORLD_BUILDER=flag, AIWORLD_FORMS=flag, AIWORLD_TEMPLATES=flag)
    proc = subprocess.Popen([binary, '--no-browser', '--port', str(port), '--data', str(profile)],
                            env=env, stdout=subprocess.DEVNULL)
    host = Host(f'http://127.0.0.1:{port}', proc)
    try:
        for _ in range(150):
            assert proc.poll() is None, 'Desktop stopped'
            try:
                host.api('/app/api/state')
                break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('Desktop startup')
        yield host
    finally:
        proc.terminate()
        proc.wait(timeout=10)
