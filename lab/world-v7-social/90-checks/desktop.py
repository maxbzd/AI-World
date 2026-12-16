"""Drive only the process started here, never an existing Desktop or its saves."""
import contextlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[3]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class Desktop:
    def __init__(self, binary, data, social):
        self.data = data.resolve()
        self.binary = binary.resolve(strict=True)
        self.social = social
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @contextlib.contextmanager
    def start(self, interrupt=False):
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "TEMP", "TMP", "TMPDIR", "LD_LIBRARY_PATH") if k in os.environ}
        env.update(AIWORLD_HOME=str(ROOT), AIWORLD_MIND="mock", HOME=str(self.data))
        if self.social != "OFF":
            env["AIWORLD_SOCIAL"] = self.social
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "settings.json").write_text('{"mode":"mock","check_updates":false}')
        log = self.data / "logs/app.log"
        offset = log.stat().st_size if log.exists() else 0
        proc = subprocess.Popen([self.binary, "--data", self.data, "--port", "0", "--no-browser"],
                                env=env, cwd=ROOT, stdout=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and proc.poll() is None:
                lines = log.read_bytes()[offset:].decode(errors="replace") if log.exists() else ""
                match = re.search(r"start .*? on port (\d+), data ", lines)
                if match:
                    self.base = "http://127.0.0.1:" + match[1]
                    try:
                        state = self.call("/app/api/state")
                    except OSError:
                        pass
                    else:
                        require(Path(state["data_dir"]) == self.data and state["mode"] == "mock"
                                and not state["keys"] and not state["check_updates"], "profile is not isolated")
                        break
                time.sleep(.05)
            else:
                raise RuntimeError("isolated Desktop did not start")
            self.version = state["version"]
            yield self
            if interrupt:  # committed synthetic world, not a kill during a write
                proc.terminate()
                proc.wait(10)
            else:
                require(self.call("/app/api/quit", {})["ok"] and proc.wait(15) == 0, "unclean shutdown")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(10)

    def call(self, path, body=None):
        req = urllib.request.Request(self.base + path,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "X-AIWorld": "1"})
        with self.http.open(req, timeout=120) as r:
            return json.load(r)

    def db_path(self, world):
        require(re.fullmatch(r"w[0-9-]+", world), "world ID")
        db = self.data / "worlds" / world / "world.db"
        require(db.resolve(strict=True) == db, "unexpected save link")
        return db

    def events(self, world):
        db = self.db_path(world)
        with contextlib.closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
            for seq, t, kind, subject, payload in con.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
                yield dict(seq=seq, t=t, kind=kind, subject=subject, payload=json.loads(payload))

    def count_origins(self, world):
        db = self.db_path(world)
        with contextlib.closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
            return sum(1 for (text,) in con.execute(
                """SELECT payload FROM events WHERE kind='action_resolved' AND instr(payload,'follow_origin')>0""")
                       for action in json.loads(text)["actions"] if action.get("follow_origin"))

    def check_damaged_copy(self, world, seq):
        """Corrupt only the *new duplicate* under the runner's temporary data profile."""
        new = self.call(f"/app/api/worlds/{world}/duplicate", {"name": "Тест повреждения", "reseed": False})["id"]
        dst = self.db_path(new)
        require(not dst.samefile(self.db_path(world)) and new != world, "copy not independent")
        require(list(self.events(new)) == list(self.events(world)), "bad copy before mutation")
        with contextlib.closing(sqlite3.connect(dst.as_uri() + "?mode=rw", uri=True)) as con, con:
            payload = json.loads(con.execute("SELECT payload FROM events WHERE seq=?", (seq,)).fetchone()[0])
            origin = payload["actions"][0]["follow_origin"]
            origin["post"] = 99999999
            con.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(payload), seq))
        try:
            self.call(f"/app/api/worlds/{new}/open", {})
        except urllib.error.HTTPError as err:
            msg = json.load(err)["error"]
            require(err.code == 400 and f"№{seq}" in msg and "источник подписки" in msg, "unrelated open failure")
            return dict(recovered_after_interruption=True, changed_seq=seq, http=err.code, message=msg)
        raise ValueError("tampered copy accepted")
