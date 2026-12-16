"""Black-box checks against an isolated, real R6 Desktop. Run from the project root."""
import argparse
import contextlib
import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright


@contextlib.contextmanager
def desktop(data, binary, home=None):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    proc = subprocess.Popen([binary, '--no-browser', '--data', data, '--port', str(port)],
                            env=dict(os.environ, AIWORLD_HOME=str(home or os.getcwd()), AIWORLD_SOCIAL='OFF'),
                            stdout=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError(f'Desktop exited {proc.returncode}')
            try:
                with urllib.request.urlopen(base+'/app/api/state', timeout=2):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError("Desktop unavailable")
        yield base
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def api(browser, base):
    def request(path, **args):
        post = args.pop('_post', False) or bool(args)
        r = (browser.post(base + path, headers={'X-AIWorld':'1'}, data=args)
             if post else browser.get(base + path))
        assert r.ok, (path, r.status, r.text())
        return r.json()
    return request


def sample(browser, base, seed, width, args):
    page = browser.new_page(viewport=dict(width=width, height=860), locale='ru-RU', reduced_motion='reduce')
    page.set_default_timeout(7000)
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    request = api(page.request, base)
    created = request('/app/api/worlds', name=f'Контроль {seed}', residents=60, seed=seed)
    assert created['opened'], created
    w = request('/api/world')
    assert w['world_id'] == created['id']
    rid = w['residents'][0]['id']
    page.goto(base + '/#/people?r=' + str(rid))
    page.locator('.drawer .rh-actions').wait_for()
    result = dict(width=width,seed=seed,world=w['world_id'],resident=rid,digest=w['digest'],
                  date=w['date'],head=request('/api/events?after=0&limit=1')['head_seq'],
                  entries=page.locator('[data-nav="internet"]').count(),
                  profiles=page.locator('.drawer [data-act="internet"]').count())
    if args.baseline:
        assert result['entries'] == result['profiles'] == 0
    assert not errors, errors
    page.close()
    print(json.dumps(result,ensure_ascii=False),flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--binary',type=Path,default=Path(os.environ.get('AIWORLD_BINARY','target/release/AIWorld')))
    ap.add_argument('--baseline',action='store_true')
    ap.add_argument('--seed',type=int,default=98001)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as data, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True,
                                     args=['--disable-dev-shm-usage'])
        print(browser.version,flush=True)
        with desktop(data,args.binary) as base:
            for i, width in enumerate([390,768,1440]):
                sample(browser,base,args.seed+i,width,args)
        browser.close()


if __name__ == '__main__':
    main()
