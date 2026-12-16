"""Exercise the real Desktop R6 screens. No route fulfillment or DOM injection."""
import copy
from urllib.parse import urlparse, parse_qs

from desktop import require
from journal import compare_wire, reconcile, digest
from platforms import NAMES


def check_mutants(rows, world, pages):
    results = {}
    for reason in ("origin owner", "unknown origin", "slot budget", "wire action", "partial history", "audience"):
        test_rows, snap, test_pages = rows, world, pages
        follow = next(i for i, e in enumerate(rows)
                      if any(a.get("follow_origin") for a in e["payload"].get("actions", [])))
        if reason == "wire action":
            test_pages = copy.deepcopy(pages)
            e = next(e for p in test_pages for e in p["events"] if e["seq"] == follow + 1)
            e["payload"]["actions"][0]["follow_origin"]["reader"] = 0
        elif reason == "partial history":
            test_pages = [dict(p, events=[e for e in p["events"] if e["seq"] != follow + 1]) for p in pages]
        elif reason == "audience":
            snap = copy.deepcopy(world)
            snap["residents"][0]["followers"] += 1
        else:
            test_rows = list(rows)
            test_rows[follow] = copy.deepcopy(rows[follow])
            a = test_rows[follow]["payload"]["actions"][0]
            if reason == "origin owner":
                a["follow_origin"]["author"] = a["follow_origin"]["reader"]
            elif reason == "unknown origin":
                a["follow_origin"]["post"] = 99999999
            else:
                a["minutes"] += 1
        try:
            reconcile(test_rows, snap)
            compare_wire(test_rows, test_pages)
        except ValueError as err:
            require(str(err).startswith(reason), "mutant hit wrong assertion: " + str(err))
            results[reason] = str(err)
        else:
            raise ValueError("mutant escaped: " + reason)
    return results


