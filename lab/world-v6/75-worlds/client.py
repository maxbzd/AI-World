"""Offline Desktop acceptance. Does not take an existing world or data directory."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[3]
MENU = "/app/api"
WORLDS = MENU + "/worlds"


class App:
    def __init__(self, exe, folder, enabled=True):
        self.dir = folder
        (folder / 'settings.json').write_text('{"mode":"mock","check_updates":false}')
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = "http://127.0.0.1:" + str(port)
        env = {k: v for k, v in os.environ.items()
               if k in {"PATH", "SystemRoot", "WINDIR", "TMPDIR", "TMP", "TEMP", "LANG"}}
        env.update(AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1", AIWORLD_TRANSIT=str(int(enabled)))
        self.proc = subprocess.Popen([str(exe.resolve()), "--port", str(port), "--data",
                                      str(folder), "--no-browser"], env=env, cwd=ROOT)
        try:
            for _ in range(200):
                assert self.proc.poll() is None
                try:
                    assert self.api(MENU + "/ping")["pid"] == self.proc.pid
                    state = self.api(MENU + "/state")
                    assert state["mode"] == "mock" and state["keys"] == 0 and not state["check_updates"]
                    return
                except urllib.error.URLError:
                    time.sleep(.05)
            raise RuntimeError("Desktop startup timed out")
        except BaseException:
            self.kill()
            raise

    def kill(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=15)

    def quit(self):
        self.api(MENU + "/quit", {})
        assert self.proc.wait(timeout=10) == 0

    def api(self, path, body=None, fail=()):
        req = urllib.request.Request(self.url + path, headers={"X-AIWorld": "1", "Content-Type": "application/json"},
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, timeout=90) as res:
                result = json.load(res)
        except urllib.error.HTTPError as e:
            detail = e.read().decode()
            assert e.code in fail, (e.code, detail)
            return detail
        assert not fail, ("unexpected success", path)
        return result

    def item(self, wid):
        return next(w for w in self.api(WORLDS)["worlds"] if w["id"] == wid)

    def open(self, wid):
        self.api(f"{WORLDS}/{wid}/open", {})
        world = self.api("/api/world")
        assert world["world_id"] == wid
        return world

    def create(self, seed, days=7, draft=False):
        w = self.api(WORLDS, {"name": "Январь · " + str(seed), "seed": seed,
                              "residents": 24, "studio": draft})
        assert w["opened"]
        if days:
            self.api("/api/run", {"days": days})
        self.api(MENU + "/world/close", {})
        for _ in range(200):
            if not Path(str(self.db(w["id"])) + "-wal").exists():
                break
            time.sleep(.02)
        return w["id"]

    def fork_request(self, wid, city="kyiv", days=30, percent=100):
        w = self.item(wid)
        return {"token": uuid.uuid4().hex, "at": w["now_minutes"], "seq": w["events"],
                "terms": dict(city=city, days=days, percent=percent)}

    def db(self, wid):
        return self.dir / "worlds" / wid / "world.db"

    def log(self, wid):
        with contextlib.closing(sqlite3.connect(self.db(wid).as_uri() + "?mode=ro", uri=True)) as c:
            return list(c.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def state(w):
    return {k: w[k] for k in ("now_minutes", "digest", "transit")}


def changes(log):
    return [(seq, t, json.loads(raw)["change"]["action"]) for seq, t, kind, _, raw in log
            if kind == "transit_v1"]


@contextlib.contextmanager
def game(exe, folder, enabled=True):
    app = App(exe, folder, enabled)
    try:
        yield app
    finally:
        app.kill()


@contextlib.contextmanager
def chromium(url, width):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or shutil.which("chromium"))
        context = browser.new_context(viewport={"width": width, "height": 900}, locale="ru-RU",
                                reduced_motion="reduce", service_workers="block")
        page = context.new_page()
        errors, external = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def local_only(route):
            if route.request.url.startswith(url + "/"):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()
        page.context.route("**/*", local_only)
        try:
            page.goto(url + "/menu/#worlds")
            page.locator(".slot").first.wait_for()
            try:
                yield page
            except Exception:
                print("page:", page.url, "errors:", errors, "external:", external)
                print(page.locator("body").inner_text()[:800])
                raise
            assert not errors, errors
            assert not external, external
        finally:
            browser.close()


def frame(page, folder, name):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    page.screenshot(path=folder / (name + ".jpg"), quality=87, animations="disabled")


def launch_ui(app, src, out, terms):
    with chromium(app.url, 1366) as p:
        menu = p.locator('.slot[data-id="' + src + '"]')
        menu.get_by_text("Изменить поездки в копии", exact=True).click()
        f = menu.locator("form.ticket")
        f.locator("select").select_option(terms["city"])
        f.locator('[name="days"]').fill(str(terms["days"]))
        change = f.locator('[name="percent"]')
        change.fill("0")
        assert not f.evaluate("(e) => e.checkValidity()")
        change.fill(str(terms["percent"]))
        assert "→" in f.locator("output").inner_text()
        frame(p, out, "fork")
        p.set_viewport_size({"width": 390, "height": 844})
        f.scroll_into_view_if_needed()
        frame(p, out, "fork-mobile")
        p.set_viewport_size({"width": 1366, "height": 900})
        f.get_by_text("Создать и открыть Б").click()
        p.wait_for_url(lambda url: url.rstrip("/") == app.url or url.startswith(app.url + "/#"), wait_until="domcontentloaded")
        p.locator("[data-scene-head]").get_by_text("Ветка Б", exact=False).first.wait_for()
        with p.expect_response(lambda r: r.url.endswith("/api/run") and r.request.method == "POST", timeout=60000) as call:
            p.locator('button[data-run="day"]').first.click()
        assert call.value.ok, call.value.text()
        w = app.api("/api/world")
        assert w["transit"]["terms"] == terms and w["now_minutes"] == 8*1440, state(w)
        p.locator("[data-scene-head]").get_by_text(f"ещё {terms['days']-1} дн.").first.wait_for()
        p.locator('button[data-run="day"]:enabled').first.wait_for()
        frame(p, out, "playing")
        return w["world_id"]


def cancel_ui(app, wid, out):
    # The existing dialog body accepts formatted HTML. A world title must remain plain text.
    original = app.item(wid)["name"]
    app.api(f"{WORLDS}/{wid}/rename", {"name": "Тихий <em>город</em>"})
    with chromium(app.url, 1366) as p:
        row = p.locator('.slot[data-id="' + wid + '"]')
        row.get_by_text("Отменить правило").click()
        assert not p.locator("#modal em").count()
        assert "<em>город</em>" in p.locator("#modal").inner_text()
        p.locator("#dlg-no").click()
        assert app.api("/api/world")["transit"]["stopped"] is None
        app.api(f"{WORLDS}/{wid}/rename", {"name": original})
        p.reload()
        # A second tab playing the same world must not keep the expired badge.
        live = p.context.new_page()
        live.goto(app.url + "/")
        live.locator("[data-scene-head]").get_by_text("Ветка Б").first.wait_for()
        row.get_by_text("Отменить правило").click()
        p.locator("#dlg-ok").click()
        row.get_by_text("Отменено", exact=False).first.wait_for()
        live.locator("[data-scene-head]").get_by_text("отменено").first.wait_for()
        live.close()
        row.scroll_into_view_if_needed()
        frame(p, out, "cancelled")


def owner(exe, base, folder, out, seed, terms):
    report = {"seed": seed, "terms": terms}
    with game(exe, folder) as app:
        src = app.create(seed)
        original = digest(app.db(src))
        prefix = app.log(src)
        report["source"] = original
        wid = launch_ui(app, src, out, terms)
        assert src != wid and app.item(wid)["parent"] == src
        active = state(app.api("/api/world"))
        before = app.log(wid)
        assert before[:len(prefix)] == prefix and len(changes(before)) == 1
        app.kill()  # after a committed day, without calling close
    with game(exe, folder, False) as app:
        assert app.api(WORLDS)["transit_enabled"] is False
        assert state(app.open(wid)) == active and app.log(wid) == before
        app.api(f"{WORLDS}/{src}/transit", app.fork_request(src), fail=(400,))
        cancel_ui(app, wid, out)
        stopped = state(app.api("/api/world"))
        assert stopped["transit"]["stopped"] == 8*1440
        app.api(f"{WORLDS}/{wid}/transit/stop", {"at":8*1440})  # repeat a lost response
        log = app.log(wid)
        assert len(log) == len(before)+1 and changes(log)[-1][2] == "cancel"
        app.quit()
    with game(exe, folder) as app:
        assert state(app.open(wid)) == stopped and log == app.log(wid)
        app.api("/api/run", {"days": terms["days"]})
        assert len(changes(app.log(wid))) == 2
        assert app.api("/api/world")["transit"] == stopped["transit"]
        report["cancel"] = changes(app.log(wid))
        path = f"{WORLDS}/{src}/transit"
        body = app.fork_request(src, **terms)
        fresh = app.api(path, body)["id"]
        assert app.api(path, body) == {"id":fresh, "existing":True}
        app.api(path, {**body, "seq":body["seq"]+1}, fail=(400,))
        app.open(fresh)
        app.api("/api/run", {"days": terms["days"]})
        expired = state(app.api("/api/world"))
        end_log = app.log(fresh)
        report["expire"] = changes(end_log)
        assert report["expire"][-1][1:] == ((7+terms["days"])*1440, "expire")
        app.kill()
    with game(exe, folder, False) as app:
        assert state(app.open(fresh)) == expired and app.log(fresh) == end_log
        app.api(f"{WORLDS}/{fresh}/transit/stop", {"at": expired["now_minutes"]}, fail=(400,))
        app.api("/api/run", {"days":1})
        assert len(changes(app.log(fresh))) == 2
        assert digest(app.db(src)) == original and app.log(src) == prefix
        app.quit()
    report.update(active=active, stopped=stopped, expired=expired)
    if base:
        with game(base, folder) as old:
            for target in [wid, fresh]:
                log = old.log(target)
                detail = old.api(f"{WORLDS}/{target}/open", {}, fail=(400,))
                assert "transit_v1" in detail, detail
                assert old.log(target) == log
            old.api(f"{WORLDS}/{src}/transit", {}, fail=(404,))
            assert "transit" not in old.open(src)
            old.quit()
        report["old_rejections"] = 2
    assert digest(app.db(src)) == original
    report["source_after"] = digest(app.db(src))
    return report


def negative(exe, folder):
    with game(exe, folder) as app:
        src = app.create(751002, 0)
        path = f"{WORLDS}/{src}/transit"
        original = digest(app.db(src))
        body = app.fork_request(src)
        for field, bad in (("token", "not-a-token"), ("at", -1), ("seq", 1)):
            app.api(path, {**body, field:bad}, fail=(400,))
        for bad in [{"days":0}, {"days":91}, {"percent":0}, {"percent":301},
                    {"city":"not_in_pack"}, {"percent":-81}, {"city":"<b>"}]:
            app.api(path, {**body, "terms":{**body["terms"], **bad}}, fail=(400,))
        assert len(app.api(WORLDS)["worlds"]) == 1 and digest(app.db(src)) == original
        child = app.api(path, body)["id"]
        app.api(f"{WORLDS}/{child}/transit", app.fork_request(child), fail=(400,))
        app.api(f"{WORLDS}/{child}/transit/stop", {"at":1}, fail=(400,))
        assert len(changes(app.log(child))) == 1
        app.api(f"{WORLDS}/{src}/transit/stop", {"at":0}, fail=(400,))
        draft = app.create(751003, 0, draft=True)
        app.api(f"{WORLDS}/{draft}/transit", app.fork_request(draft), fail=(400,))
        assert len(app.api(WORLDS)["worlds"]) == 3
        app.api(f"{WORLDS}/{child}/transit/stop", {"at":0})  # also works when closed
        assert app.open(child)["transit"]["stopped"] == 0
        app.api(MENU + "/world/close", {})
        damaged = app.api(f"{WORLDS}/{child}/duplicate", {"reseed":False})["id"]
        with contextlib.closing(sqlite3.connect(app.db(damaged))) as c:
            law = json.loads(c.execute("SELECT value FROM meta WHERE key='world_transit'").fetchone()[0])
            c.execute("UPDATE meta SET value=? WHERE key='world_transit'", (json.dumps({**law, "format":19}),))
            c.commit()
        expected = digest(app.db(damaged))
        assert app.item(damaged)["transit"]["error"]
        detail = app.api(f"{WORLDS}/{damaged}/open", {}, fail=(400,))
        assert "v19" in detail, detail
        assert digest(app.db(damaged)) == expected, "opening changed the incompatible database"
        app.api(f"{MENU}/compare/{child}/{damaged}", fail=(400,))
        assert digest(app.db(damaged)) == expected, "comparing changed the incompatible database"
        assert digest(app.db(src)) == original
        app.quit()
    return {"bad_forks":12, "bad_stops":2, "incompatible_format":19, "closed_cancel_at":0}


def story(exe, folder, out, seed, rid):
    with game(exe, folder) as app:
        src = app.create(seed)
        original = digest(app.db(src))
        a = app.api(f"{WORLDS}/{src}/duplicate", {"name": "А · Обычные маршруты"})["id"]
        b = app.api(f"{WORLDS}/{src}/transit", app.fork_request(src))["id"]
        app.api(f"{WORLDS}/{b}/rename", {"name": "Б · Поездки через Киев"})
        worlds, records = [], []
        common = app.log(src)
        for wid in (a, b):
            app.open(wid)
            app.api("/api/run", {"days":90})
            w = app.api("/api/world")
            worlds.append([w["date"], w["digest"]])
            log = app.log(wid)
            assert log[:len(common)] == common
            records.append({
                "law": changes(log),
                "journeys": [
                    {"seq": seq, "minute": t, "intent": json.loads(payload)["intent"],
                     "primitive": action["primitive"], "minutes": action["minutes"],
                     "ok": action["ok"], "note": action["note"]}
                    for seq, t, kind, who, payload in log[len(common):]
                    if kind == "action_resolved" and who == rid
                    for action in json.loads(payload)["actions"]
                    if action["primitive"]["kind"] in ("travel", "relocate")
                ],
            })
        assert not records[0]["law"] and [x[2] for x in records[1]["law"]] == ["start", "expire"]
        assert digest(app.db(src)) == original
        comp = app.api(f"{MENU}/compare/{a}/{b}")
        person = next(r for r in comp["rows"] if r["left"] and r["left"]["id"] == rid)
        with chromium(app.url, 1366) as p:
            p.get_by_text("Сравнить временные линии", exact=True).click()
            box = p.locator(".paths").filter(has=p.get_by_label("Первая линия"))
            box.get_by_label("Первая линия").select_option(a)
            box.get_by_label("Вторая линия").select_option(b)
            box.locator(".path-sheet").get_by_text("А · Обычные маршруты", exact=False).first.wait_for()
            box.locator(".path-sheet").get_by_text("Б · Поездки через Киев", exact=False).first.wait_for()
            box.get_by_label("Поиск по обеим линиям").fill("№ " + str(rid))
            box.locator(".path-sheet").get_by_text(person["left"]["name"], exact=True).first.wait_for()
            box.locator(".path-sheet").scroll_into_view_if_needed()
            frame(p, out, "two-lives")
        app.quit()
        return dict(seed=seed, source=original, worlds=worlds, person=person, records=records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("--base", type=Path, help="unchanged №47 Desktop executable")
    parser.add_argument("--out", required=True, type=Path, help="new output directory")
    parser.add_argument("--mode", choices=("pilot","owner","negative","story"), default="owner")
    parser.add_argument("--story", type=int, nargs=2, metavar=("SEED","ID"))
    opts = parser.parse_args()
    out = opts.out
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="aw75-owner-") as tmp:
        data = Path(tmp).resolve()
        if opts.mode == "story":
            assert opts.story, "supply --story seed id from the independent series"
            report = story(opts.exe, data, out, *opts.story)
        elif opts.mode == "negative":
            report = negative(opts.exe, data)
        elif opts.mode == "pilot":
            report = owner(opts.exe, opts.base, data, out, 4701, dict(city="kyiv",percent=100,days=30))
        else:
            report = owner(opts.exe, opts.base, data, out, 751001, dict(city="lviv",percent=-50,days=7))
    content = json.dumps(report, ensure_ascii=False, indent=2)
    (out / "result.json").write_text(content + "\n", encoding="utf-8")
    print(content)


if __name__ == "__main__":
    main()
