"""A local Desktop process with a disposable profile. No real browser session."""
import contextlib
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path


@contextlib.contextmanager
def desktop(data, enabled=True, binary=None):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    env = dict(os.environ, AIWORLD_HOME=str(Path.cwd()), AIWORLD_SOCIAL='OFF',
               AIWORLD_BUILDER='1' if enabled else '0')
    cmd = [binary or os.environ['AIWORLD_BINARY'], '--no-browser', '--data', str(data), '--port', str(port)]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL)
    try:
        for _ in range(150):
            if proc.poll() is not None:
                raise RuntimeError(f'Desktop exited {proc.returncode}')
            try:
                with urllib.request.urlopen(base+'/app/api/state', timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError("Desktop unavailable")
        yield base
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def call(ctx, base, path, data=None):
    r = (ctx.get(base + path) if data is None else
         ctx.post(base + path, data=data, headers={'X-AIWorld': '1'}))
    assert r.ok, (path, r.status, r.text()[:300])
    return r.json()
