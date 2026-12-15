"""Run against a disposable MockMind world only. Never opens a player save."""
import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def check(base, screenshots, all_cities):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM"),
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
        page.set_default_timeout(150000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)[:300]))
        page.on("response", lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None)
        result = page.request.post(base + "/api/run", data={"months": 8}, timeout=120000)
        assert result.ok, result.text()
        page.goto(base + "/#/world")
        frame_el = page.wait_for_selector("#wd-frame")
        frame = frame_el.content_frame()
        page.wait_for_function("document.querySelector('#wd-frame').cityWorld?.snapshot?.residents?.length")
        expect(page.locator("#wd-cities button")).to_have_count(9, timeout=30000)
        frame.wait_for_function("window.__aiw?.city === 'kyiv' && window.__aiw.ready")
        assert not frame.evaluate("window.__aiw.errors")
        print("Kyiv scene and game loaded", flush=True)
        if screenshots:
            page.screenshot(path=screenshots / "kyiv.png")
        frame.locator("#inside").click()
        frame.locator('[data-room="flat"]').click()
        frame.wait_for_function("window.__aiw.room?.resident")
        rid = frame.evaluate("window.__aiw.room.resident")
        data = page.request.get(f"{base}/api/resident/{rid}").json()
        print("Home of resident", rid, data["name"], "projects", len(data["initiatives"]), flush=True)
        assert data["id"] == rid and data["initiatives"], "expected an initiative in this fixture"
        frame.locator("#roomInfo").click()
        profile = frame.get_by_role("button", name="Профиль · " + data["name"], exact=True)
        expect(profile).to_be_visible(timeout=30000)
        if screenshots:
            page.screenshot(path=screenshots / "room.png")
        profile.click()
        drawer = page.locator("#dr-body")
        drawer.get_by_role("tab", name="Идеи", exact=True).click()
        expect(drawer.locator(".ideas")).to_be_visible()
        assert f'r={rid}' in page.url
        for item in data["initiatives"]:
            c = item["card"]
            idea = drawer.locator(f'[data-keep="idea-{c["id"]}"]')
            expect(idea).to_contain_text(c["need"])
            if rid in (c["owner"], c["partner"]):
                expect(idea).to_contain_text("Этапы плана")
        if screenshots:
            page.screenshot(path=screenshots / "city-ideas.png")
        page.keyboard.press("Escape")
        expect(drawer.locator(".ideas")).not_to_be_visible()
        assert frame.evaluate("window.__aiw.room.resident") == rid
        if all_cities:
            cities = page.locator("#wd-cities [data-id]").evaluate_all(
                "els => els.map(el => el.dataset.id)"
            )
            assert len(set(cities)) == 9
            for name in cities:
                if name == "kyiv":
                    continue
                page.locator(f'#wd-cities [data-id="{name}"]').click()
                scene = page.locator("#wd-frame").element_handle().content_frame()
                scene.wait_for_url("**/kyiv.html?city=" + name)
                scene.wait_for_function(
                    "name => window.__aiw?.ready && window.__aiw.city === name", arg=name
                )
                state = scene.evaluate("window.__aiw")
                assert not state["errors"] and state["loaded"] == state["expected"], name
                # A panorama may legitimately need no street tiles. Require a real
                # rendered scene even then; equality of two zero counters is not proof.
                assert state["draws"] > 0 and state["triangles"] > 0, name
                assert state["loaded"] > 0 or state["overview"], name
                if screenshots:
                    page.screenshot(path=screenshots / f"{name}.jpg", quality=84)
                print(name, state["loaded"], "tiles,", state["triangles"], "triangles", flush=True)
        assert not errors, errors
        print("PASS city → apartment → resident → ideas → same apartment", flush=True)
        browser.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bin", type=Path, default=Path("target/debug"))
    cli.add_argument("--screenshots", type=Path)
    cli.add_argument("--all-cities", action="store_true")
    args = cli.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    root = Path(__file__).resolve().parents[2]
    exe = ".exe" if os.name == "nt" else ""
    env = dict(os.environ, AIWORLD_MIND="mock")
    env.pop("AIWORLD_LLM_LOG", None)
    with TemporaryDirectory() as folder:
        db = str(Path(folder) / "world.db")
        binaries = args.bin.resolve()
        subprocess.run([binaries / ("aiworld" + exe), "new", "--db", db, "--seed", "7101",
                        "--residents", "16"], check=True, cwd=root, env=env)
        with subprocess.Popen([binaries / ("aiworld-server" + exe), "--db", db, "--port", "0"],
                              stdout=subprocess.PIPE, text=True, env=env, cwd=root) as server:
            try:
                url = server.stdout.readline().strip().split()[-1].rstrip("/")
                assert url.startswith("http://127.0.0.1:")
                check(url, args.screenshots, args.all_cities)
            finally:
                server.terminate()
