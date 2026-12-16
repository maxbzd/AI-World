"""Read-only after the trial. Credit only the first explicit wish and its receipt."""

import json
from struct import pack, unpack
from datetime import date, timedelta

from reproduce import LAB49  # establish the pinned #49 import path
from measure import evidence, kind


def require(ok, why):
    if not ok:
        raise ValueError(why)


def visible(scene, view):
    expected = {"pay": scene.card["wage"] > 0, "id": 1, "age": 33}
    expected.update({k: val for k, val in scene.card.items() if k != "wage"})
    for k, val in expected.items():
        require(view[k] == val, f"{scene.name}: fixture drift in {k}: {view[k]} != {val}")


def f32(value):
    return unpack("f", pack("f", value))[0]


def same_record(journal, engine):
    """Direct serde f32 decimals vs the #49 bridge's widened JSON Value."""
    if type(journal) is not type(engine):
        return False
    if isinstance(journal, dict):
        return journal.keys() == engine.keys() and all(
            same_record(journal[k], engine[k]) for k in journal)
    if isinstance(journal, list):
        return len(journal) == len(engine) and all(map(same_record, journal, engine))
    if isinstance(journal, float):
        return journal == engine or f32(journal) == engine
    return journal == engine


def stats(base, effects, actor):
    # Replay only tracked stat movements with the same f32 and [0,100] cap.

    result = {key: f32(base[key]) for key in ("energy", "fitness", "mood", "skill")}
    for who, d in effects:
        if who == actor and d["type"] == "stat" and d["stat"] in result:
            name = d["stat"]
            result[name] = min(100, max(0, f32(result[name] + f32(d["d"]))))
    return result


def deltas(actions, actor, base=None):
    mine = [d for a in actions for who, d in a["effects"] if who == actor]
    out = {s: sum(d["d"] for d in mine if d["type"] == "stat" and d["stat"] == s)
           for s in ("fitness", "mood", "energy", "skill")}
    if base is not None:
        before = stats(base, (), actor)
        after = stats(before, (item for a in actions for item in a["effects"]), actor)
        out = {key: after[key] - before[key] for key in before}
    out.update(
        money=sum(d["amount"] for d in mine if d["type"] == "cash"),
        job=any(d["type"] in ("set_job", "employ") and d["wage_minor"] > 0 for d in mine),
        learning=sum(d["record"]["entry"]["change"] for d in mine
                     if d["type"] == "life" and d["record"]["change"] == "session"
                     and d["record"]["entry"]["activity"] in
                     ("book", "course", "practice", "video", "mentor", "conference")),
        messages=[d["to"] for d in mine if d["type"] == "message"],
    )
    return out


def benefit(view, delta):
    needs = [key for key in ("fitness", "mood", "energy")
             if view[key] < 30 and delta[key] > 0]
    if view["skill"] < 25 and (delta["learning"] > 0 or delta["skill"] > 0):
        needs.append("learning")
    # A generated resident can carry the literal profession ID "unemployed".
    # This is a receipt metric only; do not change the #49 intervention gate.
    jobless = not view["job"] or (view["job"] == "unemployed" and not view["pay"])
    if view["cash"] < 800 or (jobless and view["cash"] < 5000):
        if delta["money"] > 0 or delta["job"]:
            needs.append("income")
    return needs


