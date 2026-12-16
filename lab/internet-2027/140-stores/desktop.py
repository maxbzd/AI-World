"""Single-user synthetic R6 Desktop only. Never points at the current player profile."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import urlopen, Request


class Game:
    def __init__(self, url, proc):
        self.url = url
        self.proc = proc

    def call(self, path, data=None, actor=None, status=200):
        headers = {'X-AIWorld': '1', 'Content-Type': 'application/json'}
        if actor:
            headers['X-Stores-Actor'] = str(actor)
        req = Request(self.url + path, headers=headers,
                      data=None if data is None else json.dumps(data).encode())
        try:
            res = urlopen(req, timeout=30)
        except HTTPError as err:
            res = err
        with res:
            raw = res.read().decode()
            assert res.status == status, (path, res.status, raw[:500])
        return json.loads(raw) if status == 200 else raw

    def start(self, seed):
        created = self.call('/app/api/worlds', dict(name=f'Мир {seed}', residents=16,
                                                     seed=seed, studio=True))
        assert created['opened']
        self.world = created['id']
        studio = f'/app/api/studio/{self.world}'
        cast = self.call(studio + '/prepare', dict(offline=True))
        people = cast['people']
        for p in people[:4]:
            p.update(age=34, cash=600000, city='kyiv', district='podilskyi')
        owner, buyer, other, poor = (p['id'] for p in people[:4])
        people[3]['cash'] = 0
        firms = [dict(owner=owner, name='Ветка и лён', kind='manufacturing', capital=300000),
                 dict(owner=other, name='Ветка и лён', kind='retail_shop', capital=75000)]
        assert self.call(studio + '/start', dict(people=people, revision=cast['revision'],
                                                  photos={}, scenario=dict(firms=firms)))['ok']
        self.owner, self.buyer, self.other, self.poor = owner, buyer, other, poor
        return self.world

    def state(self):
        w = self.call('/api/world')
        return dict(digest=w['digest'], head=self.call('/api/events?limit=1')['head_seq'],
                    minute=w['now_minutes'],
                    buyers=[round(100*r['cash_uah']) for r in w['residents'][:4]],
                    tills=[round(100*b['cash_uah']) for b in w['businesses']])

    def rss(self):
        return int(next(line.split()[1] for line in Path(f'/proc/{self.proc.pid}/status')
                        .read_text().splitlines() if line.startswith('VmHWM:')))

    def step(self):
        start = time.perf_counter()
        self.call('/api/run', dict(days=1))
        return round(1000*(time.perf_counter()-start), 2)


@contextmanager
def desktop(data, enabled=True, binary=None, builder=False):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, AIWORLD_HOME=str(Path.cwd()), AIWORLD_SOCIAL='OFF',
               AIWORLD_MIND='mock', AIWORLD_STORES=str(int(enabled)),
               AIWORLD_BUILDER=str(int(builder)))
    proc = subprocess.Popen([binary or os.environ['AIWORLD_BINARY'], '--no-browser',
                             '--data', str(data), '--port', str(port)],
                            stdout=subprocess.DEVNULL, env=env)
    game = Game(f'http://127.0.0.1:{port}', proc)
    try:
        for _ in range(150):
            assert proc.poll() is None, 'Desktop exited'
            try:
                game.call('/app/api/state')
                break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('Desktop unavailable')
        yield game
    finally:
        proc.terminate()
        proc.wait(timeout=10)
