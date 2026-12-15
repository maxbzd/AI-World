"""A desktop journey with a local speech fixture, then a controlled continuation.

Linux: python3 scripts/integration/journey.py target/release <empty screenshot directory>
Build --example integration_story separately. No real keys, players, server or microphone.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from smoke_studio_voice import MIC, SPEECH, VOICE_KEY, voice_fixture
from studio16_cases import desktop

NAME = "Марта Власна"
GOAL = "Сохранить голоса района для соседей, которые работают по вечерам"


class Player:
    def __init__(self, browser, app, shots):
        self.base = app.base
        self.shots = shots
        self.errors = []
        self.page = page = browser.new_page(viewport={"width": 1440, "height": 940})
        page.set_default_timeout(18000)
        page.set_default_navigation_timeout(45000)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(MIC)
        self.el = page.locator

    def get(self, path):
        r = self.page.request.get(self.base + "/api/" + path)
        assert r.ok, (path, r.status)
        return r.json()

    def shot(self, name, selector=None):
        if selector:
            self.el(selector).first.wait_for()
        self.page.wait_for_timeout(480)
        print(name, self.page.url.split("127.0.0.1")[-1].split("/", 1)[-1], self.errors)
        options = {}
        if name == "31-build":
            # Show version and update channel only, never filesystem paths.
            options["clip"] = {"x": 0, "y": 0, "width": 1440, "height": 470}
        self.page.screenshot(path=self.shots / (name + ".jpg"), quality=86, animations="disabled", **options)
        assert not self.errors, self.errors
        assert self.page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")

    def create(self, app, server):
        page, el = self.page, self.el
        page.goto(self.base + "/menu/")
        self.shot("01-menu", ".menu [data-go=new]")
        el(".menu [data-go=settings]").click()
        el('[data-section="#deepgram"]').click()
        el("#deepgram summary").click()
        el("#dg-key").fill(VOICE_KEY)
        el("#sv").click()
        expect(el("#dg-state")).to_have_text("Ключ на сеанс")
        expect(el("#dg-key")).to_have_value("")
        self.shot("02-speech-settings")
        el("#top [data-go=new]").click()
        el("#nw-name").fill("Голоса после смены")
        el("#nw-n").fill("5")
        el("#nw-origin summary").click()
        el("#nw-seed").fill("26001")
        expect(el("#nw-rules")).to_be_checked()
        self.shot("03-cast-setup")
        el("#nw-go").click()
        el("[data-do=create]").wait_for()
        key = parse_qs(urlparse(page.url).query)["id"][0]
        assert not app.model.sent
        expect(el(".st-code")).to_contain_text("26001")
        el("[data-do=create]").click()
        panel = el("dialog[open]")
        area = panel.get_by_label("Описание нового героя")
        server.text = SPEECH[0][2].replace("Зарічна", "Заречная")
        panel.get_by_label("Язык диктовки").select_option("multi")
        panel.locator("[data-voice=start]").click()
        expect(panel.locator(".studio-voice [role=status]")).to_contain_text("Идёт запись")
        page.wait_for_timeout(370)
        panel.locator("[data-voice=stop]").click()
        expect(panel.locator("[data-voice=send]")).to_be_visible()
        assert not page.evaluate("mic.open()") and not server.seen
        self.shot("04-voice-consent")
        panel.locator("[data-voice=send]").click()
        expect(area).to_have_value(server.text)
        assert len(server.seen) == 1 and not server.failures and not app.model.sent
        area.fill(SPEECH[0][2])
        panel.locator("[data-tool=draft-model]").click()
        self.shot("05-dossier-draft", "[data-tool=draft-add]")
        panel.locator("[data-tool=draft-add]").click()
        expect(el("sup")).to_have_text("6")
        el("[data-k=name]").fill(NAME)
        self.shot("06-studio")
        el('.st-tabs [data-do="Цели и тайны"]').click()
        el('[data-k="portrait.goals.long_term"]').fill(GOAL)
        self.shot("07-goal")
        el("[data-do=director]").click()
        panel.locator("textarea").fill("создать мастерскую с допустимым капиталом")
        panel.locator("[data-tool=ask]").click()
        self.shot("08-director", "[data-tool=accept]")
        panel.locator("[data-tool=accept]").click()
        panel.wait_for(state="hidden")
        expect(el(".st-bar [role=status]")).to_contain_text("сохранён")
        page.reload()
        el('.st-tabs [data-do="Цели и тайны"]').click()
        expect(el('[data-k="portrait.goals.long_term"]')).to_have_value(GOAL)
        el("[data-do=start]").click()
        el("#st-decision [data-answer=no]").click()
        expect(el("[data-do=start]")).to_be_enabled()
        el("[data-do=start]").click()
        self.shot("09-confirm", "#st-decision")
        el("#st-decision [data-answer=yes]").click()
        page.wait_for_url(lambda u: u.split("#")[0] == self.base + "/")
        self.shot("10-first-day", "#ov-body[data-date] .ov-lead")
        hero = self.get("resident/6")
        assert hero["name"] == NAME and hero["age"] == 29
        assert hero["portrait"]["goals"]["long_term"] == [GOAL]
        world = self.get("world")
        assert world["businesses"][0]["owner"] == 6 and len(world["residents"]) == 6
        assert world["seed"] == 26001 and world["now_minutes"] == 0
        print("Local ASR requests", len(server.seen), "local model calls", len(app.model.sent))
        self.page.close()
        app.api("settings", {"mode": "mock"})
        assert app.api("state")["world"]["id"] == key
        app.api("world/close", {})
        return key, world["digest"]

    def play(self, app, key):
        page, el = self.page, self.el
        page.goto(self.base + "/menu/#worlds")
        self.shot("11-reopen", "[data-a=play]")
        el(f'[data-id="{key}"] [data-a=play]').click()
        page.wait_for_url(lambda u: "/menu/" not in u)
        el("#ov-body[data-date]").wait_for()
        assert self.get("resident/6")["name"] == NAME
        world = self.get("world")
        assert world["now_minutes"] > 0 and len(world["residents"]) == 8
        before = self.get("events?limit=1")["head_seq"]
        page.goto(self.base + "/#/company/1")
        panel = el("[data-pilot]")
        expect(panel).to_contain_text("Архив звуков")
        el("[data-launch]").click()
        expect(panel).to_contain_text("Продаж пока нет")

        def choose(who, bid):
            panel.locator("summary").click()
            panel.locator("[data-filter]").fill(str(who))
            panel.locator("[data-who]").select_option(str(who))
            panel.locator("[data-bid]").select_option(bid)
            panel.locator("[data-answer]").click()

        terms = self.get("company/1")["pilot"]["terms"]
        money = lambda: [r["cash_uah"] for r in self.get("world")["residents"]]
        balances = money()
        choose(7, "refuse")
        expect(panel).to_contain_text("Отказы: 1")
        assert balances == money()
        assert self.get("company/1")["pilot"]["summary"]["net_minor"] == -terms["setup_minor"]
        self.shot("12-refusal")
        choose(8, "workshop")
        expect(panel).to_contain_text("Первая продажа")
        receipt = self.get("company/1")["pilot"]["summary"]["first"]
        assert receipt["price_minor"] == terms["price_minor"] and "buyer" not in receipt
        assert self.get("events?limit=1")["head_seq"] == before + 3
        self.shot("13-sale")
        print("Controlled: refused without paying; one actual first receipt", receipt)
        page.goto(self.base + "/#/overview")
        self.shot("14-scene", "#ov-body[data-date]")
        el("#ov-choose").click()
        el("#ov-query").fill(NAME)
        el('[data-pick][value="6"]').check()
        el("#ov-apply").click()
        expect(el(".ov-watch")).to_contain_text(NAME)
        source = el('.ov-source[data-record="s1"]')
        if source.count() and not source.is_visible():
            el('[data-more="s1"] > summary').click()
        source.locator("summary").click()
        source.scroll_into_view_if_needed()
        self.shot("15-chronicle")
        source.locator("[data-c='1']").click()
        expect(panel).to_contain_text("Первая продажа")
        page.keyboard.press("Escape")
        expect(source.locator("blockquote")).to_be_visible()
        source.locator("summary").click()
        el('[data-person="6"]').click()
        self.shot("16-personal-chronicle", ".ov-portrait")
        el(".ov-portrait [data-r='6']").first.click()
        self.shot("17-dossier", ".drawer")
        page.keyboard.press("Escape")
        stamp = self.get("world")["now_minutes"]
        el("#ov-week").click()
        page.wait_for_function("t=>fetch('/api/world').then(r=>r.json()).then(w=>w.now_minutes>=t)", arg=stamp+10080)
        el("#ov-week:enabled").wait_for()
        if el("#ov-update").is_visible():
            el("#ov-update").click()
        world = self.get("world")
        assert world["now_minutes"] == stamp + 10080
        print("Week advanced once:", world["date"])
        for i, route in enumerate(("people","business","stats","exchange","news","social","chats",
                                   "rankings","settings","world","planet"), 18):
            page.goto(self.base + "/#/" + route)
            if route == "world":
                frame = page.wait_for_selector("#wd-frame").content_frame()
                frame.wait_for_function("window.__aiw?.ready && window.__aiw.city==='kyiv'", timeout=150000)
                assert not frame.evaluate("window.__aiw.errors")
            self.shot(f"{i:02}-{route}", f'body.desktop-play[data-section="{route}"] #view')
        page.goto(self.base + "/menu/#worlds")
        box = el("#fork-lab")
        box.locator("summary").first.click()
        box.locator("[data-hero]").select_option("6")
        box.locator("[data-days]").select_option("7")
        box.locator("[data-action]").select_option("shock")
        box.locator("[data-run]").click()
        box.locator("[data-save]").wait_for(timeout=60000)
        box.locator('[data-panel="end"]').scroll_into_view_if_needed()
        self.shot("29-alternatives")
        with page.expect_download() as download:
            box.locator("[data-save]").click()
        result = json.loads(download.value.path().read_text())["verify"]
        assert result["a"] == result["aa"] and result["a"] != result["b"]
        box.locator('[data-view="log"]').click()
        expect(box.locator('[data-panel="log"]')).to_contain_text("shock")
        self.shot("30-contrast")
        assert world["digest"] == self.get("world")["digest"]
        print("A/A identical, B differs, source unchanged:", result["a"], result["b"])
        page.goto(self.base + "/menu/#about")
        self.shot("31-build", "#u-res")
        page.goto(self.base + "/menu/#export")
        self.shot("32-export", "#ex-list")
        assert not self.errors, self.errors
        self.page.close()


def run(binaries, shots):
    exe = str(binaries / "AIWorld")
    shots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp)
        data = root / "fixture"
        data.mkdir()
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"), args=[
            "--disable-dev-shm-usage","--autoplay-policy=no-user-gesture-required",
            "--enable-unsafe-swiftshader"])
        try:
            with voice_fixture(root) as (server, env), desktop(exe, data, env) as app:
                app.setup()
                player = Player(browser, app, shots)
                key, digest = player.create(app, server)
            with desktop(exe, data) as app:
                app.api(f"worlds/{key}/open", {})
                player = Player(browser, app, shots)
                assert player.get("world")["digest"] == digest
                player.page.close()
                app.api("world/close", {})
            copy = root / "continuation"
            world = copy / "worlds" / key
            shutil.copytree(data / "worlds" / key, world)
            (world / "synthetic-26").touch()
            subprocess.run([str(binaries / "examples/integration_story"), str(world)], check=True)
            with desktop(exe, copy) as app:
                player = Player(browser, app, shots)
                player.play(app, key)
        except Exception:
            if "player" in locals() and not player.page.is_closed():
                player.page.screenshot(path=shots / "failure.jpg", quality=80)
                print(player.errors, player.page.locator("body").inner_text()[-380:])
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
