"""Replay the ordered, successful actions of 16 unassisted desktop worlds.

No grants, launch clicks, forced projects, text model or microphone. Count applications
by non-authors and actual transfers, not inferred intent or adoption from a headline.
"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab" / "fork_lab"))
from desktop import desktop


def inspect(rows):
    drafted, worked, published, used = set(), set(), {}, set()
    paid = 0
    for seq, payload in rows:
        event = json.loads(payload)
        who = event["id"]
        for action in event["actions"]:
            p = action["primitive"]
            if p["kind"] != "initiative" or not action["ok"]:
                continue
            op = p["action"]["op"]
            effects = action["effects"]
            record, = [d["record"] for _, d in effects if d["type"] == "initiative"]
            if op != "adopt":
                save = record["Save"]
                c = save["card"]
                idea = c["id"]
                if op == "propose":
                    assert idea not in drafted and c["owner"] == who, seq
                    drafted.add(idea)
                if op == "work":
                    assert idea in drafted and save["step"]["who"] == who, seq
                    worked.add(idea)
                if op == "publish":
                    assert idea in worked and idea not in published, seq
                    assert c["stage"] == "published" and c["attempts"] >= 3, seq
                    published[idea] = c
                continue
            idea = record["Use"]["id"]
            c = published[idea]
            authors = {c["owner"], c["partner"]} - {None}
            assert who not in authors and (idea, who) not in used, seq
            used.add((idea, who))
            price = c["fee_uah"] * 100
            cash = [(r, d["amount"]) for r, d in effects if d["type"] == "cash"]
            expected = []
            if price:
                expected = [(who, -price)] + [(r, price // len(authors)) for r in authors]
                paid += 1
            assert Counter(cash) == Counter(expected) and sum(n for _, n in cash) == 0, seq
            assert action["minutes"] == 60, seq
    return {"published": len(published), "used": len(used), "paid": paid}


def run(exe, start):
    counts = []
    with desktop(exe) as app:
        for seed in range(start, start + 16):
            key = app.create(seed, 16)
            app.call("/api/run", {"days": 364})
            state = app.call("/api/world")
            assert state["now_minutes"] == 364 * 1440
            app.call("/app/api/world/close", {})
            with closing(sqlite3.connect(app.db(key).as_uri() + "?mode=ro", uri=True)) as db:
                counts.append(inspect(db.execute(
                    "select seq,payload from events where kind='action_resolved' order by seq")))
            print(seed, state["digest"], counts[-1], flush=True)
    for name in ("published", "used", "paid"):
        values = [w[name] for w in counts]
        print(name, sum(n > 0 for n in values), "/", len(counts),
              "worlds; total, min, max:", sum(values), min(values), max(values))


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 32616)
