"""Use only the disposable start.db exported by the Rust test, from the repo root."""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright


def headless(base):
    """Plain localhost, no viewer or graphics. Submit two simultaneous confirmations."""
    def get(path):
        with urlopen(base + "/api/" + path, timeout=10) as response:
            return json.load(response)

    def command(w, action):
        payload = {"digest": w["digest"], "now_minutes": w["now_minutes"], "action": action}
        req = Request(base + "/api/company/1/pilot", data=json.dumps(payload).encode(),
                      headers={"content-type": "application/json"})
        try:
            with urlopen(req, timeout=10) as response:
                return response.status
        except HTTPError as error:
            return error.code

    w = get("world")
    assert w["seed"] == 19001 and "pilot" not in w["businesses"][0]
    t = get("company/1")["pilot_choices"][0]["terms"]
    assert command(w, {"op": "launch", "owner": 1, "idea": 1,
                       "setup_minor": t["setup_minor"], "price_minor": t["price_minor"]}) == 200
    pre = get("world")
    n = get("events?limit=1")["head_seq"]
    act = {"op": "respond", "buyer": 5, "idea": 1,
           "bid": {"kind": "workshop", "subject": "accounting", "price_minor": t["price_minor"]}}
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda _: command(pre, act), range(2)))
    assert codes == [200, 400], codes
    assert get("events?limit=1")["head_seq"] == n + 1
    summary = get("company/1")["pilot"]["summary"]
    assert summary["sold"] == 1 and summary["first"]["price_minor"] == t["price_minor"]
    assert command(get("world"), {"op": "stop", "owner": 1, "idea": 1}) == 200
    assert command(get("world"), dict(act, buyer=6)) == 400
    assert get("company/1")["pilot"]["summary"]["sold"] == 1
    print("PASS headless one writer, duplicate posts", codes, "stop", flush=True)


