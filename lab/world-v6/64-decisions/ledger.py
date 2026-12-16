"""Read-only after the trial. Credit only the first explicit wish and its receipt."""

import json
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


def deltas(actions, actor):
    mine = [d for a in actions for who, d in a["effects"] if who == actor]
    out = {s: sum(d["d"] for d in mine if d["type"] == "stat" and d["stat"] == s)
           for s in ("fitness", "mood", "energy", "skill")}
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
    if view["cash"] < 800 or (not view["job"] and view["cash"] < 5000):
        if delta["money"] > 0 or delta["job"]:
            needs.append("income")
    return needs


def settle(choice, actions, intent, source):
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
    d = deltas(actions, v["id"])
    minutes = sum(a["minutes"] for a in actions)
    ok = bool(actions) and all(a["ok"] for a in actions) and minutes > 0
    if ok and code == "work":
        require(d["money"] > 0, "extra work without income")
    if ok and code == "message":
        require(d["messages"] == [to], "message not delivered to chosen contact")
    useful = benefit(v, d) if ok else []
    return dict(source=source, attempt=intent is not None, executed=ok,
                changed=ok and any(a["effects"] for a in actions), benefit=useful,
                first=kind(actions[0]) if actions and actions[0]["ok"] else None,
                minutes=minutes, delta=d, notes=[a["note"] for a in actions])


def card(scene, rows, out, choice):
    receipts = [(n, json.loads(s)) for n, _, k, _, s in rows if k == "action_resolved"]
    require(len(receipts) == int(out["intent"] is not None), "card receipt count")
    if receipts:
        a = receipts[0][1]
        require(a["id"] == 1 and a["intent"] == out["intent"] and a["actions"] == out["actions"],
                "card journal differs from engine")
    else:
        require(not out["actions"] and out["before"] == out["after"], "unbilled change")
    row = settle(choice, out["actions"], out["intent"], out["source"])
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
        row = settle(c, actions, intent, e["source"])
        result.append(dict(c, **row, reflect=seq, event=event, week=minute // 10080))
    require(not requests, "missing reflection")
    return result
