"""Presentation check only. Inject synthetic 'before' and already-validated Rust replies."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path

from blind import read_input
from cases import corpus
from collect import canonical, digest
from desktop import desktop
from replay import index, key, read_rows
from score import get, same, strict


def render(root, exe, responses, verdicts):
    from playwright.sync_api import sync_playwright, expect

    inputs = read_input()
    raw = index(responses)
    cases = corpus()
    with desktop(root, exe) as app, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
                                     args=["--disable-dev-shm-usage"])
        for verdict in verdicts:
            m, code = key(verdict)
            case = cases[code.split(":")[0]]
            result = verdict["direct"]
            if case["task"] != "edit" or result["status"] != 200 or not result["changes"]:
                continue
            first = raw[m, code]
            if digest(first) != verdict["raw"]:
                raise ValueError("Несвязанный ответ")
            current = inputs[case["family"]]
            expected = {k: v for k, v in result["changes"].items() if not same(get(current, k), v)}
            reply = strict(first["text"])["reply"]
            state = deepcopy(app.data)
            state["people"][0] = current
            payload = dict(reply=reply, changes=result["changes"], calls=1, model="lab")
            seen = []
            errors = []
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.set_default_timeout(20000)
            page.on("pageerror", lambda e: errors.append(str(e)))

            def display(route):
                seen.append(route.request.post_data_json["person"])
                route.fulfill(json=payload)

            page.route("**/prepare", lambda route: route.fulfill(json=state))
            page.route("**/chat", display)
            page.goto(app.ui)
            age = page.locator("[data-k=age][type=number]")
            name = page.locator("[data-k=name]")
            expect(age).to_have_value(str(current["age"]))
            expect(name).to_have_value(current["name"])
            page.locator("[data-do=chat]").click()
            panel = page.locator(".st-chat")
            panel.locator("form textarea").fill(case["message"])
            panel.locator("form button").click()
            expect(panel.locator(".st-msg.assistant").last).to_contain_text(reply.strip()[:18])
            assert len(seen) == 1 and same(seen[0], current), (code, seen)
            diff = panel.locator(".st-diff > div")
            expect(diff).to_have_count(len(expected))
            if "age" in expected:
                expect(diff).to_have_text(str(expected["age"]))
            if expected:
                expect(panel.locator("[data-do=apply]")).to_be_visible()
                panel.locator("[data-do=reject]").click()
            expect(panel.locator("[data-do=apply]")).to_have_count(0)
            expect(age).to_have_value(str(current["age"]))
            expect(name).to_have_value(current["name"])
            assert not errors, errors
            page.close()
            yield dict(model=m, id=code, visible=sorted(expected), source="ui_replay")
        browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("game", "exe", "responses", "verdicts", "destination"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    checks = list(render(a.game, a.exe, read_rows(a.responses), read_rows(a.verdicts)))
    with a.destination.open("x", encoding="utf-8") as f:
        for item in checks:
            print(canonical(item), file=f)
    print(len(checks), "непустых наборов правок,", sum(bool(i["visible"]) for i in checks),
          "отображённых предложений; ни одно не применялось")
