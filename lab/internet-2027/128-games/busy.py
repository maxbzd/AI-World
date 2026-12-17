"""Counterexample from the first holdout, without changing the actor or clock."""
from pathlib import Path
import json
import os
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from owner import Demo, PUBLISH, ex, journal, require, start
from serve import server


def negative(db, shot):
    d = Demo(db, *start(db, 12811))
    d.do(d.owner, PUBLISH)
    d.do(d.player, dict(kind="wish", enabled=True))
    d.do(d.player, dict(kind="wish", enabled=False))
    d.do(d.player, dict(kind="play", moves=[0, 1, 2]), False)
    before = ex(db, "stats")
    require(not d.get(d.player)["page"]["me"]["can_trial"])
    with server(db, d.owner, d.player) as http, sync_playwright() as api:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            browser = api.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
            p = browser.new_page(viewport={"width": 390, "height": 850}, locale="ru")
            p.goto(f"http://127.0.0.1:{http.server_port}/")
            expect(p.locator("#slot")).to_contain_text("Сейчас партия недоступна")
            expect(p.get_by_role("button", name="Испытать")).to_be_disabled()
            expect(p.locator(".lamp:disabled")).to_have_count(3)
            p.screenshot(path=shot, full_page=True, type="jpeg", quality=68)
            version = browser.version
            browser.close()
        finally:
            http.shutdown()
    denial, _ = d.do(d.player, dict(kind="trial", moves=[0]), False)
    require(denial["reason"] in ("busy", "unavailable") and not denial["event_refs"])
    require(denial["cost_minutes"] == denial["amount_minor"] == 0)
    require(ex(db, "stats") == before and len(journal(db)) == 3)
    return dict(seed=12811, player=d.player, browser=version, minute=before["now"],
                digest=before["digest"], trial_controls="disabled", denial=denial)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(negative(Path(tmp) / "case.db", Path(sys.argv[1]))))