def settle(choice, actions, intent, source, rhythm=()):
    v, code = choice["view"], choice["code"]
    require(source == choice["expected_source"], "decision source mismatch")
    if code in ("decline", "defer"):
        require(not actions and intent is None, "decline started an action")
    elif code != "stock":
        require(intent == "Мой выбор: " + code, "intent mismatch")
        require(len(actions) == 1 and kind(actions[0]) == code, "step mismatch")
        require(code != "work" or v["job"] and v["pay"], "no paid work")
        if code == "message":
            to = actions[0]["primitive"]["to"]
            require(v["contact"] and to > 0 and to != v["id"], "unavailable receiver")
    before = stats(v, rhythm, v["id"])
    d = deltas(actions, v["id"], before)
    minutes = sum(a["minutes"] for a in actions)
    ok = bool(actions) and all(a["ok"] for a in actions) and minutes > 0
    if ok and code == "work":
        require(d["money"] > 0, "extra work without income")
    if ok and code == "message":
        require(d["messages"] == [to], "message not delivered to chosen contact")
    useful = benefit(v, d) if ok else []
    first = kind(actions[0]) if actions and actions[0]["ok"] else None
    if first == "leisure" and actions[0]["primitive"].get("activity") == "sleep":
        first = "sleep"
    return dict(source=source, attempt=intent is not None, executed=ok,
                changed=ok and any(d.values()), benefit=useful, first=first,
                minutes=minutes, delta=d, notes=[a["note"] for a in actions])


def card(scene, rows, out, choice):
    receipts = [(n, json.loads(s)) for n, _, k, _, s in rows if k == "action_resolved"]
    require(len(receipts) == int(out["intent"] is not None), "card receipt count")
    if receipts:
        a = receipts[0][1]
        require(a["id"] == 1 and a["intent"] == out["intent"] and same_record(a["actions"], out["actions"]),
                "card journal differs from engine")
    else:
        require(not out["actions"] and out["before"] == out["after"], "unbilled change")
    row = settle(choice, out["actions"], out["intent"], out["source"])
    if choice["code"] != "stock":
        for s in ("energy", "fitness", "mood", "skill"):
            require(abs(out["after"][s] - out["before"][s] - row["delta"][s]) < 0.0001,
                    "receipt diverged from " + s)
    result = evidence(scene, out, choice["code"])
    require(not result["unknown"], "reference outside the scene")
    # #49 evidence also checks cash, minutes, ability to act, fitness and recovery.
    ok = result["passed"]
    if scene.motive == "learning":
        ok = ok and (row["delta"]["learning"] > 0 or row["delta"]["skill"] > 0)
    if scene.motive == "correspondence":
        ok = ok and row["delta"]["messages"] == [2]
    if scene.motive == "company":
        ok = ok and out["after"]["mood"] > out["before"]["mood"]
    return dict(row, label=result["label"], passed=ok, event=receipts[0][0] if receipts else None)


def weekly(rows, choices):
    """Join by person + date and verify ordered receipts; ignore optional routines."""
    def key(c):
        return c["view"]["id"], c["view"]["date"]

    requests = {key(c): c for c in choices}
    require(len(requests) == len(choices), "duplicate request")
    result = []
    for i, (seq, minute, category, actor, payload) in enumerate(rows):
        if category != "reflected":
            continue
        e = json.loads(payload)
        if e["reason"] != "weekly":
            continue
        when = (date(2019, 1, 1) + timedelta(minutes=minute)).isoformat()
        c = requests.pop((actor, when), None)
        if c is None:
            require(not (e.get("source") or "").startswith("lab49-"), "orphan choice")
            continue  # background / minors have no port
        require(e["id"] == actor, "reflection actor mismatch")
        intent = e["intents"][0] if e["intents"] else None
        actions, event = [], None
        if intent is not None:
            require(i + 1 < len(rows), "missing receipt")
            event, at, k, who, raw = rows[i + 1]
            a = json.loads(raw)
            require((k, who, at, a["type"], a["id"], a["intent"]) ==
                    ("action_resolved", actor, minute, "action_resolved", actor, intent),
                    "wrong receipt")
            actions = a["actions"]
        rhythm = ()
        if i and tuple(rows[i - 1][1:4]) == (minute, "effects", actor):
            previous = json.loads(rows[i - 1][-1])
            if previous.get("cause") == "Ритм недели":
                rhythm = previous["effects"]
        row = settle(c, actions, intent, e["source"], rhythm)
        result.append(dict(c, **row, reflect=seq, event=event, week=minute // 10080))
    require(not requests, "missing reflection")
    return result