def check(base, out):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM"),
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1366, "height": 865}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(60000)

        def get(path):
            response = page.request.get(base + "/api/" + path)
            assert response.ok, response.text()
            return response.json()

        def state():
            return get("world")["digest"], get("events?limit=1")["head_seq"]

        def shot(filename):
            page.screenshot(path=out / (filename + ".jpg"), quality=85)

        def reject(w, action):
            before = state()
            response = page.request.post(base + "/api/company/1/pilot", data={
                "now_minutes": w["now_minutes"], "digest": w["digest"], "action": action,
            })
            assert 400 <= response.status < 500, response.text()
            assert state() == before

        before = state()
        world = get("world")
        assert world["seed"] == 19001
        assert "pilot" not in get("company/1")
        page.goto(base + "/#/company/1")
        panel = page.locator("[data-pilot]")
        expect(panel).to_contain_text("Смета небольшого двора")
        assert state() == before
        page.locator("[data-launch]").click()
        expect(panel).to_contain_text("Продаж пока нет")
        assert state()[1] == before[1] + 1
        t = get("company/1")["pilot"]["terms"]
        reject(world, {"op": "respond", "idea": 1, "buyer": 3, "bid": {"kind": "refuse"}})
        reject(get("world"), {"op": "respond", "idea": 1, "buyer": 3,
                              "bid": {"kind": "refuse", "price_minor": 1}})

        def choose(buyer, kind):
            panel.locator("summary").click()
            panel.locator("[data-filter]").fill(str(buyer))
            panel.locator("[data-who]").select_option(str(buyer))
            panel.locator("[data-bid]").select_option(kind)
            panel.locator("[data-answer]").click()

        choose(3, "refuse")
        expect(panel).to_contain_text("Отказы: 1")
        assert get("company/1")["pilot"]["summary"]["net_minor"] == -t["setup_minor"]
        shot("refusal")
        offers = get("company/1")["pilot"]["offers"]
        ix = [i for i, offer in enumerate(offers) if "Урок №" in offer["name"]][-1]
        choose(4, str(ix))
        expect(panel).to_contain_text("Выбрали другое: 1")
        assert get("company/1")["pilot"]["summary"]["first"] is None
        choose(5, "workshop")
        expect(panel).to_contain_text("Первая продажа")
        first = get("company/1")["pilot"]["summary"]["first"]
        assert first["price_minor"] == t["price_minor"] and "buyer" not in first
        assert state()[1] == before[1] + 4
        journal = get(f"events?after={before[1]}")["events"]
        receipt = [d["record"] for e in journal for _, d in e["payload"]["effects"]
                   if d["type"] == "pilot"]
        assert [r["op"] for r in receipt] == ["launch", "refuse", "other", "sale"]
        assert receipt[-1]["price_minor"] == first["price_minor"]
        print("journal", [(e["seq"], e["subject"], r) for e, r in zip(journal, receipt)], flush=True)
        shot("receipt")
        print("checked launch, refusal, alternative, receipt", first, flush=True)
        current = state()
        choose(5, "workshop")
        expect(panel).to_contain_text("Ответ уже зарегистрирован")
        assert state() == current
        page.reload()
        expect(panel).to_contain_text("Первая продажа")
        page.set_viewport_size({"width": 390, "height": 844})
        assert panel.evaluate("e=>e.scrollWidth <= e.clientWidth + 1")
        page.set_viewport_size({"width": 1366, "height": 865})
        page.goto(base + "/#/world")
        page.wait_for_function("document.querySelector('#wd-frame')?.cityWorld?.snapshot?.residents?.length")
        frame = page.wait_for_selector("#wd-frame").content_frame()
        frame.wait_for_function("window.__aiw?.city === 'kyiv' && window.__aiw.ready", timeout=150000)
        assert not frame.evaluate("window.__aiw.errors")
        print("Kyiv loaded", flush=True)
        frame.locator("#inside").click()
        frame.locator('[data-room="office"]').click()
        frame.wait_for_function("window.__aiw.room?.company === 1")
        frame.locator("#roomInfo").click()
        card = frame.get_by_role("button", name="Карточка компании", exact=True)
        expect(card).to_be_visible()
        frame.locator("#roomActor").select_option("2")
        expect(frame.locator("#sheetContent")).not_to_contain_text("Первая продажа")
        frame.locator("#roomActor").select_option("1")
        line = frame.locator("#sheetContent .roomRow").filter(has_text="Первая продажа")
        expect(line).to_contain_text("2019-01-05 · 663,62 ₴")
        address = frame.get_by_role("button", name="Открыть условный адрес", exact=True)
        address.click()
        frame.wait_for_function("window.__aiw.room?.source === 'world'")
        if frame.locator("#roomInfo").get_attribute("aria-pressed") != "true":
            frame.locator("#roomInfo").click()
        expect(frame.locator("#sheetContent")).to_contain_text("Этаж / помещение")
        expect(line).to_contain_text("2019-01-05 · 663,62 ₴")
        print("verified venue", frame.evaluate("window.__aiw.room"), flush=True)
        assert frame.evaluate("window.__aiw.room.company") == 1
        shot("city")
        card.click()
        expect(panel).to_contain_text("Первая продажа")
        assert "c=1" in page.url
        page.keyboard.press("Escape")
        expect(panel).not_to_be_visible()
        page.goto(base + "/#/exchange")
        # The app intentionally retains a hidden map between routes. Check both
        # hiding it and an actual unload, not just the URL.
        expect(page.locator(".world-host.on")).to_have_count(0)
        assert state() == current
        page.reload()
        expect(page.locator("#wd-frame")).to_have_count(0)
        assert state() == current
        assert not errors, errors
        print("PASS company → decision → reload → Kyiv → interior → company; no map writes", current)
        browser.close()


def main():
    binary, fixture, output = map(Path, sys.argv[1:])
    output.mkdir(parents=True, exist_ok=True)
    run(binary, fixture, None)
    run(binary, fixture, output)


def run(binary, fixture, output):
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "test.db"
        shutil.copyfile(fixture / "start.db", db)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        args = [str(binary.resolve()), "--db", str(db), "--port", str(port)]
        if output is None:
            args.extend(["--static", str(Path(tmp) / "no-viewer")])
        server = subprocess.Popen(args, env={**os.environ, "AIWORLD_MIND": "mock"})
        try:
            for _ in range(150):
                try:
                    with urlopen(base + "/api/world", timeout=2):
                        break
                except OSError:
                    time.sleep(.1)
            if output is None:
                headless(base)
            else:
                check(base, output)
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
