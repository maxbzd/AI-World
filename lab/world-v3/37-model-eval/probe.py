"""Layer-specific negative controls against a real, separate desktop executable."""
import argparse
import json
import os
import time
from pathlib import Path

from cases import corpus
from collect import canonical
from desktop import desktop, response, trial


def fixture(payload, mode):
    from smoke_studio_next import fixture as make_complete
    ctx = json.loads(payload["messages"][1]["content"])
    if "missing" in ctx:
        if ctx["missing"] != ["portrait.history.childhood"]:
            raise AssertionError(ctx["missing"])
        add = {"portrait.history.childhood": "Собирала старые билеты в синюю папку"}
        if mode == "overwrite":
            add["age"] = 70
        return response(payload, {"fill": add})
    complete = make_complete({"message": "full fixture", "sample": ctx.get("sample", {})}, "ПОЛНАЯ") if "sample" in ctx else None
    if mode in ("missing", "overwrite"):
        del complete["person"]["portrait"]["history"]["childhood"]
    if mode == "delay":
        time.sleep(.35)
    if mode == "repeat_blocks":
        complete["person"]["portrait"]["history"]["childhood"] = complete["person"]["portrait"]["headline"]
    if mode == "substitution":
        return dict(response(payload, complete), model="wrong-identity")
    data = {
        "small": {"reply": "Ирма готова", "person": {"name": "Ирма Свет", "age": 36}},
        "broken": '{"reply":"не закончил",',
        "empty": "",
        "duplicate": '{"reply":"один","person":null,"person":null}',
        "clarify": {"reply": "Какой итоговый возраст?", "person": None},
        "extra": {"reply": "Лишняя", "changes": {"age": 46, "cash": 0}},
        "protected": {"reply": "Новое имя", "changes": {"name": "Клим Луг"}},
        "exact": {"reply": "Исправляю возраст", "changes": {"age": 46}},
        "wrong": {"reply": "Игнорирую поправку", "changes": {"age": 36}},
        "wrong_route": {"reply": "Исправлено", "changes": {"age": 36}},
        "swapped": {"reply": "Не тот режим", "person": None},
    }.get(mode, complete)
    return response(payload, data, "length" if mode == "length" else "stop")


def checks(app):
    cases = corpus()
    results = []
    for code, mode, fill, status, calls in [
        ("C01.0", "full", False, 200, 1),   # well formed but wrong person
        ("C01.0", "small", False, 422, 1),
        ("C01.0", "small", True, 422, 1),
        ("C01.0", "missing", False, 422, 1),
        ("C01.0", "missing", True, 200, 2),
        ("C01.0", "overwrite", True, 502, 2),
        ("C01.0", "broken", True, 502, 1),
        ("C01.0", "duplicate", True, 502, 1),
        ("C01.0", "repeat_blocks", True, 422, 1),
        ("C01.0", "empty", True, 502, 1),
        ("C01.0", "length", True, 502, 1),
        ("C01.0", "substitution", True, 502, 1),
        ("C01.0", "wrong_route", True, 422, 1),
        ("C08.0", "clarify", True, 200, 1),
        ("E01.0", "exact", False, 200, 1),
        ("E01.0", "extra", False, 422, 1),
        ("E06.0", "protected", False, 422, 1),
        ("E01.0", "wrong", False, 200, 1),  # scope is not meaning
        ("E01.0", "swapped", False, 422, 1),
        ("C01.0", "delay", True, 200, 1),
        ("C01.0", "full", True, 200, 1),
    ]:
        t0 = time.monotonic()
        s, result = trial(app, code, cases[code], lambda p: fixture(p, mode), fill)
        assert (s, len(app.model.requests)) == (status, calls), (code, mode, s, result)
        if mode == "delay":
            assert time.monotonic() - t0 >= .35
        if mode == "clarify":
            assert result["person"] is None
        if mode == "exact":
            assert result["changes"] == {"age": 46}
        if mode == "wrong":
            assert result["changes"] != cases[code]["want"]
        if mode == "full":
            assert result["person"]["name"] != cases[code]["want"]["name"]
        if mode == "missing" and fill:
            assert result["person"]["portrait"]["history"]["childhood"] == "Собирала старые билеты в синюю папку"
        results.append([code, mode, fill, s, calls])
    # No connection for invalid selection or refusal of possible external charges.
    req = dict(model_id="absent", message="Студия", id=app.data["next_id"], revision=app.data["revision"])
    count = len(app.model.requests)
    app.api(app.prefix + "create-character", req, 400)
    assert count == len(app.model.requests)
    results.append(["selection", "absent", False, 400, 0])
    from studio16_cases import SECOND
    app.api("settings", dict(custom=[dict(name=SECOND, model=SECOND, base_url="https://fixture.invalid/v1", rpm=20)]))
    choices = app.api(app.prefix + "prepare", {"offline": True})["editors"]
    option = next(item for item in choices if item["name"] == SECOND)
    assert option["confirm"]
    refused = app.api(app.prefix + "create-character", dict(req, model_id=option["id"]), 400)
    assert "подтвердите" in refused and count == len(app.model.requests)
    results.append(["consent", "refused", False, 400, 0])
    app.setup()
    return results


def browser_check(app):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
                                     args=["--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1366, "height": 820})
        page.set_default_timeout(25000)
        js_errors = []
        page.on("pageerror", lambda e: js_errors.append(str(e)))
        page.on("dialog", lambda e: e.accept())
        page.goto(app.ui)
        page.locator("[data-do=create]").click()
        panel = page.locator("dialog[open]")
        area = panel.get_by_label("Описание нового героя")
        submit = panel.locator("[data-tool=draft-model]")
        add = panel.locator("[data-tool=draft-add]")
        app.model.requests = []
        app.model.reply = lambda p: fixture(p, "small")
        area.fill(corpus()["C01.0"]["message"])
        panel.locator("[data-fill]").check()
        submit.click()
        expect(panel.locator(".st-draft-note")).to_contain_text("Черновик не изменён")
        assert not add.count() and len(app.model.requests) == 1
        expect(area).to_have_value(corpus()["C01.0"]["message"])
        app.model.reply = lambda p: fixture(p, "missing")
        area.fill("Марта Зарічна, 29, специалист по звукам трамвая.")
        panel.locator("[data-fill]").check()
        submit.click()
        expect(add).to_be_visible()
        expect(panel.locator("article strong")).to_have_text("Марта Зарічна")
        assert len(app.model.requests) == 3
        assert len(app.api(app.prefix + "prepare", {"offline": True})["people"]) == 5
        add.click()
        expect(page.locator("[data-k=age][type=number]")).to_have_value("29")
        page.locator("[data-path=age]").click()
        original = page.locator('[data-k="portrait.biography"]').input_value()
        app.model.reply = lambda p: fixture(p, "exact")
        page.locator(".st-chat form textarea").fill(corpus()["E01.0"]["message"])
        page.locator(".st-chat form button").click()
        apply = page.locator("[data-do=apply]")
        expect(apply).to_be_visible()
        expect(page.locator("[data-k=age][type=number]")).to_have_value("29")
        apply.click()
        expect(page.locator("[data-k=age][type=number]")).to_have_value("46")
        expect(page.locator('[data-k="portrait.biography"]')).to_have_value(original)
        assert not js_errors and len(app.model.requests) == 4
        print("Chromium", browser.version, "partial refused → preview after 1 fill → age only after confirmation")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    with desktop(args.game, args.exe) as target:
        results = checks(target)
        print(canonical(results))
        print(len(results), "API-проб,", sum(r[-1] for r in results), "вызовов имитатора")
        if args.browser:
            browser_check(target)
