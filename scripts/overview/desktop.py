"""Verify two real same-seed saves in one local desktop browser profile."""
import json
from pathlib import Path
import os
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright, expect

from browser import ENV, ROOT, open_overview, start


def desktop(exe, temp):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"

    def call(path, body=None):
        req = Request(url + path, data=None if body is None else json.dumps(body).encode(),
                      headers={"X-AIWorld": "1", "Content-Type": "application/json"})
        with urlopen(req, timeout=30) as response:
            return json.load(response)

    Path(temp, "settings.json").write_text(json.dumps({"check_updates": False, "mode": "mock"}))
    env = dict(ENV, AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1")
    command = [exe, "--no-browser", "--data", temp, "--port", str(port)]
    with subprocess.Popen(command, env=env, cwd=ROOT) as app:
        try:
            for _ in range(150):
                try:
                    if call("/app/api/ping")["pid"] == app.pid:
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Desktop API not available")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"), args=["--disable-webgl"])
                p, errors, _ = start(browser)
                ids = []
                for n in (1, 2):
                    entry = call("/app/api/worlds", {"name": f"Overview {n}", "residents": 6, "seed": 7101})
                    assert entry["opened"], entry
                    ids.append(entry["id"])
                    p.goto(url+"/")
                    open_overview(p, url)
                    w = call("/api/world")
                    assert w["seed"] == 7101 and w["world_id"] == entry["id"]
                    assert call("/api/news")["overview"]["world_id"] == entry["id"]
                    expect(p.locator(".ov-watch")).to_contain_text("0 из 5")
                    p.locator("#ov-choose").click()
                    p.locator("#ov-query").fill(f"#{n}")
                    p.locator("[data-pick]").check()
                    p.locator("#ov-apply").click()
                    expect(p.locator(f'[data-person="{n}"]')).to_be_visible()
                    assert call("/api/world")["digest"] == w["digest"]
                    p.goto("about:blank")
                assert ids[0] != ids[1]
                for n, world_id in enumerate(ids, 1):
                    call(f"/app/api/worlds/{world_id}/open", {})
                    open_overview(p, url)
                    expect(p.locator(".ov-person")).to_have_count(1)
                    expect(p.locator(f'[data-person="{n}"]')).to_be_visible()
                    p.goto("about:blank")
                assert not errors, errors
                browser.close()
            print("Two real desktop saves: same seed, distinct pins, unchanged worlds OK")
        finally:
            app.terminate()


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        desktop(Path(sys.argv[1]).resolve(), temp)
