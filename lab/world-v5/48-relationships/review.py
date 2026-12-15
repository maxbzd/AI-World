"""Self-checks for metrics and optional local Chromium review of a generated demo."""
import json
import os
import shutil
import sys
from pathlib import Path
from run import MEASURES, fmt, plan, ratio, summary, values


def stats():
    zero = {v: 0 for pair in MEASURES.values() for v in pair}
    assert ratio(zero, "same", "pairs") is None
    assert fmt(None, [0.0]) == "н/д"
    assert fmt(2.0, [0.0, None]) == "2.00 [0.00; 0.00; 1/2]"
    one = dict(zero, paired=2, alive=4)
    large = dict(zero, paired=0, alive=16)
    assert ratio(values([one, large]), "paired", "alive") == 10
    rows = [dict(zero, seed=s, n=n, days=d, arm=a, initial=s, alive=n, cards=n)
            for s,n,d,a in plan(480101,104)]
    for bad in (rows[:-1], list(reversed(rows)), [dict(rows[0], initial=123), *rows[1:]]):
        try:
            summary(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("missing, reordered or unmatched world accepted")
    assert "0/0 → н/д" in summary(rows)
    print("ok: ratios of sums, missing denominators, bootstrap, matched seeds")


def browser(path):
    from playwright.sync_api import sync_playwright
    assert path.name == "index.html"
    source = path.read_text(encoding="utf-8")
    rows = json.loads(source.split("const data=",1)[1].split(",byId=id=>",1)[0])
    with sync_playwright() as pw:
        app = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_BINARY") or shutil.which("chromium"), headless=True)
        for width in [390, 1366]:
            page = app.new_page(viewport={"width": width,"height":860},offline=True)
            errors = []
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto(path.resolve().as_uri())
            assert not page.locator("#scope").is_checked()
            for mode in ["B","C","C-rare","B-rare","B-off","C-off"]:
                page.locator("#scope").set_checked(mode.startswith("C"))
                page.locator("#tempo").select_option(mode[1:])
                row = rows[mode]
                assert page.locator("#arm").get_attribute("data-mode") == mode
                cells = page.locator("#stats tr td:last-child").all_inner_texts()
                assert list(map(int,cells[:5])) == [row[k] for k in ("asks","yes","no","blocked","pairs")]
                for i, field in enumerate(("pair","friend","refusal")):
                    body = page.locator("#cases article").nth(i).inner_text()
                    if row[field]:
                        assert "№" + str(row[field]["seq"]) in body
                        for person in row[field]["people"]:
                            assert f"#{person['id']} {person['name']}" in body
                    else:
                        assert "примера нет" in body
                cmd = page.locator("#command").text_content()
                assert ("--different-only" in cmd) == mode.startswith("C")
                assert "--frequency " + (mode[2:] or "regular") in cmd
                assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
                if mode.endswith("off"):
                    assert row["yes"] == 0 and row["asks"] == 0
            page.reload()
            assert page.locator("#arm").get_attribute("data-mode") == "B" and not errors
            print(f"ok: Chromium {app.version}, {width}px × 6 variants, default after reload")
            page.close()
        app.close()


if __name__ == "__main__":
    stats()
    if len(sys.argv)==2:
        browser(Path(sys.argv[1]))
