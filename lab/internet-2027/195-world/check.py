"""Linux Desktop + Chromium regression. No existing listener, profile, keys or saved worlds."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
from contextlib import closing, contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]


class Session:
    def __init__(self, data, port):
        self.base = f"http://127.0.0.1:{port}"
        self.data = data
        self.local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.errors = []

    def call(self, path, body=None, headers=None):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode() if body is not None else None,
            headers={"X-AIWorld": "1", "Content-Type": "application/json", **(headers or {})})
        with self.local.open(req, timeout=90) as r:
            return json.load(r)

    def create(self, seed, run=None):
        key = self.call("/app/api/worlds", {"seed": seed, "residents": 60, "name": f"Тест {seed}"})["id"]
        if run:
            self.call("/api/run", run)
        snapshot = self.call("/api/world")
        assert snapshot["world_id"] == key and snapshot["seed"] == seed
        return key

    def open(self, key):
        self.call(f"/app/api/worlds/{key}/open", {})
        assert self.call("/api/world")["world_id"] == key

    def journal(self, key):
        assert re.fullmatch(r"w[\d-]+", key)
        path = self.data / "worlds" / key / "world.db"
        assert path.resolve(strict=True) == path
        digest = hashlib.sha256()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            for row in db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
                digest.update(json.dumps(row, separators=(",", ":")).encode() + b"\n")
        return digest.hexdigest()

    def page(self, browser, width):
        p = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
        p.set_default_timeout(12000)
        p.on("pageerror", lambda e: self.errors.append(str(e)))

        def allow(route):
            url = route.request.url
            if not url.startswith(self.base + "/"):
                self.errors.append("non-local request")
                return route.abort()
            path = url[len(self.base):]
            if route.request.method != "GET" and path != "/app/api/heartbeat":
                self.errors.append(route.request.method + " " + path)
            route.continue_()

        p.route("**/*", allow)
        return p


@contextmanager
def desktop(args):
    with tempfile.TemporaryDirectory(prefix="world-195-") as name:
        data = Path(name).resolve()
        (data / "settings.json").write_text('{"mode":"mock","check_updates":false}')
        env = dict(PATH=os.environ["PATH"], HOME=str(data), AIWORLD_HOME=str(args.root),
                   AIWORLD_MIND="mock", AIWORLD_SOCIAL="C")
        log = data / "logs/app.log"
        proc = subprocess.Popen([args.bin, "--data", data, "--port", "0", "--no-browser"],
                                cwd=args.root, env=env, stdout=subprocess.DEVNULL)
        try:
            for _ in range(250):
                assert proc.poll() is None, "Desktop exited"
                time.sleep(.05)
                m = log.exists() and re.search(r"start .*? on port (\d+), data ", log.read_text())
                if m:
                    s = Session(data, m[1])
                    try:
                        info = s.call("/app/api/state")
                    except OSError:
                        continue
                    assert Path(info["data_dir"]) == data and info["mode"] == "mock"
                    assert not info["keys"] and not info["check_updates"]
                    break
            else:
                raise RuntimeError("Desktop did not start")
            yield s
            assert not s.errors, s.errors
            assert s.call("/app/api/quit", {})["ok"] and proc.wait(15) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(10)


def feed(p, s, key):
    p.goto(s.base + "/#/social")
    p.evaluate("window.sameDocument = true")
    ready(p, key)


def ready(p, key):
    p.wait_for_function("key=>window.__aiw?.R.world.value?.world_id===key", arg=key)
    p.wait_for_selector("#sx-confirmed")
    p.wait_for_function("""async()=> (await import('/app/core/social.js')).SX.history.state === 'done'
        && !document.querySelector('.rd-discreet[role=status],.rd-warning')""")
    p.wait_for_function("window.__aiw.R.world.loading===false")
    assert p.evaluate("window.sameDocument")


def refresh(p):
    p.keyboard.press("Control+k")
    p.fill("#pal-q", "Обновить данные")
    p.locator("#pal-list").get_by_text("Обновить данные", exact=True).click()
    p.mouse.move(0, 0)


def cards(p):
    return p.locator(".sx-post").evaluate_all(r"""nodes=>nodes.map(e=>{
      const a = e.querySelector('.who button');
      return [Number(e.querySelector('[data-trail]').dataset.trail), Number(a.dataset.r),
        a.innerText, e.querySelector('.sx-text').innerText,
        ...Array.from(e.querySelectorAll('.sx-metrics span[aria-label]'), x=>Number(x.innerText.replace(/\s/g,'')))];
    })""")


def dossier(p):
    p.locator(".sx-post .who button").first.press("Enter")
    p.wait_for_selector(".dr-tabs")
    return p.inner_text(".rh-main h2")


def matrix(s, browser, seed, width):
    a = s.create(seed, {"months": 1})
    p = s.page(browser, width)
    feed(p, s, a)
    previous = cards(p)
    assert previous
    before = s.journal(a)
    s.call("/app/api/world/close", {})
    b = s.create(seed+1, {"days": 14})
    snapshot = s.call("/api/world")
    refs = {r["id"]: r["name"] for r in snapshot["residents"]}
    assert previous[0][2] != refs[previous[0][1]], "need colliding IDs with distinct names"
    paused = s.journal(b)
    refresh(p)
    ready(p, b)
    other = s.page(browser, width)
    feed(other, s, b)
    control = cards(other)
    assert control and all(len(row) == 6 and refs[row[1]] == row[2] for row in control)
    other.close()
    got = cards(p)
    assert got
    expected = {x[0]: x for x in control}
    foreign = sum(x[0] not in expected or expected[x[0]][:4] != x[:4] for x in got)
    ratings = sum(x[0] in expected and expected[x[0]][4:] != x[4:] for x in got)
    wrong = 0
    links = got if got == control else got[:1]
    for i, row in enumerate(links):
        p.locator(".sx-post .who button").nth(i).press("Enter")
        p.wait_for_selector(".dr-tabs")
        opened = p.inner_text(".rh-main h2")
        if i == 0:
            name = opened
        wrong += opened != row[2] or opened != refs[row[1]] or p.evaluate("__aiw.route.r") != row[1]
        p.keyboard.press("Escape")
        p.wait_for_selector(".rh-main h2", state="detached")
    assert p.evaluate("window.sameDocument")
    p.close()
    assert before == s.journal(a) and paused == s.journal(b)
    assert snapshot["digest"] == s.call("/api/world")["digest"]
    print(json.dumps(dict(seed=seed, width=width, rows=len(got), fresh=len(control),
                          foreign=foreign, rating_errors=ratings, links=len(links), wrong_links=wrong,
                          card=got[0][2], dossier=name, journal=paused), ensure_ascii=False), flush=True)
    return control == got and not wrong


def main():
    assert __debug__, "Do not disable assertions"
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--width", nargs="+", type=int, default=[390, 768, 1440])
    parser.add_argument("--seed", nargs="+", type=int, default=[90001, 90901])
    args = parser.parse_args()
    args.bin = args.bin.resolve(strict=True)
    args.root = args.root.resolve(strict=True)
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"), headless=True,
                                    args=["--disable-dev-shm-usage"])
        print("Chromium", browser.version, flush=True)
        for width in args.width:
            for seed in args.seed:
                with desktop(args) as s:
                    results.append(matrix(s, browser, seed, width))
        browser.close()
    assert results and all(results), "live tab differs from new tab"


if __name__ == "__main__":
    main()
