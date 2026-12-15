"""Smoke-test shipped files in a disposable, hosted Windows VM, not a user's install."""
import hashlib
import io
import json
import os
from contextlib import contextmanager
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import urllib.request
import zipfile

DIST = Path(__file__).resolve().parents[2] / "dist"


@contextmanager
def preview(exe, scratch, portable):
    exe = exe.resolve()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("AIWORLD_")}
    env.update(APPDATA=str(scratch), AIWORLD_NO_BROWSER="1")
    data = exe.parent / "UserData" if portable else scratch / "AI World Preview"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with subprocess.Popen([str(exe)], cwd=exe.parent, env=env) as proc:
        def call(path, body=None, raw=False):
            req = urllib.request.Request(
                url + path, None if body is None else json.dumps(body).encode(),
                {"X-AIWorld": "1", "Content-Type": "application/json"})
            with opener.open(req, timeout=60) as r:
                return r.read() if raw else json.load(r)
        try:
            url = "http://127.0.0.1:8877"
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError(f"Preview exited: {proc.returncode}")
                try:
                    assert call("/app/api/ping")["pid"] == proc.pid
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError("Preview did not start on its own port")
            st = call("/app/api/state")
            assert st["portable"] == portable and not st["check_updates"]
            assert Path(st["data_dir"]).resolve() == data.resolve(), st
            assert st["version"] == os.environ["AIWORLD_VERSION"], st
            assert st["preview"] and st["commit"] == os.environ["GITHUB_SHA"]
            assert call("/app/api/update?force=1")["preview"]
            assert st["os"] == "windows" and st["port"] == 8877
            assert call("/menu/", raw=True)
            yield call, url
            call("/app/api/quit", {"force": True})
            assert proc.wait(timeout=30) == 0
        finally:
            if proc.poll() is None:
                proc.kill()


def test_world(exe, scratch, portable, saved=None):
    with preview(exe, scratch, portable) as (call, url):
        if saved is None:
            assert call("/app/api/state")["n_worlds"] == 0
            key = call("/app/api/worlds", {"name": "Вечерняя смена", "residents": 20,
                                           "seed": 31})["id"]
            call("/api/run", {"days": 45})
        else:
            key, digest, when = saved
            call(f"/app/api/worlds/{key}/open", {})
            w = call("/api/world")
            assert (w["digest"], w["now_minutes"]) == (digest, when), "progress lost"
            call("/api/run", {"days": 45})
        w = call("/api/world")
        assert w["now_minutes"] == 1440 * (90 if saved else 45), w["date"]
        credential = "fixture-26-not-a-real-service-key"
        masked = call("/app/api/settings", {"keys": {"GROQ_API_KEY": credential}})
        assert credential not in json.dumps(masked)
        export = call(call("/app/api/export", {})["url"], raw=True)
        with zipfile.ZipFile(io.BytesIO(export)) as z:
            assert {"world/world.db", "summary.md", "actions.csv"} <= set(z.namelist())
            assert not any(credential.encode() in z.read(n) for n in z.namelist())
        assert call("/api/world")["digest"] == w["digest"]
        print("portable" if portable else "installed", w["date"], w["digest"],
              "export", hashlib.sha256(export).hexdigest())
        if saved is not None:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 940})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url + "/menu/#worlds")
                page.locator('[data-a="play"]').first.wait_for()
                page.locator('[data-a="play"]').first.click()
                page.wait_for_url(lambda u: "/menu" not in u)
                page.goto(url + "/#/overview")
                page.locator("body.desktop-play .scene-brief [data-scene-lines]").wait_for()
                page.locator("#ov-body[data-date] .ov-lead").wait_for()
                assert page.locator("[data-scene-head] h1").text_content().strip() == "Сцена"
                page.locator("#ov-choose").click()
                page.locator("#ov-query").fill("#1")
                page.locator("[data-pick]").check()
                page.locator("#ov-apply").click()
                page.locator(".ov-watch [data-person='1']").wait_for()
                page.locator("[data-scene-head]").scroll_into_view_if_needed()
                page.screenshot(path=str(DIST / ("preview-portable.jpg" if portable
                                                 else "preview-installed.jpg")), quality=85)
                assert not errors, errors
                browser.close()
        return key, w["digest"], w["now_minutes"]


def main():
    if (os.name != "nt" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("AIWORLD_PREVIEW") != "1" or not __debug__):
        raise RuntimeError("Use the isolated Windows Preview workflow on a fresh hosted runner")
    with TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as tmp:
        root = Path(tmp)
        scratch = root / "roaming"
        stable = scratch / "AI World"
        stable.mkdir(parents=True)
        (stable / "control").write_bytes(b"unchanged")
        with zipfile.ZipFile(DIST / "AIWorld-portable.zip") as z:
            assert z.testzip() is None
            z.extractall(root / "portable")
        portable, = (root / "portable").glob("*/AIWorld.exe")
        assert (portable.parent / "portable.flag").is_file()
        resources = [
            "menu/overture.js", "menu/studio-cast.css", "menu/studio-voice.js",
            "viewer/app/desktop.css", "viewer/app/pages/scene-lines.js",
            "viewer/app/pages/chronicle.js", "ПРОЧТИ-МЕНЯ.txt",
        ]
        plates = sorted((Path("stage") / "viewer/plates").glob("city-*.jpg"))
        assert len(plates) == 8
        resources.extend(str(plate.relative_to("stage")) for plate in plates)
        for name in resources:
            assert (portable.parent / name).read_bytes() == (Path("stage") / name).read_bytes()
        saved = test_world(portable, scratch, True)
        test_world(portable, scratch, True, saved)
        dest = root / "installed"
        exe = dest / "AIWorld.exe"
        saved = None
        for phase in ("install", "reinstall"):
            subprocess.run([str(DIST / "AIWorld-Setup.exe"), "/VERYSILENT", "/NORESTART",
                            "/SUPPRESSMSGBOXES", "/TASKS=", f"/DIR={dest}",
                            f"/LOG={root / phase}.log"], check=True, timeout=300)
            assert exe.read_bytes() == portable.read_bytes()
            assert not (dest / "portable.flag").exists()
            for name in resources:
                assert (dest / name).read_bytes() == (portable.parent / name).read_bytes()
            saved = test_world(exe, scratch, False, saved)
            print(phase, "OK")
        subprocess.run([str(dest / "unins000.exe"), "/VERYSILENT", "/NORESTART",
                        "/SUPPRESSMSGBOXES"], check=True, timeout=300)
        for _ in range(100):
            if not exe.exists():
                break
            time.sleep(.2)
        assert not exe.exists() and not (dest / "providers.toml").exists()
        assert (scratch / "AI World Preview" / "worlds" / saved[0] / "world.db").is_file()
        assert list(stable.iterdir()) == [stable / "control"]
        assert (stable / "control").read_bytes() == b"unchanged"
        print("uninstall, save retained and stable data isolated: OK")


if __name__ == "__main__":
    main()
