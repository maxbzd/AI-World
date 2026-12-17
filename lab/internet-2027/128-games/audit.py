"""Replay the saved pilot on another copy. Check cash, elapsed slots,
and the failure of three cheap proxies against actual command receipts."""
import json
from pathlib import Path
import tempfile

from owner import Demo, ex, journal, require, start
from serve import cli


def balances(db, author, buyer):
    people = {p["id"]: p for p in ex(db, "stats")["people"]}
    work = next(w for w in people[author]["works"] if w["id"] == 1)
    return [people[author]["cash"], people[buyer]["cash"], work["income_minor"]]


def verify(db, pilot):
    d = Demo(db, *start(db, 12801))
    initial = d.get(None)
    now = initial["now_minute"]
    stored = ex(db, "stats")
    work = next(p for p in stored["people"] if p["id"] == d.owner)["works"][0]
    require(work["published"] <= now and initial["page"] is None)
    out = {"title_before_playable_release": work["title"], "page": initial["page"],
           "initial_digest": stored["digest"], "sales": [], "reviews": []}
    for item in pilot["records"]:
        t = item["minute"]
        if t > now:
            ex(db, "advance", t - now)
            now = t
        q = item["request"].copy()
        q["world_id"] = initial["world_id"]
        kind = q["command"]["kind"]
        actor = q["actor"]
        if kind == "buy":
            before = balances(db, d.owner, actor)
        r = cli(db, d.owner, actor, request=q)
        require(r["accepted"] and r["event_refs"] == [item["seq"]], r)
        require(all(r[k] == v for k, v in item["result"].items()), r)
        if kind == "buy":
            after = balances(db, d.owner, actor)
            again = cli(db, d.owner, actor, request=q)
            require(again["reason"] == "replayed" and again["amount_minor"] == 0)
            require(balances(db, d.owner, actor) == after)
            require([x - y for x, y in zip(after, before)] == [12345, -12345, 12345])
            out["sales"].append({"seq": r["revision"], "buyer": actor, "before": before, "after": after})
        if kind in ("trial", "buy", "play", "repair", "review"):
            p = d.get(None)["page"]
            if kind in ("review", "repair"):
                out["reviews"].append([r["revision"], p["version"], p["reviews"], p["current_reviews"]])
            if kind == "trial":
                require(p["trial"]["active_7d"] == 1 and p["store"]["buyers"] == 0)
            if kind == "buy" and actor == d.player:
                out["bought_before_play"] = p["store"]
                require(p["store"]["active_7d"] == 0 and p["store"]["buyers"] == 2)
            if kind == "play":
                me = next(p for p in ex(db, "stats")["people"] if p["id"] == actor)
                require(me["last"] == t and me["recent"][-1]["minutes"] == 30)
                require(p["store"]["active_7d"] == 1)
            if kind == "repair":
                require(p["reviews"] == {"count": 1, "positive": 0} and p["current_reviews"]["count"] == 0)
    require(len(journal(db)) == len(pilot["records"]))
    require(d.get(None)["page"] == pilot["public"])
    return out


if __name__ == "__main__":
    sample = json.loads(Path(__file__).with_name("owner.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(Path(tmp) / "pilot.db", sample), indent=2, ensure_ascii=False))
