"""Isolated Desktop. Only the generated world below is opened. No keys or personal saves."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen, Request

ROOT = Path(__file__).resolve().parents[3]


@contextmanager
def desktop(exe, seed=59001, count=40, days=40, root=ROOT):
    with TemporaryDirectory() as folder:
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        env = dict(os.environ, AIWORLD_HOME=str(root), AIWORLD_NO_BROWSER="1", AIWORLD_MIND="mock")
        Path(folder, 'settings.json').write_text('{"mode":"mock","check_updates":false}')
        proc = subprocess.Popen([str(Path(exe).resolve()), '--no-browser', '--port', str(port), '--data', folder],
                                cwd=root, env=env)

        def call(path, data=None):
            req = Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                          headers={'X-AIWorld': '1', 'Content-Type': 'application/json'})
            with urlopen(req, timeout=180) as res:
                return json.load(res)

        try:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError('Desktop startup failed')
                try:
                    if call('/app/api/ping')['pid'] == proc.pid:
                        break
                except OSError:
                    pass
                time.sleep(.1)
            else:
                raise RuntimeError('No matching Desktop process')
            call('/app/api/worlds', dict(name='Один день', seed=seed, residents=count))
            if days:
                call('/api/run', dict(days=days))
            yield base, call
        finally:
            proc.terminate()
            proc.wait(timeout=20)
