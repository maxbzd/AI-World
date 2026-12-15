"""Real desktop API and Chromium, deterministic local model responses, no credentials.
Run from the repository root with Python + Playwright:
  AIWORLD_HOME=$PWD python3 scripts/smoke_studio_next.py target/release/AIWorld
"""
import copy
import json
import os
import socket
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
JOB = "Архивист трамвайных звуков"
counts = Counter()


def fixture(ctx, system):
    counts[ctx["message"]] += 1
    message = ctx["message"]
    if "sample" in ctx:
        assert "ПОЛНАЯ" in system and "cast" not in ctx
        if "неполный" in message:
            return {"reply": "Готово", "person": {"name": "Не сохранять", "age": 26}}
        if "уточни" in message:
            return {"reply": "В каком городе живёт герой?", "person": None}
        p = copy.deepcopy(ctx["sample"])
        p.update(name="Марта Зарічна", age=29, city="kyiv", district="obolonskyi", sex="female",
                 profession=JOB, occupation={"schedule": "part_time", "field": "music"}, wage=3400,
                 cash=128000, languages={"uk": 1, "ru": 0.65}, owns_home=False)
        portrait = p["portrait"]
        portrait.update(headline="Голоса уходящего трамвая", essence="Я записываю ритмы города. Коплю на архив, но сначала хочу научиться сохранять редкие шумы без лишнего эха.",
                        biography="Марта Зарічна записывала объявления в трамваях после школы. Когда старый маршрут заменили автобусом, она решила сделать открытый архив голосов своего района. Днём работает с записями, а по вечерам учится отличать технические помехи от шума вагона.")
        portrait["appearance"].update(style="Синяя куртка с большим карманом для магнитофона", attractiveness=67,
                                      height_cm=169, build="Жилистая фигура", voice="Тихий голос", distinguishing="Рабочий блокнот в кармане")
        portrait["mind"].update(education="Звукорежиссура", way_of_thinking="Ищет повтор звуков", talents=["Узнаёт знакомый маршрут по одному повороту"])
        portrait["personality"].update(summary="Сохраняет терпение даже после долгой дороги домой",
                                       temperament="Сдержанная", values=["Бережность"], flaws=["Откладывает скучные письма"])
        portrait["history"].update(childhood="Проводила выходные в мастерской тёти у трамвайного кольца",
                                   family="Росла рядом с двоюродной сестрой", career="Монтирует записи для районного архива",
                                   turning_points=["В 2015 году сохранила первое объявление закрытого маршрута"])
        portrait["daily_life"].update(home="Снимает комнату у трамвайного депо", habits=["Чистит кассеты по четвергам"],
                                     hobbies=["Оцифровка звука"], tastes="Любит чай с бергамотом")
        portrait["relationships"].update(friends="Две подруги из звукостудии", love_life="Пока не ищет партнёра")
        portrait["goals"] = {"short_term": ["Оцифровать девять кассет"], "long_term": ["Собрать районный аудиоархив"]}
        return {"reply": "Предпросмотр полной карточки", "person": p}
    if ctx.get("scene", {}).get("director"):
        person = ctx["person"]
        funded = "создать мастерскую" in message
        return {"reply": "Черновик мастерской", "people": [], "links": [],
                "firms": [{"owner": person["id"], "kind": "other", "capital": 20000 if funded else 10**9,
                           "name": "Аудиоархив района"}]}
    if "лишняя" in message:
        return {"reply": "Лишние поля", "changes": {"age": 30, "cash": 23}}
    if "поправка" in message:
        return {"reply": "Сохранил последнюю поправку", "changes": {"age": 31}}
    if "закреплённое" in message:
        return {"reply": "Плохой ответ", "changes": {"name": "Подмена"}}
    if "двойной" in message:
        return '{"reply":"Ошибка","changes":{"age":29,"age":44}}'
    if "район потерян" in message:
        return {"reply": "Неполное переселение", "changes": {"city": "berlin"}}
    if "наследие" in message:
        return {"reply": "Название сохранить", "changes": {"name": "Не применяется"}}
    return {"reply": "Уточните, пожалуйста", "changes": {}}


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system, raw = [x["content"] for x in payload["messages"]]
        try:
            ctx = json.loads(raw)
        except json.JSONDecodeError:
            ctx = {}
        if set(ctx) & {"sample", "person"}:
            response = fixture(ctx, system)
        else:
            # Hold a real reflection to prove opening another copy while time
            # advances is rejected, not just a timing-dependent UI check.
            self.server.reflecting.set()
            self.server.release_reflection.wait(15)
            response = {"thought":"Жду следующего хода", "intents":[]}
        out = json.dumps({"model": "studio-fixture", "choices": [
            {"message": {"content": response if isinstance(response, str) else json.dumps(response)}}
        ]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(exe, base, provider, user_dir):
    def call(path, body=None, status=200):
        req = Request(base + path, data=None if body is None else json.dumps(body).encode(),
                      headers={"X-AIWorld": "1", "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=90) as r:
                assert r.status == status
                return json.load(r)
        except HTTPError as e:
            if e.code != status:
                raise AssertionError((path, e.code, e.read().decode())) from e
            return e.read().decode()

    Path(user_dir, "settings.json").write_text(json.dumps({"check_updates":False,"mode":"mock"}))
    env = dict(os.environ, AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1")
    app = subprocess.Popen([exe, "--no-browser", "--data", user_dir, "--port", str(base.rsplit(":",1)[-1])], env=env)
    try:
        for _ in range(150):
            try:
                if call("/app/api/ping")["pid"] == app.pid:
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("No desktop API")
        for number in (1001, -1, 5.5, 2**32 + 5, "40"):
            call("/app/api/worlds", dict(residents=number), 400)
        with sync_playwright() as pw:
            chromium = os.environ.get("CHROMIUM") or "/usr/bin/chromium"
            browser = pw.chromium.launch(executable_path=chromium, args=["--disable-dev-shm-usage"])
            context = browser.new_context(viewport={"width":1360,"height":920})
            page = context.new_page()
            page.set_default_timeout(20000)
            js_errors = []
            page.on("pageerror", lambda error: js_errors.append(str(error)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(base + "/menu/#new")
            count = page.locator("#nw-n")
            assert count.get_attribute("max") == "1000"
            count.fill("1000")
            page.locator("#nw-go").click()
            page.wait_for_url("**/studio.html?**", timeout=20000)
            page.wait_for_function("document.querySelector('sup')?.textContent.replaceAll(/\\s/g,'') === '1000'", timeout=120000)
            assert page.locator(".st-list button[data-pick]").count() == 36
            page.locator("[data-do=page-next]").click()
            page.get_by_role("searchbox", name="Найти персонажа").fill("№1000")
            page.locator('[data-pick="1000"]').wait_for()
            assert not counts, counts
            print("1000 founders through menu and real studio API; bounded list; no model calls")
            # A separate smaller world for exact character assertions.
            call("/app/api/settings", dict(mode="models", parallel=0, check_updates=False,
                custom=[dict(name="studio-fixture", model="studio-fixture",
                             base_url=f"http://127.0.0.1:{provider.server_port}/v1", rpm=600)],
                keys={"CUSTOM_STUDIO_FIXTURE_API_KEY":"local-fixture"}, enabled=["studio-fixture"]))
            page.goto(base + "/menu/#new")
            page.locator("#nw-n").fill("5")
            page.locator("#nw-go").click()
            page.wait_for_url("**/studio.html?**")
            page.locator("[data-do=create]").wait_for()
            other = page.context.new_page()
            other.goto(page.url)
            other.locator("[data-k=name]").wait_for()
            world = call("/app/api/state")["world"]["id"]
            source = f"/app/api/studio/{world}"
            data = call(source + "/prepare", {"offline":True})
            before = data["people"]
            page.locator("[data-do=create]").click()
            panel = page.locator("dialog[open]")
            area = panel.get_by_label("Описание нового героя")
            def generate(text):
                area.fill(text)
                panel.get_by_role("button",name="Подготовить полное досье").click()
            generate("неполный ответ")
            panel.get_by_text("Черновик не изменён.", exact=False).wait_for()
            assert panel.get_by_role("button",name="Добавить в состав").count() == 0
            generate("уточни город")
            panel.get_by_text("В каком городе живёт герой?").wait_for()
            assert panel.get_by_role("button",name="Добавить в состав").count() == 0
            generate("Марта, архівістка. Виправлення: 29 років, Оболонь, пів ставки.")
            panel.locator("article strong").get_by_text("Марта Зарічна", exact=True).wait_for()
            assert panel.locator(".st-preview details").count() == 8
            assert call(source + "/prepare", {"offline":True})["people"] == before
            panel.get_by_role("button",name="Добавить в состав").click()
            page.wait_for_function("document.querySelector('sup').textContent === '6'")
            assert page.locator('[data-k=age][type=number]').input_value() == "29"
            assert page.locator('[data-work=schedule]').input_value() == "part_time"
            profile_before = page.locator('[data-k="portrait.biography"]').input_value()
            page.locator('[data-path=age]').click()
            chat = page.locator(".st-chat form textarea")
            def ask(text):
                chat.fill(text)
                page.locator(".st-chat form button").click()
            ask("лишняя правка: только возраст")
            page.locator('.st-msg.error').get_by_text('Черновик не изменён.',exact=False).wait_for()
            assert page.locator('[data-do=apply]').count() == 0
            ask("последняя поправка: возраст 31, остальное не менять")
            page.locator('[data-do=apply]').click()
            assert page.locator('[data-k=age][type=number]').input_value() == "31"
            assert page.locator('[data-k="portrait.biography"]').input_value() == profile_before
            page.locator('[data-do=chat]').click()
            page.locator('[data-do=scope-clear]').click()
            page.locator('[data-lock=name]').click()
            ask("закреплённое имя")
            page.locator(".st-msg.error").get_by_text("Поле защищено",exact=False).wait_for()
            p = dict(person=before[0], history=[], scene={})
            call(source+"/chat", dict(p, message="двойной ключ"), 502)
            call(source+"/chat", dict(p, message="район потерян"), 422)
            ask("проверь наследие")
            page.locator(".st-msg.error").get_by_text("Поле защищено",exact=False).last.wait_for()
            page.locator('[data-do=director]').click()
            panel.locator("textarea").fill("Не по бюджету")
            panel.get_by_role("button",name="Отправить").click()
            page.wait_for_function("""(() => document.querySelector('dialog[open] [data-tool=ask]')?.disabled === false)()""")
            assert panel.get_by_role("button",name="Применить всё").count()==0
            page.locator("#st-decision [data-answer=yes]").click()
            panel.locator("textarea").fill("создать мастерскую с допустимым капиталом")
            panel.get_by_role("button",name="Отправить").click()
            panel.get_by_role("button",name="Применить всё").click()
            panel.wait_for(state="hidden")
            assert not call(source + "/prepare", {"offline":True}).get("scenario")
            # A second tab opened with the old revision cannot save over newer work.
            other.locator("[data-k=name]").fill("Не перезаписывать черновик")
            other.wait_for_function("document.querySelector('.st-bar [role=status]')?.textContent.includes('другой вкладке')")
            other.close()
            # Reload the studio: pending and accepted changes are kept separate.
            page.wait_for_function("document.querySelector('.st-bar [role=status]')?.textContent.includes('на устройстве')")
            page.reload()
            assert page.locator('[data-k=age][type=number]').input_value() == "31"
            page.locator('[data-do=start]').click()
            page.locator('#st-decision [data-answer=yes]').click()
            page.wait_for_url(lambda u: u.split("#")[0] == base+"/")
            saved = call("/api/resident/6")
            assert saved["age"] == 31 and saved["name"] == "Марта Зарічна"
            assert saved["portrait"]["biography"] == profile_before
            assert saved["work"]["profession"] == JOB
            assert saved["work"]["occupation"] == dict(field="music",schedule="part_time")
            assert saved["work"]["wage_uah"] == 3400
            digest = call("/api/world")
            assert digest["world_id"] == world and len(digest["residents"]) == 6
            assert digest["businesses"][0]["owner"] == 6
            assert digest["businesses"][0]["city"] == "kyiv"
            assert digest["businesses"][0]["cash_uah"] == 20000
            assert digest["residents"][-1]["cash_uah"] == 108000
            call("/app/api/settings", {"mode":"mock"})
            page.goto(base + "/menu/#worlds")
            page.locator(f'[data-id="{world}"] [data-a="add-resident"]').click()
            page.wait_for_url("**&add=1**")
            page.locator('.st-quick [data-do=random]').click()
            page.locator('dialog[open] [data-tool=draft-add]').click()
            page.locator('[data-do=start]').click()
            page.locator('#st-decision [data-answer=yes]').click()
            page.wait_for_url(lambda u: u.split("#")[0] == base+"/")
            after = call("/api/world")
            assert after["residents"][:-1] == digest["residents"] and len(after["residents"]) == 7
            assert not js_errors, js_errors
            assert counts["двойной ключ"] == 3, counts
            print("Browser: full creation, missing shape, clarification, final correction, locks, invalid scenario, duplicate-key rejection, replay and adding into existing save")
            browser.close()
        call("/app/api/settings", {"mode":"models"})
        with ThreadPoolExecutor(max_workers=1) as ex:
            pending_run = ex.submit(call, "/api/run", {"days":7})
            try:
                assert provider.reflecting.wait(15), "No model reflection reached the local fixture"
                assert "Дождитесь" in call(f"/app/api/worlds/{world}/open", {}, 400)
                call(f"/app/api/studio/{world}/prepare", {"offline":True,"admit":True}, 409)
            finally:
                provider.release_reflection.set()
            pending_run.result(timeout=80)
        assert call("/api/world")["world_id"] == world
        print("Editor and direct API reject reopening the world during an active round")
    finally:
        app.terminate()
        app.wait(timeout=12)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="aiworld-studio-test-") as temp, ThreadingHTTPServer(("127.0.0.1",0), Provider) as models:
        models.reflecting = Event()
        models.release_reflection = Event()
        Thread(target=models.serve_forever, daemon=True).start()
        run(str(Path(sys.argv[1]).resolve()), f"http://127.0.0.1:{port()}", models, temp)
        models.shutdown()
