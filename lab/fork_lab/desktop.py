"""Isolated real desktop fixture. Only synthetic worlds, never caller's data."""
import contextlib
import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Desktop:
    def __init__(self, data, url):
        self.data = data
        self.url = url

    def call(self, path, body=None):
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"X-AIWorld": "1", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)

    def create(self, seed, residents=20):
        body = {"name": f"Киев · {seed}", "seed": seed, "residents": residents}
        return self.call("/app/api/worlds", body)["id"]

    def db(self, key):
        return self.data / "worlds" / key / "world.db"

    def fingerprint(self, key):
        with contextlib.closing(sqlite3.connect(self.db(key).as_uri() + "?mode=ro", uri=True)) as db:
            # Logical contents, even when the open world still has an active WAL.
            return hashlib.sha256("\n".join(db.iterdump()).encode()).hexdigest()

    def lab(self, key, recipe=None):
        return self.call(f"/app/api/worlds/{key}/experiment", recipe or {})


@contextlib.contextmanager
def desktop(exe):
    with tempfile.TemporaryDirectory(prefix="world23-") as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        data = Path(tmp).resolve()
        api = Desktop(data, f"http://127.0.0.1:{port}")
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1", TMPDIR=tmp, TEMP=tmp, TMP=tmp)
        args = [str(Path(exe).resolve()), "--data", tmp, "--port", str(port), "--no-browser"]
        with subprocess.Popen(args, env=env, cwd=ROOT, stdout=subprocess.DEVNULL) as proc:
            try:
                for _ in range(150):
                    if proc.poll() is not None:
                        raise RuntimeError("AIWorld stopped before startup")
                    try:
                        if api.call("/app/api/ping")["app"] == "aiworld":
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise TimeoutError("AIWorld startup")
                assert Path(api.call("/app/api/state")["data_dir"]).resolve() == data
                yield api
            finally:
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