class View:
    def __init__(self, browser, desktop, out, width):
        self.d, self.out = desktop, out
        self.page = page = browser.new_page(viewport=dict(width=width, height=900),
                                            reduced_motion="reduce", locale="ru-RU", service_workers="block")
        page.set_default_timeout(30000)
        self.responses, self.errors, self.writes = [], [], []
        page.on("pageerror", lambda err: self.errors.append(str(err)))
        page.on("response", self.response)
        page.route("**/*", self.route)

    def route(self, route):
        req = route.request
        if not req.url.startswith(self.d.base + "/"):
            self.errors.append("nonlocal request blocked")
            route.abort()
            return
        path = urlparse(req.url).path
        if req.method != "GET" and path != "/app/api/heartbeat":
            self.writes.append((req.method, path))
        route.continue_()

    def response(self, response):
        path = urlparse(response.url).path
        if path.startswith("/api/") and not response.ok:
            self.errors.append(f"{response.status} {path}")
        if path == "/api/events" and response.ok:
            self.responses.append(response)

    def create(self, seed):
        p = self.page
        p.goto(self.d.base+"/menu/")
        p.locator(".menu [data-go=new]").click()
        p.fill("#nw-name", f"Контроль {seed}")
        p.fill("#nw-n", "60")
        p.click("#nw-origin summary")
        p.fill("#nw-seed", str(seed))
        with p.expect_response("**/app/api/worlds") as created:
            p.click("#nw-go")
        require(created.value.ok, "world creation failed")
        p.click("[data-do=start]")
        world = parse_qs(urlparse(p.url).query)["id"][0]
        p.click("#st-decision [data-answer=yes]")
        p.wait_for_selector("[data-run=month]:visible")
        p.keyboard.press("Control+k")
        p.fill("#pal-q", "Соцсеть")
        p.locator("#pal-list").get_by_text("Соцсеть", exact=True).click()
        p.wait_for_selector("#sx-confirmed")
        require(p.locator(".sx-post").count() == 0, "new world shows old history")
        with p.expect_response("**/api/run") as run:
            p.locator("[data-run=month]:visible").first.click()
        require(run.value.ok and run.value.json()["to"] == "2019-02-01", "month did not finish")
        p.wait_for_selector(".sx-post")
        return world

    def shot(self, label):
        if self.out:
            self.page.evaluate("document.fonts.ready")
            self.page.screenshot(path=self.out/(label+".jpg"), quality=83, animations="disabled")

    def reveal(self, locator):
        locator.evaluate("e=>e.scrollIntoView({block:'center',behavior:'instant'})")
        self.page.wait_for_timeout(220)
        require(locator.is_visible() and locator.evaluate(
            "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().width<=innerWidth"), "card overflow")

    def inspect(self, world, seed, mode):
        d, p = self.d, self.page
        snap = d.call("/api/world")
        require(snap["world_id"] == world and snap["seed"] == seed and len(snap["residents"]) == 60, "wrong world")
        rows = list(d.events(world))
        posts, receipts, people, summary = reconcile(rows, snap)
        require(bool(receipts) == (mode == "C"), "origin coverage unexpected")
        self.responses.clear()
        self.writes.clear()
        # Cold HTTP history: do not mistake a cached websocket state for server evidence.
        p.goto(d.base+"/#/social") if p.url == "about:blank" else p.reload()
        p.wait_for_selector(".sx-post")
        p.wait_for_function("!document.querySelector('.rd-discreet[role=status],.rd-warning')")
        p.wait_for_function("n=>document.querySelector('#sx-confirmed .cnt')?.textContent==String(n)", arg=len(receipts))
        p.wait_for_timeout(500)
        pages = [response.json() for response in self.responses]
        summary["client_history"] = compare_wire(rows, pages)
        summary["history_queries"] = [urlparse(r.url).query for r in self.responses]
        if receipts:
            summary["damaged_copies"] = check_mutants(rows, snap, pages)
        self.cards(posts, people)
        # This is post search in #80, not an alias in a service catalog.
        summary["visible_service_controls"] = [
            name for name in NAMES.values() if p.locator(
                ".rd-social button:visible,.rd-social a:visible,.rd-social [role=tab]:visible"
            ).filter(has_text=name).count()
        ]
        summary["search_scope"] = p.locator("#sx-q").get_attribute("aria-label")
        p.fill("#sx-q", "Twitter")
        p.wait_for_selector("[data-sx-reset]")
        summary["twitter_post_hits_visible"] = p.locator(".sx-post").count()
        p.click("[data-sx-reset]")
        if receipts:
            p.click("#sx-confirmed")
        pid = max(receipts or posts)
        post, author = posts[pid], posts[pid]["author"]
        card = p.locator(".sx-post").filter(has=p.locator(f'[data-trail="{pid}"]'))
        card.locator("summary").click()
        self.reveal(card)
        self.shot("story" if receipts else "off")
        require("Расчётные реакции" in card.inner_text(), "estimates not labelled")
        readers = sorted(receipts.get(pid, []), key=lambda e: (e["t"], e["seq"]))
        require(card.locator("li").count() == len(readers), "missing or extra subscriber")
        for item, r in zip(card.locator("li").all(), readers):
            require(item.locator("strong").inner_text() == people[r["reader"]]["name"]
                    and int(item.locator("[data-source]").get_attribute("data-source")) == r["seq"], "reader")
        if not readers:
            require("подтверждённых подписок" in card.inner_text().lower(), "unconfirmed source")
        for seq in [post["seq"]] + [r["seq"] for r in readers]:
            card.locator(f'[data-source="{seq}"]').click()
            panel = p.locator("dialog.sx-source")
            panel.wait_for()
            self.reveal(panel)
            text = panel.inner_text()
            require(f"Журнал · №{seq}" in text and f"пост №{pid}" in text
                    and panel.locator("blockquote").inner_text() == post["text"]
                    and people[author]["name"] in text and "follow_origin" not in text, "source card")
            if seq != post["seq"]:
                reader = next(r["reader"] for r in readers if r["seq"] == seq)
                require(f"{people[reader]['name']} (№{reader}) → {people[author]['name']} (№{author})" in text
                        and f"Источник: запись №{post['seq']} " in text, "source pair")
                self.shot("source")
            panel.get_by_text("Закрыть").click()
            panel.wait_for(state="detached")
        with p.expect_response(d.base+f"/api/resident/{author}") as profile:
            card.locator(".who button").click()
        hero = profile.value.json()
        p.wait_for_selector(".rh-main h2")
        require(hero["id"] == author and hero["name"] == people[author]["name"] == p.inner_text(".rh-main h2"), "dossier")
        social = hero["social"]
        count = p.locator(".rh-kpis div").filter(has_text="подписчиков").locator("b")
        require(int("".join(count.inner_text().split())) == social["followers"] == people[author]["followers"]
                and social["posts"] == sum(a["author"] == author for a in posts.values())
                and social["following"] == len(people[author]["following"]), "profile counters")
        self.shot("dossier")
        require(not self.errors and not self.writes, f"browser errors/writes: {self.errors}, {self.writes}")
        require(d.call("/api/world") == snap and digest(list(d.events(world))) == summary["journal_sha256"],
                "passive navigation modified simulation")
        summary.update(mode=mode, chain=dict(post=pid, text=post["text"], seq=post["seq"], t=post["t"],
                                             author=author, name=hero["name"], readers=readers,
                                             followers=social["followers"], estimated_likes=post["likes"],
                                             estimated_comments=post["comments"]))
        return summary

    def cards(self, posts, people):
        p = self.page
        for _ in range(len(posts) // 40):
            if not p.locator("#sx-more").count():
                break
            p.click("#sx-more")
        cards = p.locator(".sx-post").evaluate_all("""nodes=>nodes.map(e=>{
            const who=e.querySelector('.who button');
            return [Number(e.querySelector('[data-trail]').dataset.trail),Number(who.dataset.r),
                who.innerText,e.querySelector('.sx-text').innerText,
                ...[...e.querySelectorAll('.sx-metrics [aria-label]')].map(x=>Number(x.innerText.replace(/\\s/g,'')))];
        })""")
        expected = [[pid, r["author"], people[r["author"]]["name"], r["text"], r["likes"], r["comments"]]
                    for pid, r in reversed(posts.items())]
        require(cards == expected, "visible post, author or estimated count mismatch")

    def switch(self, active, seed):
        """Second menu session, still-open Social tab. Trigger the player's Refresh command."""
        p, d = self.page, self.d
        p.goto(d.base+"/#/social")
        p.reload()
        p.wait_for_selector(".sx-post")
        p.wait_for_function("!document.querySelector('.rd-discreet[role=status],.rd-warning')")
        p.wait_for_timeout(500)
        a_log = list(d.events(active))
        a_snap = d.call("/api/world")
        a_posts, _, _, _ = reconcile(a_log, a_snap)
        require(a_snap["world_id"] == active, "source world changed")
        d.call("/app/api/world/close", {})
        other = d.call("/app/api/worlds", dict(name=f"Проверка {seed}", seed=seed, residents=60))["id"]
        require(other != active, "duplicate world ID")
        d.call("/api/run", {"days": 14})
        world = d.call("/api/world")
        require(world["seed"] == seed and world["world_id"] == other, "switch failed")
        posts, _, people, summary = reconcile(list(d.events(other)), world)
        p.keyboard.press("Control+k")
        p.fill("#pal-q", "Обновить данные")
        with p.expect_response(d.base+"/api/world") as refreshed:
            p.locator("#pal-list").get_by_text("Обновить данные", exact=True).click()
        require(refreshed.value.json()["world_id"] == other, "refresh did not get second snapshot")
        p.mouse.move(0, 0)
        p.locator(".toast").filter(has_text="Обновляю данные").wait_for(state="detached")
        p.wait_for_function("!document.querySelector('.rd-discreet[role=status],.rd-warning')")
        # A temporary pre-refresh render is not a defect. Inspect after the toast and
        # six additional seconds, long past the debounce and render timers.
        p.wait_for_timeout(6000)
        visible = p.locator(".sx-post").evaluate_all("""nodes=>nodes.map(e=>[
          Number(e.querySelector('[data-trail]').dataset.trail), e.querySelector('.sx-text').innerText,
          Number(e.querySelector('.who button').dataset.r), e.querySelector('.who button').innerText])""")
        missing = [pid for pid, *_ in visible if pid not in posts]
        wrong = [pid for pid, text, author, name in visible if pid in posts and
                 (text, author, name) != (posts[pid]["text"], posts[pid]["author"], people[posts[pid]["author"]]["name"])]
        estimates = p.locator(".sx-post").evaluate_all(r"""nodes=>nodes.map(e=>[
            Number(e.querySelector('[data-trail]').dataset.trail),
            ...[...e.querySelectorAll('.sx-metrics [aria-label]')].map(x=>Number(x.innerText.replace(/\s/g,'')))])""")
        wrong_counts = [dict(post=pid, actual=values, expected=[posts[pid]["likes"], posts[pid]["comments"]])
                        for pid, *values in estimates if pid in posts and
                        values != [posts[pid]["likes"], posts[pid]["comments"]]]
        order = [c[0] for c in visible]
        expected = list(reversed(posts))[:40]
        require(digest(list(d.events(active))) == digest(a_log), "old world changed")
        stale = [dict(id=pid, old_seq=a_posts[pid]["seq"], author=author, name=name, text=text)
                 for pid, text, author, name in visible if pid in missing and pid in a_posts
                 and text == a_posts[pid]["text"] and a_posts[pid]["author"] == author]
        self.shot("switched")
        if stale:
            sample = stale[0]
            p.locator(f'[data-rdkey="person-{sample["id"]}"]').click()
            p.wait_for_selector(".rh-main h2")
            sample["opened_name"] = p.inner_text(".rh-main h2")
            sample["second_world_resident"] = people[sample["author"]]["name"]
            self.shot("opened")
            p.keyboard.press("Escape")
            p.locator(".rh-main h2").wait_for(state="detached")
        p.reload()
        p.wait_for_selector(".sx-post")
        p.wait_for_function("!document.querySelector('.rd-discreet[role=status],.rd-warning')")
        p.wait_for_timeout(600)
        self.cards(posts, people)
        self.shot("reloaded")
        require(d.call("/api/world") == world and digest(list(d.events(other))) == summary["journal_sha256"],
                "switch changed new save")
        require(not self.errors and not self.writes, f"switch errors: {self.errors}, {self.writes}")
        return dict(other=seed, other_posts=len(posts), other_log=summary["journal_sha256"],
                    before_reload_cards=len(visible), absent_ids=missing, mismatched_ids=wrong,
                    expected_first=max(posts), displayed_first=visible[0][0] if visible else None,
                    sample_from_previous=stale[0] if stale else None, matching_old_posts=len(stale),
                    estimated_count_mismatch=wrong_counts,
                    refresh_consistent=order == expected and not missing and not wrong and not wrong_counts,
                    full_reload_consistent=True)
