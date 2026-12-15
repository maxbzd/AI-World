"""Black-box checks against disposable SQLite saves, including failure paths."""
import sqlite3
import sys
import urllib.error
import urllib.request
from contextlib import closing
from desktop import desktop


def rejected(call, status=400, message=None):
    try:
        call()
    except urllib.error.HTTPError as e:
        assert e.code == status, e
        if message:
            assert message in e.read().decode(), message
    else:
        raise AssertionError("expected rejection")


exe = sys.argv[1]
with desktop(exe) as app:
    key = app.create(230001)
    initial = app.fingerprint(key)
    source = app.lab(key)["source"]
    valid = dict(source=source, hero=1, days=7, action="grant")
    url = app.url + f"/app/api/worlds/{key}/experiment"
    req = urllib.request.Request(url, b"{}", {"Content-Type": "application/json"})
    rejected(lambda: urllib.request.urlopen(req), 403)
    for change in ({"hero": 0}, {"days": 0}, {"days": 91}, {"action": "kill"},
                   {"source": dict(source, model="unverified")}, {"op": "kill"}):
        rejected(lambda: app.lab(key, dict(valid, **change)))
    assert app.fingerprint(key) == initial
    # Existing engine: the chain of actions started at midnight can finish
    # after the clock boundary, but these actions already belong to the log.
    app.call("/api/run", {"days": 90})
    grown = app.lab(key)["source"]
    assert grown["max_at"] > grown["start"]
    rejected(lambda: app.lab(key, valid), message="неоднозначно")
    before = app.fingerprint(key)
    recipe = app.lab(key, dict(valid, source=grown))["recipe"]
    app.call("/app/api/world/close", {})
    assert app.lab(key, recipe)["recipe"] == recipe
    app.call(f"/app/api/worlds/{key}/open", {})
    assert app.fingerprint(key) == before
    app.call("/app/api/world/close", {})
    # Damage just a fixture copy, not the source.
    copy = app.call(f"/app/api/worlds/{key}/duplicate", {"reseed": False})["id"]
    with closing(sqlite3.connect(app.db(copy))) as db:
        db.execute("UPDATE events SET payload='invalid' WHERE seq=2")
        db.commit()
    rejected(lambda: app.lab(copy), message="Повреждён журнал")
    assert app.fingerprint(key) == before
    assert app.db(copy).exists() and not list(app.data.glob("aiworld-fork-*"))
    print("PASS: guard, invalid inputs, clock overflow, stale protocol, reopen, corrupted copy")

with desktop(exe) as app:
    pending = app.call("/app/api/worlds", {"studio": True, "residents": 5})["id"]
    rejected(lambda: app.lab(pending), message="подтвердите")
    print("PASS: unconfirmed studio refused")

with desktop(exe) as app:
    key = app.create(230003, 1000)
    before = app.fingerprint(key)
    preview = app.lab(key)
    assert len(preview["heroes"]) == 1000
    result = app.lab(key, dict(source=preview["source"], hero=1000, days=1, action="shock"))
    assert result["summary"]["world"][0]["n"] == 1000
    assert before == app.fingerprint(key)
    print("PASS: 1,000 residents, three branches, one simulated day")

with desktop(exe) as app:
    key = app.create(230004, 5)
    app.call("/api/god", {"targets": [1], "ops": [{"op": "set_cash", "uah": -25}]})
    preview = app.lab(key)
    negative = app.lab(key, dict(source=preview["source"], hero=1, days=7, action="shock"))
    assert [row["hero"] for row in negative["timeline"][0]] == [-2500, -2500]
    app.call("/api/god", {"targets": [1], "ops": [{"op": "kill"}]})
    next_source = app.lab(key)
    assert len(next_source["heroes"]) == 4
    rejected(lambda: app.lab(key, dict(source=next_source["source"], hero=1,
                                       days=1, action="grant")), message="живого")
    print("PASS: zero direct effect on debt, dead hero refused")
