"""Real local R6, disposable worlds and profiles only. Never use a player's directory."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

WIDTHS = [390, 768, 1440]


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@contextmanager
def desktop(data, port, home=None, binary=None):
    base = f'http://127.0.0.1:{port}'
    process = subprocess.Popen([
        binary or os.environ['AIWORLD_BINARY'], '--no-browser',
        '--port', str(port), '--data', str(data)
    ], env=dict(os.environ, AIWORLD_HOME=str(home or Path.cwd()), AIWORLD_SOCIAL='OFF'),
        stdout=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError('Desktop unavailable')
            try:
                with urlopen(base+'/app/api/state', timeout=2):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('Desktop failed to start')
        yield base
    finally:
        process.terminate()
        process.wait(timeout=10)


def client(pw, directory, width):
    return pw.chromium.launch_persistent_context(
        directory, executable_path=os.getenv('CHROMIUM'), headless=True,
        locale='ru-RU', reduced_motion='reduce', viewport={'width': width, 'height': 860},
        args=['--disable-dev-shm-usage'])


def api(context, base):
    def call(path, body=None):
        r = (context.request.get(base + path) if body is None else
             context.request.post(base + path, data=body, headers={'X-AIWorld': '1'}))
        assert r.ok, (path, r.status, r.text()[:250])
        return r.json()
    return call


def spawn(call, seed):
    name = f'Парк {seed}'
    record = call('/app/api/worlds', dict(name=name, residents=60, seed=seed))
    assert record['opened'], record
    call('/api/run', {'days': 7})
    w = call('/api/world')
    assert w['world_id'] == record['id'] and w['now_minutes'] == 10080
    assert len(w['posts']) >= 3, 'Need a real post, no fallback'
    return w


def snapshot(call):
    w = call('/api/world')
    events = []
    while True:
        page = call('/api/events?after='+str(len(events))+'&limit=500')
        events.extend(page['events'])
        if len(events) == page['head_seq']:
            break
        assert page['events'] and len(events) < page['head_seq'] <= 20000
    assert all(e['seq'] == i for i, e in enumerate(events, 1))

    def digest(x):
        return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()

    wallets = [(r['id'], round(r['cash_uah'] * 100)) for r in w['residents']]
    return dict(seed=w['seed'], minute=w['now_minutes'], digest=w['digest'],
                head=len(events), journal=digest(events), wallets=digest(wallets),
                total_minor=sum(n for _, n in wallets), posts=len(w['posts']))


def baseline():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        with desktop(Path(tmp)/'saves', free_port()) as base:
            for i, width in enumerate(WIDTHS):
                ctx = client(pw, Path(tmp)/str(i), width)
                call = api(ctx, base)
                try:
                    w = spawn(call, 101001+i)
                    before = snapshot(call)
                    p = ctx.pages[0]
                    p.goto(base+'/#/social')
                    p.locator('.sx-post').first.wait_for(timeout=9000)
                    record = dict(width=width, world_id=w['world_id'], before=before,
                                  post=w['posts'][0]['id'],
                                  entries=p.locator('[data-nav=browser]').count(),
                                  handoffs=p.locator('[data-browser-post]').count(),
                                  route=p.evaluate('__aiw.PAGES.includes("browser")'))
                    assert not any(record[k] for k in ['entries', 'handoffs', 'route'])
                    assert snapshot(call) == before
                    print(json.dumps(record), flush=True)
                finally:
                    ctx.close()


if __name__ == '__main__':
    baseline()
