"""Run an original game through real loopback HTTP, CLI, SQLite and Chromium."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect
from owner import Demo, PUBLISH, BUY, start, ex, request, require, journal
from serve import cli, server


def check(seed, out):
    out.mkdir(exist_ok=True, parents=True)
    errors, external, shots = [], [], []
    require(os.environ.get("AIWORLD_GAMES") == "1")
    expect.set_options(timeout=15000)
    with ExitStack() as stack:
        db = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "world.db"
        a, b, c = start(db, seed)
        d = Demo(db, a, b, c)
        engine = stack.enter_context(sync_playwright())
        browser = engine.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        stack.callback(browser.close)

        def view(actor):
            http = stack.enter_context(server(db, a, actor))
            threading.Thread(target=http.serve_forever, daemon=True).start()
            stack.callback(http.shutdown)
            p = browser.new_page(viewport={"width": 1440, "height": 1000}, locale="ru")
            p.on("pageerror", lambda err: errors.append(str(err)))
            p.on("request", lambda req: None if req.url.startswith("http://127.0.0.1:") else external.append(req.url))
            p.goto(f"http://127.0.0.1:{http.server_port}/")
            return p

        def action(p, text, result="запись №"):
            prior = len(journal(db))
            p.get_by_role("button", name=text, exact=True).press("Enter")
            expect(p.locator("#confirm")).to_be_visible()
            expect(p.locator("#cancel")).to_be_focused()
            p.keyboard.press("Tab")
            expect(p.locator("#accept")).to_be_focused()
            p.keyboard.press("Enter")
            expect(p.locator("#notice")).to_contain_text(result)
            expect(p.locator("#page")).to_be_visible()
            require(len(journal(db)) == prior + 1, text)

        def shot(p, width, name):
            p.set_viewport_size({"width": width, "height": 950})
            require(p.evaluate("document.documentElement.scrollWidth <= innerWidth"), width, name)
            filename = f"{name}-{width}.jpg"
            p.screenshot(path=out / filename, type="jpeg", full_page=True, quality=68)
            shots.append(filename)

        def refresh(p):
            p.locator("#refresh").press("Enter")
            expect(p.locator("#page")).to_be_visible()

        p = view(b)
        expect(p.locator("#notice")).to_contain_text("не опубликован")
        require(not journal(db))
        d.do(a, PUBLISH)
        d.wait(b, "trial")
        refresh(p)
        # Only transient network states are fault-injected. No such response
        # supplies the contents of a screen or an accepted action.
        p.route("**/game", lambda route: route.fulfill(status=409), times=1)
        p.locator("#refresh").click()
        expect(p.locator("#notice")).to_contain_text("Не удалось")
        expect(p.locator("#page")).to_be_hidden()
        pending = []
        p.route("**/game", lambda r: pending.append(r), times=1)
        with p.expect_request("**/game"):
            p.locator("#refresh").click()
        expect(p.locator("#notice")).to_contain_text("Открываем мир")
        refresh(p)
        with p.expect_response("**/game"):
            pending.pop().fulfill(status=200, json={"page": None})
        expect(p.locator("#title")).to_have_text("Три огня отлива")
        require(p.request.post(p.url + "game", data={}).status == 403)
        # Same seed, revision, actor, but another physical copy.
        other = db.with_name("copy.db")
        shutil.copyfile(db, other)
        cross = cli(other, a, b, request=request(d.get(b), BUY))
        require(not cross["accepted"] and len(journal(other)) == 1, cross)
        p.get_by_role("button", name="В желаемое").click()
        p.keyboard.press("Escape")
        expect(p.locator("#confirm")).to_be_hidden()
        require(len(journal(db)) == 1)
        action(p, "В желаемое")
        o = view(None)
        expect(o.locator("#mode")).to_contain_text("наблюдение")
        expect(o.locator("#shop button")).to_have_count(0)
        require("me" not in o.request.get(o.url + "game").json()["page"])
        shot(p, 390, "trial")
        p.locator(".lamp").first.press("Enter")
        action(p, "Испытать", "Все огни")
        action(p, "Купить за 123.45 ₴")
        expect(p.get_by_role("button", name="Сыграть")).to_be_disabled()
        d.do(c, BUY)

        def play(result):
            d.wait(b, "play")
            refresh(p)
            for i in range(3):
                p.locator(".lamp").nth(i).press("Enter")
            action(p, "Сыграть", result)
            expect(p.locator("#votes button")).to_have_count(0)
            ex(db, "advance", 30)
            refresh(p)

        play("Переключатель заедает")
        action(p, "Не рекомендую")
        action(p, "Сообщить о сбое")
        expect(p.locator("#ratings")).to_contain_text("0 из 1")
        shot(p, 768, "jam")
        author = view(a)
        action(author, "Ответить")
        action(author, "Выпустить патч")
        expect(author.locator("#ratings")).to_contain_text("нет оценок")
        expect(author.locator("#review")).to_contain_text("0 из 1")
        # Server must reject a previous-page change, not acknowledge it.
        before = len(journal(db))
        p.get_by_role("button", name="Рекомендую", exact=True).press("Enter")
        p.locator("#accept").press("Enter")
        expect(p.locator("#notice")).to_contain_text("Отказ")
        require(len(journal(db)) == before)
        p.goto("about:blank")
        p.go_back()
        expect(p.locator("#ratings")).to_contain_text("нет оценок")
        expect(p.locator("#votes button")).to_have_count(0)
        play("Все огни")
        action(p, "Рекомендую")
        expect(p.locator("#ratings")).to_contain_text("1 из 1")
        shot(p, 1440, "repaired")
        page = d.get(None)["page"]
        require(page["store"]["buyers"] == 2 and page["store"]["active_7d"] == 1)
        require(not errors and not external, errors, external)
        return dict(seed=seed, browser=browser.version, screenshots=shots, actor=b,
                    records=len(journal(db)), store=page["store"], current=page["current_reviews"],
                    page_errors=errors, external=external)


if __name__ == "__main__":
    print(json.dumps(check(int(sys.argv[1]), Path(sys.argv[2])), ensure_ascii=False))
