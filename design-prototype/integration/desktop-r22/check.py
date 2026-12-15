"""Isolated Linux check. Run only on a trusted R2.2 folder produced by play.sh."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, ProxyHandler, build_opener

from playwright.sync_api import expect, sync_playwright

if not __debug__:
    raise SystemExit("Run Python without -O: validation uses assertions.")
cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("build", type=Path, help="Directory containing game/ and start.sh")
cli.add_argument("--browser", help="Optional path to Chromium")
cli.add_argument("--manifest", type=Path, default=Path(__file__).with_name("SHA256SUMS.txt"))
args = cli.parse_args()
build = args.build.resolve()
mount = build / "game"
assert (mount / "AIWorld").is_file()
assert (build / "start.sh").is_file()
assets = {}
for row in args.manifest.read_text().splitlines():
    sha, path = row.split()
    assert path.startswith(("app/ui/", "viewer/")) and ".." not in Path(path).parts
    disk = "menu/" + path[7:] if path.startswith("app/ui/") else path
    assert hashlib.sha256((mount / disk).read_bytes()).hexdigest() == sha, path
    assets["/" + disk.removeprefix("viewer/")] = sha
assert len(assets) == 51
expect.set_options(timeout=12000)


def exercise(browser, scratch):
    data = scratch / "profile"
    data.mkdir()
    mock = dict(mode="mock", keys={}, check_updates=False, paid_ok=False)
    (data / "settings.json").write_text(json.dumps(mock))
    (scratch / "game").symlink_to(mount, target_is_directory=True)
    shutil.copyfile(build / "start.sh", scratch / "start.sh")
    env = dict(HOME=str(scratch), PATH="/usr/bin:/bin", AIWORLD_NO_BROWSER="1",
               LANG="C.UTF-8", XDG_DATA_HOME=str(scratch))
    proc = subprocess.Popen(["bash", "start.sh"], env=env, cwd=scratch,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    http = build_opener(ProxyHandler({}))
    base = None

    def get(path, body=None, raw=False):
        req = Request(base + path, json.dumps(body).encode() if body is not None else None,
                      headers={"X-AIWorld": "1", "Content-Type": "application/json"})
        with http.open(req, timeout=40) as response:
            assert urlparse(response.url).netloc == urlparse(base).netloc
            return response.read() if raw else json.load(response)

    try:
        for _ in range(200):
            assert proc.poll() is None, "Transient app did not start."
            for file in (data / "logs").glob("*.log"):
                match = re.search(r"\bon port (\d+)", file.read_text(errors="replace"))
                if match:
                    base = "http://127.0.0.1:" + match[1]
                    break
            if base:
                break
            time.sleep(0.1)
        assert base and get("/app/api/ping")["pid"] == proc.pid
        state = get("/app/api/state")
        assert Path(state["data_dir"]).resolve() == data.resolve()
        assert state["mode"] == "mock"
        assert not any(state[k] for k in ("n_minds", "n_worlds", "check_updates"))
        assert get("/app/api/worlds", dict(name="Порт", residents=125, seed=2052, open=True))["opened"]
        for path, sha in assets.items():
            assert hashlib.sha256(get(path, raw=True)).hexdigest() == sha, path
        print("PASS: 51/51 staged assets and native HTTP responses.", flush=True)
        get("/api/run", {"days": 7})
        world = get("/api/world")
        worlds = get("/app/api/worlds")
        assert len(world["residents"]) == 125 and world["businesses"]
        assert get("/api/usage")["decision_limit"] == 0

        for w, h, motion in [(1366, 768, "no-preference"), (1024, 576, "reduce"),
                             (1920, 1080, "no-preference")]:
            ctx = browser.new_context(viewport=dict(width=w, height=h), locale="ru-RU",
                                      service_workers="block", reduced_motion=motion)
            issues = []

            def guard(route):
                req = route.request
                url = urlparse(req.url)
                external = url.scheme in ("http", "https") and url.netloc != urlparse(base).netloc
                write = req.method not in ("GET", "HEAD") and url.path != "/app/api/heartbeat"
                if external or write:
                    issues.append((req.method, url.path))
                    return route.abort()
                route.continue_()

            ctx.route("**/*", guard)
            page = ctx.new_page()
            page.set_default_timeout(12000)
            page.on("pageerror", lambda e: issues.append(str(e)[:150]))
            el = page.locator

            def goto(key, selector):
                if key == "settings":
                    el("#play-open").click()
                    el("#nav [data-nav=settings]").click()
                elif key == "exchange":
                    el(".ec [data-go=exchange]").first.click()
                else:
                    el("#play-tabs [data-page=" + key + "]").click()
                expect(el(selector).first).to_be_visible()

            def filters():
                goto("people", "#pp-q")
                status = el("#pp-status").input_value()
                goto("business", "#bz-tbl")
                companies = el("#bz-status .on").get_attribute("data-v")
                goto("exchange", "#ex-chart")
                shares = el("#ex-status .on").get_attribute("data-v")
                goto("rankings", "#rk-lim")
                rank = el(".rk-item.on").get_attribute("data-l")
                goto("news", "#nw-imp")
                importance = el("#nw-imp .on").get_attribute("data-v")
                return [status, companies, shares, rank, importance]

            page.goto(base + "/menu/")
            el(".menu [data-go=worlds]").click()
            for key in ("ren", "dup", "fork"):
                action = el("[data-a=" + key + "]")
                if not action.is_visible():
                    el("details.extras > summary").click()
                action.click()
                el("#dlg-in").fill("Новое имя")
                page.keyboard.press("Tab")
                expect(el("#dlg-no")).to_be_focused()
                page.keyboard.press("Enter")
                expect(el("#modal")).to_be_hidden()
                expect(action).to_be_focused()
                assert not issues and get("/app/api/worlds") == worlds, issues
            el("#top [data-go=play]").click()
            expect(el("#play-tabs a").first).to_be_visible()
            goto("people", "#pp-status")
            el("#pp-status").select_option("dead")
            el("#pp-q").fill("Порт")
            goto("business", "#bz-tbl")
            el("#bz-status [data-v=seek]").click()
            goto("exchange", "#ex-chart")
            el("#ex-status [data-v=delisted]").click()
            goto("rankings", "#rk-lim")
            el(".rk-item[data-l=cash]").click()
            goto("news", "#nw-imp")
            el('#nw-imp [data-v="3"]').click()
            assert filters() == ["dead", "seek", "delisted", "cash", "3"]
            goto("people", "#pp-q")
            expect(el("#pp-q")).to_have_value("Порт")
            goto("settings", "#st-reset")
            expect(el("#pr-api")).to_contain_text("Отвечает")
            if motion == "reduce":
                expect(el("#pr-motion-info")).to_contain_text("системой")
            rows = "() => [...document.querySelectorAll('#pr-names>div')].filter(x=>x.offsetHeight>2).length"
            page.wait_for_function("() => (" + rows + ")()===3")
            el("#st-compact").press("Space")
            page.wait_for_function("() => (" + rows + ")()===5")
            el("#st-motion").press("Space")
            el("#st-reset").click()
            expect(el(".toast.success").first).to_be_visible()
            page.reload()
            expect(el("#st-compact")).to_have_attribute("aria-pressed", "true")
            expect(el("#st-motion")).to_have_attribute("aria-checked", "false")
            assert filters() == ["all", "open", "open", "net_worth", "1"]
            goto("people", "#pp-q")
            expect(el("#pp-q")).to_have_value("")
            assert not issues, issues
            ctx.close()
            assert get("/api/world") == world
            assert get("/app/api/worlds") == worlds
            assert get("/api/usage")["decision_limit"] == 0
            print(f"PASS {w}x{h}: cancel/return focus x3, five filters, density, motion, "
                  "reload, unchanged world and world list.", flush=True)
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


with tempfile.TemporaryDirectory(prefix="aiworld-r22-") as tmp, sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, executable_path=args.browser,
                                 args=["--disable-gpu", "--disable-dev-shm-usage"])
    try:
        print("Chromium", browser.version, flush=True)
        exercise(browser, Path(tmp))
    finally:
        browser.close()
