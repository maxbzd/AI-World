"""Offline end-to-end test on the desktop, a new synthetic world and Chromium."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
from urllib.error import HTTPError

from playwright.sync_api import sync_playwright
import author62  # locate #45 desktop helpers
from smoke import desktop, verify_saved
from studio import post
from transfer import url

PERSON = ("Лидия Рощина, 32 года. Она — рабочая типографии. График: смены. Оклад: 23000. "
          "Любит музыку. Ограничение: без монетизации. Хочет научиться играть на скрипке.")
OTHER = ("Никита Яров, 47 лет. Он — контролёр качества. График: полный день. Оклад: 21000. "
         "Любит чинить часы. Ограничение: без заказов. Хочет чаще видеться с сестрой.")


def refused(base, path, payload, code):
    try:
        post(base, path, payload)
    except HTTPError as err:
        assert err.code == code, (err.code, err.read())
        return
    raise AssertionError("unexpected acceptance")


def exercise(exe, tmp, text, seed, mode, output):
    os.environ["AIWORLD_LOCAL_AUTHOR"] = sys.executable
    if mode == "rules":
        os.environ["AIWORLD_AUTHOR_EXE"] = str(tmp / "absent")
        os.environ["AIWORLD_AUTHOR_GGUF"] = str(tmp / "absent.gguf")
    with desktop(exe, tmp) as port, sync_playwright() as pw:
        base = url(port)
        source = post(base, "/app/api/worlds", dict(name="Проба автора", residents=5,
                                                       seed=seed, studio=True))["id"]
        link = "/app/api/studio/" + source + "/"
        original = post(base, link + "prepare", {"offline": True})
        assert original["local_author"] == {"copy": False}
        req = dict(revision=original["revision"], mode="rules", description=text)
        refused(base, link + "local-author", req, 409)
        errors, remote, cloud, starts = [], [], [], []
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
                                     args=["--disable-dev-shm-usage", "--disable-background-networking"])
        page = browser.new_page(viewport={"width": 1366, "height": 900}, reduced_motion="reduce")
        page.set_default_timeout(60000)
        page.on("pageerror", lambda e: errors.append(str(e)))

        def monitor(route):
            address = route.request.url
            if not address.startswith(base + "/"):
                remote.append(address)
                return route.abort()
            if address.endswith(("/create-character", "/chat", "/sandbase", "/dictation")):
                cloud.append(address)
            if address.endswith("/start"):
                starts.append(route.request.post_data_json)
            return route.continue_()

        page.route("**/*", monitor)
        click = lambda sel: page.locator(sel).click()
        tool = lambda k: click(f'[data-tool="{k}"]')
        local = lambda: click('[data-do="local-author"]')

        def shot(name):
            if output:
                output.mkdir(exist_ok=True, parents=True)
                page.screenshot(path=output / (name + ".jpg"), quality=77, animations="disabled")

        def count(n):
            roster = page.locator(".st-roster-title sup")
            assert int(roster.inner_text().strip()) == n

        def compose(description=text, engine="rules"):
            page.locator("#la-mode").select_option(engine)
            page.locator("#la-description").fill(description)
            tool("compose")

        try:
            page.goto(base + "/menu/studio.html?id=" + source)
            local()
            tool("exit")
            assert len(post(base, "/app/api/worlds", None)["worlds"]) == 1
            local()
            tool("make-copy")
            page.wait_for_function("id => new URL(location.href).searchParams.get('id') !== id", arg=source)
            local()
            copy = post(base, "/app/api/worlds", None)["current"]
            assert copy and copy != source
            prefix = "/app/api/studio/" + copy + "/"
            data = post(base, prefix + "prepare", {"offline": True})
            assert data["local_author"] == {"copy": True} and len(data["people"]) == 5
            req.update(revision=data["revision"])
            refused(base, prefix + "local-author", dict(req, revision="stale"), 409)
            refused(base, prefix + "local-author", dict(req, script="/unused"), 422)
            if mode == "rules":
                refused(base, prefix + "local-author", dict(req, mode="model"), 422)
            compose(text + " Дата рождения: 2021-11-30.")
            page.locator('.workshop [role=alert]').wait_for()
            assert "позже даты мира" in page.locator('.workshop [role=alert]').inner_text()
            shot("conflict")
            tool("exit")
            count(5)
            local()
            page.locator("#la-description").fill(text)
            page.evaluate("""() => {
              document.querySelector('[data-tool=compose]').click();
              document.querySelector('[data-tool=exit]').click();
            }""")
            page.wait_for_timeout(400)
            count(5)
            local()
            compose()
            page.locator("#la-edit").fill("Энергия: 34 или 45")
            tool("correct")
            page.locator('.workshop [role=alert]').wait_for()
            assert page.locator('[data-tool=use-local]').is_disabled()
            tool("exit")
            count(5)

            # Synthetic tampering of a *response*, not a real second model.
            def extra_change(route):
                response = route.fetch()
                result = response.json()
                assert result.get("delta"), result
                result["card"]["wage"] += 100
                route.fulfill(response=response, json=result)

            local()
            compose()
            page.locator("#la-edit").fill("Рост: 152")
            page.route("**/local-author", extra_change, times=1)
            tool("correct")
            page.get_by_text("Кроме разрешённого поля", exact=False).wait_for()
            tool("exit")
            count(5)

            local()
            compose()
            page.locator("#la-edit").wait_for()
            page.evaluate("""() => {
              document.querySelector('[data-tool=use-local]').click();
              document.querySelector('[data-tool=exit]').click();
            }""")
            page.wait_for_timeout(400)
            count(5)
            assert not starts
            local()
            compose()
            tool("use-local")
            page.locator('[data-pick="6"]').wait_for()
            count(6)
            click('[data-do=undo]')
            count(5)
            local()
            page.locator("#la-description").fill(text)
            page.locator("#la-mode").select_option(mode)
            page.set_viewport_size({"width": 390, "height": 844})
            shot("mobile")
            page.set_viewport_size({"width": 1366, "height": 900})
            with page.expect_response("**/local-author", timeout=120000) as pending:
                tool("compose")
            proposal = pending.value.json()
            assert proposal["mode"] == mode, proposal
            page.locator("#la-edit").wait_for()
            shot("preview")
            page.locator(".workshop summary").first.click()
            shot("protected")
            page.locator("#la-edit").fill("Рост: 152")
            with page.expect_response("**/local-author", timeout=120000) as corrected:
                tool("correct")
            change = corrected.value.json()
            card = change["card"]
            assert change["delta"][0] == "portrait.appearance.height_cm"
            assert card["portrait"]["appearance"]["height_cm"] == 152
            page.get_by_text("Изменено ровно одно поле", exact=False).wait_for()
            shot("edited")
            tool("use-local")
            page.locator('[data-pick="7"]').wait_for()
            count(6)
            page.locator('.st-bar [data-tone=saved]').wait_for()
            page.reload()
            page.locator('[data-pick="7"]').wait_for()
            count(6)
            shot("draft")
            click('[data-do=start]')
            click('[data-answer=no]')
            assert not starts and len(post(base, prefix+"prepare", {"offline": True})["people"]) == 5
            click('[data-do=start]')
            with page.expect_response("**/start") as saved:
                click('[data-answer=yes]')
            assert saved.value.ok and len(starts) == 1
            final = next(p for p in starts[0]["people"] if p["id"] == 7)
            assert final == dict(card, id=7)
            assert not errors and not remote and not cloud, (errors, remote, cloud)
            page.close()
            verify_saved(post(base, "/api/resident/7", None), card)
        except Exception:
            print("Browser errors:", errors, "UI:", page.locator("body").inner_text()[-1200:] if not page.is_closed() else "")
            raise
        finally:
            browser.close()

    os.environ.pop("AIWORLD_LOCAL_AUTHOR", None)
    with desktop(exe, tmp) as port:
        base = url(port)
        post(base, "/app/api/worlds/" + copy + "/open", {})
        verify_saved(post(base, "/api/resident/7", None), card)
        post(base, "/app/api/world/close", {})
        post(base, "/app/api/worlds/" + source + "/open", {})
        after = post(base, link + "prepare", {"offline": True})
        assert "local_author" not in after
        assert original["revision"] == after["revision"] and original["people"] == after["people"]
        print("OK:", mode, text.split(",")[0], "5→6; source 5 unchanged; reopen without author; "
              "1 confirmed write, no external page or cloud calls; cancellations + negative controls.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("exe", type=Path)
    cli.add_argument("--model", action="store_true")
    cli.add_argument("--fresh", action="store_true")
    cli.add_argument("--shots", type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        exercise(args.exe, Path(folder), OTHER if args.fresh else PERSON, 62392 if args.fresh else 62351,
                 "model" if args.model else "rules", args.shots)
