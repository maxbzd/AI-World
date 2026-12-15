"""Playwright against real R6 with isolated ephemeral mock worlds and no user data."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
BASE = "86012594a125a26329bc48994f3e4eafa3d65279"


@contextmanager
def desktop(exe):
    with TemporaryDirectory() as home, socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        base = f"http://127.0.0.1:{port}"

        def call(path, body=None):
            data = json.dumps(body).encode() if body is not None else None
            req = Request(base + path, data, {"Content-Type": "application/json", "X-AIWorld": "1"})
            try:
                with urlopen(req, timeout=90) as res:
                    return json.load(res)
            except HTTPError as error:
                raise ValueError(error.read().decode()[:300]) from error

        Path(home, "settings.json").write_text('{"mode":"mock","check_updates":false}')
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(HOME=home, AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1", AIWORLD_MIND="mock",
                   APPDATA=home, LOCALAPPDATA=home, NO_PROXY="127.0.0.1,localhost",
                   HTTPS_PROXY="http://127.0.0.1:1")
        cmd = [str(Path(exe).resolve()), "--data", home, "--no-browser", "--port", str(port)]
        with subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL) as proc:
            try:
                for _ in range(150):
                    try:
                        if call("/app/api/ping")["pid"] == proc.pid:
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("Desktop unavailable")
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"),
                                                 args=["--disable-dev-shm-usage"])
                    yield browser, base, call
                    browser.close()
            finally:
                proc.terminate()


def world(call, n, seed=54001, custom=False):
    key = call("/app/api/worlds", dict(seed=seed, name=f"Проба {n}", residents=n,
                                       studio=custom))["id"]
    if custom:
        prefix = f"/app/api/studio/{key}/"
        draft = call(prefix + "prepare", {"offline": True})
        for _ in range((n - 1) // 100):
            if not draft.get("remaining"):
                break
            draft = call(prefix + "prepare", {"offline": True})
        people = draft["people"]
        for person in people:
            if person["id"] in (137, 138, 139):
                person.update(name={137: "Марта Зарічна", 138: "Марія Зарічна",
                                    139: "Марта Зарічна"}[person["id"]],
                              age=29 if person["id"] == 137 else 46, sex="female",
                              city="kyiv", district="obolonskyi", profession="Архивист трамвайных звуков",
                              occupation={"field": "music", "schedule": "part_time"}, wage=4300)
        call(prefix + "start", dict(people=people, revision=draft["revision"], photos={}))
    else:
        call("/api/run", {"days": 1})
    snapshot = call("/api/world")
    assert len(snapshot["residents"]) == n and snapshot["world_id"] == key
    return snapshot


def viewer(browser, base, width, baseline=False, height=900):
    p = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
    p.set_default_timeout(8000)
    errors, dossiers = [], []
    p.on("pageerror", lambda error: errors.append(str(error)))
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" and
         "Failed to load resource" not in m.text else None)
    p.on("request", lambda r: dossiers.append(r.url) if "/api/resident/" in r.url else None)
    if baseline:
        old = subprocess.check_output(["git", "show", BASE + ":viewer/app/pages/people.js"], cwd=ROOT)
        p.route("**/app/pages/people.js", lambda r: r.fulfill(content_type="text/javascript", body=old))
    p.goto(base + "/#/people")
    p.wait_for_selector("#pp-q")
    p.evaluate("document.fonts.ready")
    return p, errors, dossiers
