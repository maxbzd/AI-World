"""R6 through the shipped browser interface. Selectors are isolated here for №61."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from threading import Thread
from urllib.parse import urlparse

from desktop import cents, check
from evidence import delta, exact_edit, observe, single_record, SKIP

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
        if req.method == "POST" and req.url == self.app.url + "/api/god":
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

    def current(self):
        el = self.el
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
            el("#god").click()
            el("#gd-q").fill(NAME)
            el('[data-sel="1"]').check()
            el('[data-key="job"]').click()
            page.wait_for_timeout(500)
            self.shot("05-main")
            self.compare_form("main.fields", 1)
            el("#gd-q").fill("")
            el('[data-sel="1"]').uncheck()
            el('[data-sel="2"]').check()
            page.wait_for_timeout(500)
            check(el("[data-sel]:checked").count() == 1, "multiple targets")
            self.shot("06-quick-switch")
            self.compare_form("main.quick_A_B", 2)
            page.keyboard.press("Escape")
            el("#gd-go").wait_for(state="hidden")
            check(not self.writes and observe(self.app, key)["events"] ==
                  self.app.call("/api/events?limit=1")["head_seq"], "unexpected edit")

    def dossier(self, name=NAME):
        self.page.goto(self.app.url + "/#/people")
        el = self.el
        el("#pp-q").fill(name)
        el("#pp-body").get_by_text(name, exact=True).first.click()
        el(".rh-main h2").get_by_text(name, exact=True).first.wait_for()
        el('[data-tab="money"]').click()

    def god(self, op="job"):
        with self.page.expect_response("**/api/resident/1") as reply:
            self.el('[data-act="god"]').click()
        check(reply.value.ok, "missing dossier")
        check(reply.value.json()["id"] == 1, "wrong hero")
        self.el(f'[data-key="{op}"]').click()

    def review(self):
        self.el("#gd-go").click()
        self.el('[data-confirm=yes]').wait_for()

    def submit(self, double=False):
        with self.page.expect_response("**/api/god") as reply:
            button = self.el("[data-confirm=yes]")
            if double:
                button.dblclick()
            else:
                button.click()
        check(reply.value.ok and reply.value.json()["touched"] == 1, "God edit not acknowledged")
        self.el("#gd-go").wait_for(state="hidden")
        self.page.wait_for_timeout(250)

    def salary(self, key, initial):
        page, el = self.page, self.el
        with self.report.step("UI.search_dossier"):
            self.dossier()
            check("Будни · 4 часа" in el(".drawer").inner_text(), "missing shift in dossier")
            self.shot("07-dossier")
            self.god()
            self.shot("08-dossier-editor")
            self.compare_form("dossier.fields", 1)
        with self.report.step("UI.blank_then_cancel"):
            el("[data-f=wage]").fill("")
            el("[data-f=wage]").press("Tab")
            check(el("#gd-go").is_disabled() and not self.writes, "empty treated as zero")
            self.shot("09-blank")
            el("[data-f=wage]").fill("12345.67")
            self.review()
            self.shot("10-confirm")
            el("[data-confirm=no]").click()
            check(observe(self.app, key) == initial and not self.writes, "cancel changed state")
        with self.report.step("UI.double_confirm") as evidence:
            self.review()
            text = el(".gw-review-ops").inner_text()
            self.report.verdict("review.exact_wage",
                                bool(re.search(r"12\s?345[.,]67", text)), shown=text)
            self.submit(double=True)
            check(len(self.writes) == 1 and self.writes[0]["targets"] == [1], "wrong POST count")
            rows = self.app.events(key)
            op = single_record(rows, initial["events"], 1)
            check(self.writes[0]["ops"] == [op] and cents(op["wage_uah"]) == 1234567,
                  "journal != POST")
            current = observe(self.app, key)
            evidence.update(op=op, diff=delta(initial, current))
            self.report.verdict("UI.salary_only", exact_edit(initial, current, 1234567),
                                changed=sorted(evidence["diff"]))
            self.shot("11-result")
            page.keyboard.press("Escape")
            return current

    def zero(self, key):
        with self.report.step("UI.zero") as result:
            self.dossier()
            self.god()
            before = observe(self.app, key)
            self.el("[data-f=wage]").fill("0")
            self.review()
            self.submit()
            after = observe(self.app, key)
            op = single_record(self.app.events(key), before["events"], 1)
            result.update(diff=delta(before, after), op=op)
            check(after["wage"] == cents(op["wage_uah"]) == 0 and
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
                seen.append([response.status, response.json().get("touched")])
                route.abort("failed")

            self.page.route("**/api/god", vanish, times=1)
            el("[data-f=uah]").fill("13.37")
            self.review()
            el("[data-confirm=yes]").click()
            self.page.wait_for_function("""() => !document.querySelector('[aria-busy=true].god')
                && document.querySelector('#gw-status')?.dataset.tone==='error'""")
            self.shot("13-lost-reply")
            second = observe(self.app, key)
            result.update(reply=seen, status=el("#gw-status").inner_text())
            check(seen == [[200, 1]] and second["cash"] == first["cash"] + 1337 and
                  second["events"] == first["events"] + 1, "lost reply: wrong first commit")
            # Deliberate second manual confirmation, NOT an assertion of automatic retry.
            if not el("#gd-go").is_disabled():
                self.review()
                self.shot("14-retry")
                result["warning"] = el(".gw-review").inner_text()[:350]
                self.submit()
                final = observe(self.app, key)
                self.report.verdict("retry.idempotent", second == final,
                                    same_request=self.writes[-1] == self.writes[-2],
                                    cents_added=final["cash"] - first["cash"],
                                    events_added=final["events"] - first["events"])
            else:
                self.report.missing("retry.idempotent", "retry blocked by UI", SKIP)

    def delayed(self, key):
        with self.report.step("UI.inflight") as result:
            page, el = self.page, self.el
            self.dossier()
            before = observe(self.app, key)
            held = []
            page.route("**/api/resident/1", lambda route: held.append(route), times=1)
            el('[data-act="god"]').click()
            el('[data-key="job"]').click()
            check(len(held) == 1, "A request not intercepted")
            el("[data-f=prof]").fill(TITLE)
            el("[data-f=wage]").fill("10101")
            self.shot("15-pending")
            self.report.verdict("pending.guard", el("#gd-go").is_disabled() or
                                el("#gd-go").get_attribute("aria-disabled") == "true",
                                text=el("#gd-go").inner_text())
            page.keyboard.press("Escape")
            page.keyboard.press("Escape")
            self.dossier(self.app.resident(2)["name"])
            with page.expect_response("**/api/resident/2") as response:
                el('[data-act="god"]').click()
            check(response.value.json()["id"] == 2, "B request mismatch")
            el('[data-key="job"]').click()
            initial_b = self.current()
            with page.expect_response("**/api/resident/1") as response:
                held[0].continue_()
            check(response.value.json()["id"] == 1, "A request mismatch")
            page.wait_for_timeout(200)
            result.update(B=initial_b)
            check(self.current() == initial_b and
                  initial_b["name"] == self.app.resident(2)["name"], "late response from A replaced B")
            self.shot("16-delayed")
            page.keyboard.press("Escape")
            page.keyboard.press("Escape")
            check(observe(self.app, key) == before, "pending request changed world")

    def change_job(self, key):
        with self.report.step("UI.change_job") as result:
            self.dossier()
            self.god()
            if not self.el("[data-op=job] [data-work=schedule], [data-op=job] [data-f=schedule]").count():
                self.report.missing("live.schedule", "no schedule editor in the work section")
            before = observe(self.app, key)
            self.el("[data-f=prof]").fill("software_developer")
            self.review()
            self.shot("17-switch")
            self.submit()
            after = observe(self.app, key)
            op = single_record(self.app.events(key), before["events"], 1)
            result.update(op=op, diff=delta(before, after))
            check(after["job"] == op["profession"] == "software_developer" and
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
            check(len({x["id"] for x in feed}) == len(feed), "duplicate news")
            for item in feed:
                seq = int(item["id"].split("-")[0])
                check(0 < seq <= len(rows) and rows[seq-1][0] == seq, "news has no source")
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
                for card in cards:
                    article = el(f'[data-story="{card["kind"]}-{card["id"]}"]')
                    article.locator("summary").click()
                    refs = [int(x.lstrip("№")) for x in article.locator("li small").all_inner_texts()]
                    check(refs and refs == [int(s["seq"]) for s in card["sources"]]
                          and all(0 < seq <= len(rows) for seq in refs), "untraceable sources")
                step["cards"] = len(cards)
                self.shot(f"20-digest-{days}")
