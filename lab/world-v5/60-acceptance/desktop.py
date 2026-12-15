"""Real desktop, isolated settings + temp saves, no credentials from the environment."""
from contextlib import closing, contextmanager
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
from time import sleep
from urllib.request import build_opener, ProxyHandler, Request, HTTPRedirectHandler


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def hash_of(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def cents(uah):
    value = Decimal(str(uah)) * 100
    check(value.is_finite() and value == value.to_integral_value(), "not exact money")
    return int(value)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Desktop:
    def __init__(self, path, port):
        self.path = path
        self.url = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def call(self, path, body=None, raw=False):
        check(path.startswith("/"), "relative game route required")
        req = Request(self.url + path, None if body is None else json.dumps(body).encode(),
                      {"Content-Type": "application/json", "X-AIWorld": "1"})
        with self.opener.open(req, timeout=90) as response:
            return response.read() if raw else json.load(response)

    def db(self, key):
        root = self.path / "worlds"
        result = (root / key / "world.db").resolve()
        check(result.parent.parent == root and result.is_file(), "missing temp world")
        return result

    def query(self, key, sql, *args):
        with closing(sqlite3.connect(self.db(key).as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(sql, args).fetchall()

    def events(self, key):
        return self.query(key, "SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")

    def close(self):
        self.call("/app/api/world/close", {})

    def open(self, key):
        self.call(f"/app/api/worlds/{key}/open", {})
        check(self.call("/app/api/state")["world"]["id"] == key, "wrong active world")

    def clone(self, key):
        copy = self.call(f"/app/api/worlds/{key}/duplicate", {"reseed": False})["id"]
        check(copy != key and not self.db(copy).samefile(self.db(key)), "not a copy")
        check(self.events(key) == self.events(copy), "duplicate changed event stream")
        return copy

    def world(self):
        return self.call("/api/world")

    def resident(self, who):
        return self.call(f"/api/resident/{who}")


@contextmanager
def launch(exe, root, path):
    check((root / "providers.toml").is_file() and (root / "viewer").is_dir(),
          "supply the build's own assets directory")
    path.mkdir(exist_ok=True)
    settings = path / "settings.json"
    if not settings.exists():
        settings.write_text('{"mode":"mock","check_updates":false}')
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    client = Desktop(path, port)
    env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "WINDIR")}
    env.update(AIWORLD_HOME=str(root), AIWORLD_NO_BROWSER="1", HOME=str(path),
               APPDATA=str(path), LOCALAPPDATA=str(path), TEMP=str(path), TMP=str(path),
               TMPDIR=str(path), HTTPS_PROXY="http://127.0.0.1:1", NO_PROXY="127.0.0.1,localhost")
    args = [str(exe), "--data", str(path), "--no-browser", "--port", str(port)]
    with subprocess.Popen(args, env=env, cwd=root, stdout=subprocess.DEVNULL) as proc:
        try:
            for _ in range(200):
                check(proc.poll() is None, "unexpected desktop exit")
                try:
                    check(client.call("/app/api/ping")["pid"] == proc.pid, "another desktop")
                    break
                except OSError:
                    sleep(.1)
            else:
                raise TimeoutError("desktop start")
            st = client.call("/app/api/state")
            check(Path(st["data_dir"]).resolve() == path and not st["check_updates"] and
                  st["mode"] == "mock" and st["keys"] == 0, "not an isolated offline session")
            yield client
            client.call("/app/api/quit", {"force": True})
            check(proc.wait(timeout=15) == 0, "unclean exit")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def studio(app, seed, firm=False):
    key = app.call("/app/api/worlds", dict(seed=seed, name=f"Тест {seed}",
                                           residents=12, studio=True))["id"]
    prefix = f"/app/api/studio/{key}/"
    cast = app.call(prefix + "prepare", {"offline": True})
    people = cast["people"]
    for i, p in enumerate(people):
        p.update(age=32 if i != 2 else 61, city="kyiv", district="pecherskyi", real=False)
        if firm:
            p.update(cash=700000, profession=None, occupation=None, wage=0)
    people[0].update(name="Алла Гай", profession="Мастер звуковых прогулок",
                     occupation=dict(schedule="part_time", field="service"), wage=11111.11)
    people[1].update(name="Никита Гай")
    links = [dict({"from": 1}, to=i, kind=kind, story="Вместе слушали реку",
                  scores=[81, 82, 73, 0, 82, 0]) for i, kind in [(2, "пара"), (3, "родитель")]]
    firms = ([dict(owner=i, name=f"Место {i}", kind=cast["industries"][0]["id"],
                   capital=400000) for i in range(4, 9)] if firm else [])
    app.call(prefix + "start", dict(people=people, photos={}, revision=cast["revision"],
                                    scenario=dict(links=links, firms=firms)))
    return key
