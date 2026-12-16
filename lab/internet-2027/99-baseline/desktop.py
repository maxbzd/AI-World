"""Independent observer: only the packaged Desktop API and its synthetic on-disk log."""
import contextlib
import datetime as dt
import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

PREVIEW = '379fed83f12f7ed9c58a40473b996f5cbbbf45a5'
SOCIAL = 'b04196908765215c8391114090dabdac032dd2ef'
EPOCH = dt.datetime(2019, 1, 1)
WEEK = 7 * 1440


def require(test, message):
    if not test:
        raise ValueError(message)


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def cash(person):
    value = Decimal(str(person['cash_uah'])) * 100
    require(value == int(value), 'fractional kopeck')
    return int(value)


def calendar(t):
    require(type(t) is int, 'non-integer R6 minute')
    return (EPOCH + dt.timedelta(minutes=t)).strftime('%Y-%m-%d %H:%M')


def binary(build, key):
    home = (build / key).resolve()
    commit = (home / 'commit.txt').read_text().strip()
    require(commit == dict(preview=PREVIEW, social=SOCIAL)[key], 'wrong build')
    with (home / 'AIWorld').open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    require(digest == (home / 'binary.sha256').read_text().split()[0], 'binary hash')
    for file in ['world/kyiv-2019/world.toml', 'world/migration.toml', 'world/start_cities.toml']:
        require((home / 'data' / file).is_file(), file)
    return dict(commit_sha=commit, sha256=digest)


class Client:
    def __init__(self, port, data, pid):
        self.url = f'http://127.0.0.1:{port}'
        self.data = data
        self.pid = pid
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def __call__(self, path, body=None):
        request = urllib.request.Request(
            self.url + path, data=None if body is None else json.dumps(body).encode(),
            headers={'X-AIWorld': '1', 'Content-Type': 'application/json'})
        with self.opener.open(request, timeout=45) as response:
            require(response.url == self.url + path, 'redirect')
            return json.load(response)

    def create(self, seed):
        r = self('/app/api/worlds', dict(name='Контроль №99', residents=60, seed=seed))
        require(r['opened'] is True, 'cannot open new world')
        return r['id']

    def reopen(self, wid):
        r = self(f'/app/api/worlds/{wid}/open', {})
        require(r['id'] == wid and r['ok'] is True, 'wrong reopened world')

    def peak_kib(self):
        status = Path(f'/proc/{self.pid}/status').read_text()
        return int(next(x.split()[1] for x in status.splitlines() if x.startswith('VmHWM:')))


@contextlib.contextmanager
def desktop(home, data, rule='OFF'):
    home, data = home.resolve(), data.resolve()
    data.mkdir(exist_ok=True)
    # Only called in a newly-created temporary directory, never on a player's profile.
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [home / 'AIWorld', '--data', data, '--port', str(port), '--no-browser'],
        cwd=home, env=dict(AIWORLD_HOME=str(home), AIWORLD_SOCIAL=rule,
                           HOME=str(data), PATH=os.defpath, TOKIO_WORKER_THREADS='2'),
        stdout=subprocess.DEVNULL)
    try:
        app = Client(port, data, proc.pid)
        for _ in range(120):
            require(proc.poll() is None, 'app exited')
            try:
                info = app('/app/api/state')
                break
            except OSError:
                time.sleep(.05)
        else:
            raise TimeoutError('Desktop did not start')
        require(info['data_dir'] == str(data) and info['mode'] == 'mock' and not info['keys']
                and info['preview'] and not info['check_updates'], 'wrong instance/settings')
        yield app
    finally:
        if proc.poll() is None:
            proc.terminate()  # No graceful export; the next process must recover a committed WAL.
        proc.wait(timeout=15)


def journal(folder):
    """Read-only, after Desktop has confirmed the turn; no extra event store."""
    db = folder / 'world.db'
    with contextlib.closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as con:
        require(con.execute('PRAGMA quick_check').fetchall() == [('ok',)], 'SQLite')
        now, = con.execute("SELECT value FROM meta WHERE key='now'").fetchone()
        rows = con.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq').fetchall()
    require(len(rows) > 60 and rows[0][2] == 'world_created', 'empty/missing founders')
    require(all(i == r[0] for i, r in enumerate(rows, 1)), 'non-contiguous history')
    return int(now), rows


def snapshot(app, wid, seed, minute):
    folder = app.data / 'worlds' / wid
    meta = json.loads((folder / 'meta.json').read_text())
    w = app('/api/world')
    now, rows = journal(folder)
    require(w['world_id'] == meta['id'] == wid, 'world_id')
    require(w['seed'] == meta['seed'] == seed == json.loads(rows[0][4])['seed'], 'seed')
    require(now == w['now_minutes'] == minute and w['date'] == calendar(now)[:10], 'clock')
    require(len(w['residents']) >= 60 and w['residents'][0]['id'] == 1, 'resident')
    # Check every public event against the independent cursor, clock and actor;
    # never require replay-only payloads in the observer projection.
    offset = 0
    while offset < len(rows):
        response = app(f'/api/events?after={offset}&limit=257')
        require(response['head_seq'] == len(rows) and response['events'], 'lost log page')
        for record in response['events']:
            seq, t, kind, subject, _ = rows[offset]
            require([record[k] for k in ['seq', 't', 'kind', 'subject', 'date']]
                    == [seq, t, kind, subject, calendar(t)], f'public event {seq}')
            offset += 1
        require(response['last_seq'] == offset, 'cursor')
    people = w['residents']
    actions = [a for row in rows if row[2] == 'action_resolved'
               for a in json.loads(row[4])['actions'] if a['ok']]
    wallets = [(p['id'], cash(p)) for p in people]
    # Same random seed does not imply same world. Only compare content AFTER the
    # identity check. Distinct profiles have distinct runtime addresses.
    normalized = {k: v for k, v in w.items() if k != 'world_id'}
    return dict(minute=now, date=w['date'], digest=w['digest'], state_sha256=sha(normalized),
                revision=len(rows), journal_sha256=sha(rows), hero_minor=wallets[0][1],
                wallet_sha256=sha(wallets), resident_minor=sum(c for _, c in wallets),
                following=sum(len(p['following']) for p in people),
                relation_entries=sum(len(p['relations']) for p in people),
                actions=len(actions), minutes=sum(a['minutes'] for a in actions),
                sourced=sum(a.get('follow_origin') is not None for a in actions),
                last_event=list(rows[-1][:4]))
