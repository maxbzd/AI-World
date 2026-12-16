"""Offline Desktop probe; isolated synthetic profile per run, no remote service."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[3]
API = "/app/api/wiki"


@contextmanager
def desktop(binary, data, enabled=True, joint=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = f"http://127.0.0.1:{sock.getsockname()[1]}"
    settings = data / "settings.json"
    if not settings.exists():
        settings.write_text(json.dumps({"check_updates": False, "mode": "mock"}))
    env = dict(os.environ, AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1",
               AIWORLD_WIKI=str(int(enabled)), AIWORLD_BUILDER=str(int(joint)),
               AIWORLD_LIBRARY=str(int(joint)))
    cmd = [str(Path(binary).resolve()), "--data", str(data), "--port", host.rsplit(":", 1)[1],
           "--no-browser"]

    def api(path, body=None):
        req = Request(host + path, data=None if body is None else json.dumps(body).encode(),
                      headers={"X-AIWorld": "1", "Content-Type": "application/json"})
        with urlopen(req, timeout=30) as response:
            return json.load(response)

    with subprocess.Popen(cmd, env=env, cwd=ROOT, stdout=subprocess.DEVNULL) as proc:
        try:
            for _ in range(150):
                try:
                    if api("/app/api/ping")["pid"] == proc.pid:
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError("R6 did not start")
            yield host, api, proc
        finally:
            proc.terminate()


def create(api, seed):
    result = api("/app/api/worlds", {"name": f"Книжный двор {seed}", "residents": 24, "seed": seed})
    assert result["opened"], result
    return result["id"]


def dump(data, world):
    db = data / "worlds" / world / "world.db"
    with sqlite3.connect(db) as con:
        rows = con.execute("SELECT seq,t,kind,payload FROM events ORDER BY seq").fetchall()
    return rows


def probe(binary, seed):
    with tempfile.TemporaryDirectory() as tmp, desktop(binary, Path(tmp), False) as (_, api, proc):
        world = create(api, seed)
        try:
            api(API, {"op": "view", "world_id": world})
        except HTTPError as e:
            status = e.code
        else:
            raise AssertionError("OFF exposed a wiki endpoint")
        start = time.monotonic()
        api("/api/run", {"days": 7})
        elapsed = round(1000 * (time.monotonic() - start), 1)
        snapshot = api("/api/world")
        rows = dump(Path(tmp), world)
        assert all(row[2] != "wiki" for row in rows)
        return dict(seed=seed, endpoint=status, events=len(rows),
                    event_sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
                    digest=snapshot["digest"], step_ms=elapsed)


if __name__ == "__main__":
    for n in (11001, 11002):
        print(json.dumps(probe(sys.argv[1], n)))
