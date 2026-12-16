"""Run a private R6 Desktop profile from the repository root."""
import contextlib
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request


@contextlib.contextmanager
def launch(profile, enabled=True, binary=None):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    env = dict(os.environ, AIWORLD_HOME=str(Path.cwd()), AIWORLD_SOCIAL='OFF',
               AIWORLD_FORMS='1' if enabled else '0')
    proc = subprocess.Popen([binary or os.environ['AIWORLD_BINARY'], '--no-browser',
                             '--port', str(port), '--data', str(profile)],
                            env=env, stdout=subprocess.DEVNULL)
    try:
        for _ in range(150):
            if proc.poll() is not None:
                raise RuntimeError(f'Desktop exited: {proc.returncode}')
            try:
                with urllib.request.urlopen(base + '/app/api/state', timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('No Desktop response')
        yield base, proc
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)


def call(ctx, base, path, payload=None):
    url = base + path
    r = (ctx.get(url) if payload is None else
         ctx.post(url, data=payload, headers={'X-AIWorld': '1'}))
    assert r.ok, (path, r.status, r.text()[:300])
    return r.json()
