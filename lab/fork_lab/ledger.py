"""Independent pilot oracle: old /duplicate, /god and /run, then read raw SQLite."""
import json
import sqlite3
import sys
from contextlib import closing
from desktop import desktop

MASK = (1 << 64) - 1


def mix(a, b):
    def final(z):
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
        return z ^ (z >> 31)

    gamma = 0x9E3779B97F4A7C15
    return final(a ^ ((final((b + gamma) & MASK) + gamma) & MASK))


def checksum(data):
    h = 0xCBF29CE484222325
    for byte in data:
        h = ((h ^ byte) * 0x100000001B3) & MASK
    return h


def oracle(path, src, record, result, index):
    income = 0
    digest = 0
    first = None
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        for seq, minute, raw in db.execute("SELECT seq,t,payload FROM events ORDER BY seq"):
            digest = mix(mix(digest, seq), mix(minute, checksum(raw.encode())))
            if seq == src["last"]:
                assert src["log"] == f"{digest:016x}"
            if seq <= src["last"]:
                continue
            event = json.loads(raw)
            first = first or event
            if event["type"] in ("payday", "creator_income") and event["id"] <= 20:
                income += event["amount_minor"]
            if event["type"] == "business_monthly":
                income += sum(n for i, n in event["wages"] if i <= 20)
    assert record["seq"] == seq
    assert record["log"] == f"{digest:016x}", (record, f"{digest:016x}")
    assert income == result["summary"]["world"][index]["income"]
    if index == 1:
        assert first == result["recipe"]["verify"]["event"]


for seed in (230001, 230002):
    # Can use the pre-change executable as the second argument.
    with desktop(sys.argv[1]) as lab, desktop(sys.argv[-1]) as old:
        key = lab.create(seed)
        src = lab.lab(key)["source"]
        old_key = old.create(seed)
        old.call("/app/api/world/close", {})
        before = old.fingerprint(old_key)
        for action in ("grant", "shock"):
            result = lab.lab(key, dict(source=src, hero=1, days=90, action=action))
            evidence = result["recipe"]["verify"]
            ids = []
            for j, tag in enumerate(("a", "b")):
                copy = old.call(f"/app/api/worlds/{old_key}/duplicate", {"reseed": False})["id"]
                ids.append(copy)
                old.call(f"/app/api/worlds/{copy}/open", {})
                if j:
                    op = ({"op": "add_cash", "uah": 5000} if action == "grant"
                          else {"op": "shock", "percent": 25})
                    old.call("/api/god", {"targets": [1], "ops": [op], "note": "Fork Lab"})
                old.call("/api/run", {"days": 90})
                old.call("/app/api/world/close", {})
                oracle(old.db(copy), src, evidence[tag], result, j)
            view = old.call(f"/app/api/compare/{ids[0]}/{ids[1]}")
            assert view["shared"] == 20 and view["split"] == result["from"][:10]
            for j, side in enumerate(("left", "right")):
                assert round(view["rows"][0][side]["cash"] * 100) == result["summary"]["hero"][j]["cash"]
            assert old.fingerprint(old_key) == before
            print("PASS", seed, action, "direct SQLite logs, earnings, actor and original")
