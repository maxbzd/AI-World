"""R6 through the shipped browser interface. Selectors are isolated here for №61."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from urllib.error import HTTPError
from threading import Thread
from urllib.parse import urlparse

from desktop import cents, check
from editor import EDITOR, modern, verified_write
from evidence import delta, exact_edit, news_sources, observe, retry_safe, SKIP

NAME = "Алла Гай"
TITLE = "Мастер звуковых прогулок"
LATE = "36, то есть нет, 46"


@contextmanager
def local_editor(app):
    """Replay a plausible *wrong* model proposal. No real inference, payment or mic."""
    seen = []

    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(json.loads(data["messages"][-1]["content"])["message"])
            card = {"reply": "Проверьте возраст", "changes": {"age": 36}}
            answer = {"model": "local60", "choices": [{"finish_reason": "stop",
                      "message": {"content": json.dumps(card)}}]}
            body = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as provider:
        thread = Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        app.call("/app/api/settings", dict(mode="models", parallel=0, check_updates=False,
                 custom=[dict(name="local60", model="local60", rpm=60,
                              base_url=f"http://127.0.0.1:{provider.server_port}/v1")],
                 enabled=["local60"], keys={"CUSTOM_LOCAL60_API_KEY": "temporary-fixture"}))
        try:
            yield seen
        finally:
            app.call("/app/api/settings", dict(mode="mock", check_updates=False,
                                              keys={"CUSTOM_LOCAL60_API_KEY": ""}))
            provider.shutdown()
            thread.join()


class Player:
    def __init__(self, browser, app, record):
        self.app, self.report = app, record
        self.page = page = browser.new_page(viewport={"width": 1440, "height": 960},
                                           service_workers="block")
        self.el = page.locator
        page.set_default_timeout(12000)
        page.set_default_navigation_timeout(45000)
        self.errors = []
        self.writes = []
        page.on("pageerror", lambda err: self.errors.append(str(err)))
        page.on("request", self.request)
        page.route("**/*", self.guard)

    def guard(self, route):
        if urlparse(route.request.url).netloc == urlparse(self.app.url).netloc:
            route.continue_()
        else:
            self.errors.append("non-game origin")
            route.abort()

    def request(self, req):
        if req.method == "POST" and (
                req.url == self.app.url + "/api/god" or
                req.url == self.app.url + EDITOR and req.post_data_json.get("apply")):
            self.writes.append(req.post_data_json)

    def shot(self, name):
        self.page.screenshot(path=self.report.out / f"{name}.jpg", quality=79,
                             animations="disabled", timeout=25000)
        check(not self.errors, self.errors)

    def create(self, seed):
        page, el = self.page, self.el
        with self.report.step("UI.new_world"):
            page.goto(self.app.url + "/menu/")
            el(".menu [data-go=new]").click()
            el("#nw-name").fill("Звук после смены")
            el("#nw-n").fill("12")
            el("#nw-origin summary").click()
            el("#nw-seed").fill(str(seed))
            check(el("#nw-rules").is_checked(), "offline creation not selected")
            self.shot("01-world")
            el("#nw-go").click()
            el('[data-pick="1"]').click()
            el("[data-k=name]").fill(NAME)
            age = el("[data-k=age][type=number]")
            age.fill("32")
            el("[data-k=profession]").fill(TITLE)
            el("[data-k=profession]").press("Tab")
            el("[data-work=field]").select_option("service")
            el("[data-work=schedule]").select_option("part_time")
            self.shot("02-studio")
        return self.app.call("/app/api/state")["world"]["id"]

    def age(self, seen):
        el = self.el
        with self.report.step("UI.late_correction.fixture") as detail:
            el("[data-path=age]").click()
            el(".st-chat form textarea").fill(LATE)
            el(".st-chat form button").click()
            el("[data-do=reject]").wait_for()
            proposal = el(".st-diff div").last.inner_text()
            age = el("[data-k=age][type=number]")
            check(seen == [LATE] and proposal.strip() == "36" and age.input_value() == "32",
                  "proposal changed the card or transcript")
            self.shot("03-proposal")
            el("[data-do=reject]").click()
            if not age.is_visible():
                el("[data-do=chat]").click()
            check(age.input_value() == "32", "declined age persisted")
            age.fill("46")
            el('.st-tabs [data-do="Быт и деньги"]').click()
            el('[data-k=wage][type=number]').fill("11111.11")
            detail.update(typed=seen, proposed=proposal, declined=True, corrected=46)

    def start(self, seed, key):
        with self.report.step("UI.start") as detail:
            el = self.el
            el("[data-do=start]").click()
            el("#st-decision [data-answer=yes]").click()
            el("#ov-body[data-date]").wait_for(timeout=45000)
            s = observe(self.app, key)
            check(s["name"] == NAME and s["age"] == 46 and s["job"] == TITLE and
                  s["occupation"] == {"field": "service", "schedule": "part_time"} and
                  s["wage"] == 1111111 and self.app.world()["seed"] == seed, s)
            detail["initial"] = s
            self.shot("04-scene")
            return s

    def reopen(self, key):
        self.page.goto(self.app.url + "/menu/#worlds")
        self.el(f'[data-id="{key}"] [data-a=play]').click()
        self.el("#ov-body[data-date]").wait_for(timeout=45000)
        check(self.app.call("/app/api/state")["world"]["id"] == key, "wrong world from menu")

    def field(self, key):
        if self.workbench:
            self.el("#gf-find").fill(key)
        return self.el(f'[data-f="{key}"]')

    def current(self):
        el = self.el
        if self.workbench:
            return {name: self.field(key).input_value()
                    for name, key in (("job", "profession"), ("wage", "wage"),
                                      ("name", "name"), ("age", "age"),
                                      ("followers", "followers"), ("city", "city"))}
        return dict(job=el("[data-f=prof]").input_value(),
                    wage=el("[data-f=wage]").input_value(),
                    name=el("[data-f=rename]").input_value(),
                    age=el("[data-f=age]").input_value(),
                    followers=el("[data-f=followers]").input_value(),
                    city=el("[data-f=city]").input_value())

    def compare_form(self, name, hero):
        d = self.app.resident(hero)
        expected = dict(job=d["work"]["profession"] or "", wage=str(d["work"]["wage_uah"]),
                        name=d["name"], age=str(d["age"]), followers=str(d["social"]["followers"]),
                        city=d["residence"]["city_id"])
        actual = self.current()
        if actual["wage"] and cents(actual["wage"]) == cents(expected["wage"]):
            actual["wage"] = expected["wage"]
        mismatch = delta(expected, actual)
        self.report.verdict(name, not mismatch, hero=hero, diff=mismatch)

    def main_editor(self, key):
        page, el = self.page, self.el
        with self.report.step("UI.select_main"):
            before = observe(self.app, key)
            self.workbench = modern(self.app)
            el("#god").click()
            el("#gd-q").fill(NAME)
            el('[data-sel="1"]').check()
            if not self.workbench:
                el('[data-key="job"]').click()
            self.field("wage").wait_for()
            self.shot("05-main")
            self.compare_form("main.fields", 1)
            el("#gd-q").fill("")
            el('[data-sel="1"]').uncheck()
            el('[data-sel="2"]').check()
            self.field("wage").wait_for()
            check(el("[data-sel]:checked").count() == 1, "multiple targets")
            self.shot("06-quick-switch")
            self.compare_form("main.quick_A_B", 2)
            page.keyboard.press("Escape")
            el("#gd-go").wait_for(state="hidden")
            check(not self.writes and observe(self.app, key) == before, "unexpected edit")

    def dossier(self, name=NAME):
        self.page.goto(self.app.url + "/#/people")
        el = self.el
        el("#pp-q").fill(name)
        el("#pp-body").get_by_text(name, exact=True).first.click()
        el(".rh-main h2").get_by_text(name, exact=True).first.wait_for()
        el('[data-tab="money"]').click()

    def finance(self, snapshot):
        # The dossier rounds to whole ₴. The wire/journal checks remain cent-accurate.
        shown = self.el(".drawer .kv").evaluate_all("""items => items.filter(
            n=>n.querySelector('span') && n.querySelector('b')).map(
            n=>[n.querySelector('span').innerText,n.querySelector('b').innerText])""")
        wages = [v for k, v in shown if k == "Зарплата" and "/ мес" in v]
        check(len(wages) == 1 and
              re.sub(r"\D", "", wages[0]) == str((snapshot["wage"] + 50) // 100),
              "dossier salary vs stored wage")
        shifts = [v for k, v in shown if k == "График"]
        check(bool(shifts) == bool(snapshot["occupation"]), "dossier hides shift or shows old shift")
        ids = self.el('.drawer .kv').filter(has_text="Работодатель").locator('[data-c]').evaluate_all(
            'nodes=>nodes.map(n=>Number(n.dataset.c))')
        check(ids == snapshot["firms"], "employer in dossier differs from employees list")
        self.el(".drawer .kv").filter(has_text="Работодатель").evaluate(
            'n=>n.scrollIntoView({block:"center",behavior:"instant"})')

    def god(self, op="job", hero=1):
        self.workbench = modern(self.app)
        path = EDITOR if self.workbench else f"/api/resident/{hero}"
        with self.page.expect_response("**" + path) as reply:
            self.el('[data-act="god"]').click()
        check(reply.value.ok, "missing dossier")
        data = reply.value.json()
        if self.workbench:
            check(data["targets"] == [hero], "wrong editor targets")
            self.el("#gf-find").wait_for()
        else:
            check(data["id"] == hero, "wrong hero")
            self.el(f'[data-key="{op}"]').click()

    def confirm_button(self):
        return self.el(".gw-review [data-confirm]:not([data-confirm=no])")

    def review(self):
        self.el("#gd-go").click()
        self.confirm_button().wait_for()

    def submit(self, key, before, double=False):
        old = len(self.writes)
        with self.page.expect_response("**" + (EDITOR if self.workbench else "/api/god")) as reply:
            button = self.confirm_button()
            if double:
                button.dblclick()
            else:
                button.click()
        check(reply.value.ok, "God edit not acknowledged")
        body = reply.value.json()
        self.el("#gd-go").wait_for(state="hidden")
        self.page.wait_for_timeout(250)
        check(len(self.writes) == old + 1, "wrong POST count")
        return verified_write(self.app, key, before, self.writes[-1], body)

    def salary(self, key, initial):
        page, el = self.page, self.el
        with self.report.step("UI.search_dossier"):
            self.dossier()
            check("Будни · 4 часа" in el(".drawer").inner_text(), "missing shift in dossier")
            self.finance(initial)
            self.shot("07-dossier")
            self.god()
            self.shot("08-dossier-editor")
            self.compare_form("dossier.fields", 1)
        with self.report.step("UI.blank_then_cancel"):
            self.field("wage").fill("")
            el("[data-f=wage]").press("Tab")
            check(el("#gd-go").is_disabled() and not self.writes, "empty treated as zero")
            self.shot("09-blank")
            el("[data-f=wage]").fill("12345.67")
            self.review()
            self.shot("10-confirm")
            el(".gw-review [data-confirm=no], .gw-review [data-cancel]").click()
            check(observe(self.app, key) == initial and not self.writes, "cancel changed state")
        with self.report.step("UI.double_confirm") as evidence:
            self.review()
            text = el(".gw-review-ops").inner_text()
            self.report.verdict("review.exact_wage",
                                bool(re.search(r"12\s?345[.,]67", text)), shown=text)
            op = self.submit(key, initial, double=True)
            if self.workbench:
                check(op["changes"] == {"wage": 12345.67}, "unexpected patch")
            else:
                check(cents(op["wage_uah"]) == 1234567, "wrong amount in request")
            current = observe(self.app, key)
            evidence.update(op=op, diff=delta(initial, current))
            self.report.verdict("UI.salary_only", exact_edit(initial, current, 1234567),
                                changed=sorted(evidence["diff"]))
            page.keyboard.press("Escape")
            self.dossier()
            self.finance(current)
            self.shot("11-result")
            page.keyboard.press("Escape")
            return current

    def repeat(self, key, previous):
        with self.report.step("UI.same_edit_after_restart") as detail:
            self.dossier()
            self.god()
            before = observe(self.app, key)
            self.field("wage").fill("12345.67")
            self.review()
            self.submit(key, before)
            after = observe(self.app, key)
            detail["diff"] = delta(previous, after)
            check(after == previous, "same fresh copy gave a different result")

    def zero(self, key):
        with self.report.step("UI.zero") as result:
            self.dossier()
            self.god()
            before = observe(self.app, key)
            self.field("wage").fill("0")
            self.review()
            op = self.submit(key, before)
            after = observe(self.app, key)
            wage = op["changes"]["wage"] if self.workbench else op["wage_uah"]
            result.update(diff=delta(before, after), op=op)
            check(after["wage"] == cents(wage) == 0 and
                  after["cash"] == before["cash"] and after["job"] == TITLE,
                  "explicit zero lost or treated as dismissal")
            self.report.verdict("zero.preserve_contract", exact_edit(before, after, 0))
            self.shot("12-zero")
            self.page.keyboard.press("Escape")

    def lost_reply(self, key):
        with self.report.step("UI.lost_reply") as result:
            self.dossier()
            self.god("money")
            first = observe(self.app, key)
            el = self.el
            seen = []

            def vanish(route):
                response = route.fetch(max_redirects=0)
                seen.append((response.status, response.json()))
                route.abort("failed")

            self.field("add" if self.workbench else "uah").fill("13.37")
            self.review()
            path = EDITOR if self.workbench else "/api/god"
            self.page.route("**" + path, vanish, times=1)
            self.confirm_button().click()
            self.page.wait_for_function("""() => !document.querySelector('[aria-busy=true].god')
                && document.querySelector('#gw-status')?.dataset.tone==='error'""")
            self.shot("13-lost-reply")
            second = observe(self.app, key)
            check(len(seen) == 1 and seen[0][0] == 200 and len(self.writes) == 1, "missing receipt")
            op = verified_write(self.app, key, first, self.writes[0], seen[0][1])
            result.update(http=seen[0][0], message=el("#gw-status").inner_text(), op=op)
            check(second["cash"] == first["cash"] + 1337 and
                  second["events"] == first["events"] + 1, "lost reply: wrong first commit")
            # Deliberate second manual confirmation, NOT an assertion of automatic retry.
            if not el("#gd-go").is_disabled():
                self.review()
                self.shot("14-retry")
                result["warning"] = el(".gw-review").inner_text()[:350]
                with self.page.expect_response("**" + path) as replay:
                    self.confirm_button().click()
                http = replay.value.status
                check(len(self.writes) == 2, "retry not sent exactly once")
                final = observe(self.app, key)
                safe = retry_safe(*self.writes, http, second, final)
                self.report.verdict("retry.idempotent", safe, http=http,
                                    same_request=self.writes[0] == self.writes[1],
                                    cents_added=final["cash"] - first["cash"],
                                    events_added=final["events"] - first["events"])
            else:
                # Deliberately replay the *same* body, not a fresh draft/revision.
                with self.report.step("retry.idempotent") as retry:
                    try:
                        self.app.call(path, self.writes[0])
                    except HTTPError as error:
                        check(error.code == 409, "unexpected failure on replay")
                        retry["http"] = 409
                    check(second == observe(self.app, key), "replay committed twice")

    def delayed(self, key):
        with self.report.step("UI.inflight") as result:
            page, el = self.page, self.el
            self.dossier()
            before = observe(self.app, key)
            held = []
            self.workbench = modern(self.app)
            path = EDITOR if self.workbench else "/api/resident/1"
            page.route("**" + path, lambda route: held.append(route), times=1)
            with page.expect_request("**" + path):
                el('[data-act="god"]').click()
            if not self.workbench:
                el('[data-key="job"]').click()
                el("[data-f=prof]").fill(TITLE)
                el("[data-f=wage]").fill("10101")
            self.shot("15-pending")
            check(len(held) == 1, "A request not intercepted")
            self.report.verdict("pending.guard", el("#gd-go").is_disabled() or
                                el("#gd-go").get_attribute("aria-disabled") == "true",
                                text=el("#gd-go").inner_text())
            page.keyboard.press("Escape")
            page.keyboard.press("Escape")
            self.dossier(self.app.resident(2)["name"])
            self.god(hero=2)
            initial_b = self.current()
            with page.expect_response("**" + path) as response:
                held[0].continue_()
            data = response.value.json()
            check((data["targets"] == [1] if self.workbench else data["id"] == 1),
                  "A request mismatch")
            page.wait_for_timeout(200)
            result.update(B=initial_b)
            check(self.current() == initial_b and
                  initial_b["name"] == self.app.resident(2)["name"], "late response from A replaced B")
            self.shot("16-delayed")
            page.keyboard.press("Escape")
            page.keyboard.press("Escape")
            check(observe(self.app, key) == before, "pending request changed world")

    def employee(self, key, hero):
        with self.report.step("UI.employee_receipt") as detail:
            before = observe(self.app, key, hero)
            self.dossier(before["name"])
            self.finance(before)
            self.shot("23-employed")
            self.god(hero=hero)
            expected = before["wage"] + 33333
            self.field("wage").fill(str(expected / 100))
            self.review()
            detail["warning"] = self.el(".gw-review").inner_text()[:450]
            detail["op"] = self.submit(key, before)
            self.page.keyboard.press("Escape")
            after = observe(self.app, key, hero)
            self.dossier(before["name"])
            self.finance(after)
            self.shot("24-employed-after")
            self.report.verdict("UI.salary_employee", exact_edit(before, after, expected),
                                hero=hero, diff=delta(before, after))

    def change_job(self, key):
        with self.report.step("UI.change_job") as result:
            self.dossier()
            self.god()
            if self.workbench:
                self.field("schedule").wait_for()
            elif not self.el("[data-op=job] [data-work=schedule], [data-op=job] [data-f=schedule]").count():
                self.report.missing("live.schedule", "no schedule editor in the work section")
            before = observe(self.app, key)
            self.field("profession" if self.workbench else "prof").fill("software_developer")
            self.review()
            self.shot("17-switch")
            op = self.submit(key, before)
            after = observe(self.app, key)
            job = op["changes"]["profession"] if self.workbench else op["profession"]
            result.update(op=op, diff=delta(before, after))
            check(after["job"] == job == "software_developer" and
                  not after["firms"] and after["occupation"] is None and
                  before["wage"] == after["wage"], "unexpected new work")
            self.page.keyboard.press("Escape")

    def advance(self, key):
        for step, date, day in [("week", "2019-01-08", 7), ("month", "2019-02-08", 38)]:
            with self.report.step(f"UI.{step}") as result:
                with self.page.expect_response("**/api/run", timeout=90000) as response:
                    self.el(f'#timebox [data-run="{step}"]').click()
                answer = response.value.json()
                self.el("#timebox [data-run=month]:enabled").wait_for()
                self.page.goto(self.app.url + "/#/overview")
                self.el(f'#ov-body[data-date="{date}"]').wait_for()
                state = observe(self.app, key)
                check(answer["to"] == date and self.app.world()["date"] == date and
                      state["time"] == day * 1440, "wrong clock or double advance")
                result.update(day=day, date=date, wage=state["wage"], earned=state["earned"],
                              cash=state["cash"], events=state["events"], digest=state["digest"])
                self.shot(f"18-{step}")
        return state

    def news(self, key):
        with self.report.step("UI.news") as result:
            self.page.goto(self.app.url + "/#/news")
            el = self.el
            el("#nw-imp").wait_for()
            self.page.wait_for_function("() => !!document.querySelector('#nw-summary')?.textContent")
            feed = self.app.call("/api/news?limit=300&min=1")["items"]
            rows = self.app.events(key)
            matched, other = news_sources(feed, rows)
            result.update(journal=matched[:80], synthetic_ids=other[:80])
            if not matched:
                self.report.missing("news.sources", "no news linked to this journal", SKIP)
            articles = el("#nw-feed article.news")
            check(articles.count() == min(80, len(feed)), "news count disagrees")
            for i, item in enumerate(feed[:80]):
                targets = [int(v) for v in articles.nth(i).locator(".n-links [data-r]")
                           .evaluate_all("a=>a.map(b=>b.dataset.r)")]
                check(targets == item["people"][:3], "news links disagree")
            self.shot("19-news")
            el('#nw-imp [data-v="3"]').click()
            main = [x for x in feed if x["importance"] >= 3]
            check(articles.count() == min(80, len(main)), "wrong main news")
            result.update(all=len(feed), major=len(main))
        if not el("#nw-digest").count():
            self.report.missing("news.digest", "weekly/monthly digest not in R6 navigation")
            return
        for days in (7, 30):
            with self.report.step(f"news.digest.{days}") as step:
                with self.page.expect_response(f"**/api/news/digest?days={days}") as response:
                    el("#nw-digest" if days == 7 else "#days-30").click()
                data = response.value.json()
                el(".nw-edition").wait_for()
                cards = data["cards"]
                check(data["days"] == days and data["now_minutes"] == self.app.world()["now_minutes"]
                      and len(cards) == el(".nw-story").count() <= 5, "wrong digest")
                if not cards:
                    self.report.missing(f"news.sources.{days}", "empty digest", SKIP)
                for card in cards:
                    article = el(f'[data-story="{card["kind"]}-{card["id"]}"]')
                    article.locator("summary").click()
                    refs = [int(x.lstrip("№")) for x in article.locator("li small").all_inner_texts()]
                    check(refs and refs == [int(s["seq"]) for s in card["sources"]]
                          and all(0 < seq <= len(rows) for seq in refs), "untraceable sources")
                step["cards"] = len(cards)
                self.shot(f"20-digest-{days}")
