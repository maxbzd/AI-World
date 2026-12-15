"""Held-out paired worlds. No direct writes to game databases (except the damaged copy)."""
from contextlib import closing
import json
import sqlite3
from urllib.error import HTTPError

from editor import edit, modern
from desktop import check, hash_of, studio
from evidence import (activity, compare, delta, exact_edit, observe, payroll,
                      unique_payments, SKIP)

NEW_WAGE = 1234567
CATALOG = "software_developer"


def simulate(app, source, initial, arm, record, seed):
    key = app.clone(source)
    app.open(key)
    start = observe(app, key)
    check(initial == start, "copy differs from original state")
    if arm in ("B", "C", "sham"):
        job = CATALOG if arm == "C" else start["job"]
        wage = NEW_WAGE if arm == "B" else start["wage"]
        start = edit(app, key, start, job, wage)
    measures = {"edit": delta(initial, start), "days": {}}
    if arm == "B":
        record.verdict(f"{seed}.salary_only", exact_edit(initial, start, NEW_WAGE),
                       changed=sorted(measures["edit"]))
    if arm == "C":
        record.verdict(f"{seed}.switch_job", start["job"] == CATALOG
                       and start["occupation"] is None and not start["firms"]
                       and not (set(measures["edit"]) - {
                           "job", "occupation", "since", "events", "digest", "log"}))
    for day, duration in [(1, 1), (7, 6), (30, 23)]:
        with record.step(f"{seed}.{arm}.day{day}"):
            reply = app.call("/api/run", {"days": duration})
            s = observe(app, key)
            check(reply["to"] == app.world()["date"] and s["time"] == 1440 * day, "wrong clock")
            measures["days"][day] = {k: s[k] for k in
                                     ("events", "digest", "cash", "earned", "wage", "job", "occupation",
                                      "firms", "ties", "family", "partner")}
            if day == 7 and arm != 'AA':
                app.close()
                app.open(key)
                check(s == observe(app, key), "lost progress at week boundary")
    rows = app.events(key)
    actions = activity(rows, 1)
    pay = payroll(rows, 1)
    check(unique_payments(pay), "duplicate payroll at same timestamp")
    measures.update(pay=pay, count=len(actions), log=hash_of(rows), actions=hash_of(actions),
                    minutes=sum(x[3] for x in actions), successful=sum(x[2] for x in actions))
    record.verdict(f"{seed}.{arm}.autonomous", bool(actions)
                   and any(x[2] and x[3] > 0 for x in actions)
                   and any(r[2] == "reflected" and r[3] == 1 for r in rows)
                   and not any(r[2] == "god" for r in rows[start["events"]:]),
                   actions=len(actions))
    app.close()
    return measures, actions, rows


def first_sequence(a, b):
    for i, (x, y) in enumerate(zip(a, b), 1):
        if x != y:
            return i
    return min(len(a), len(b)) + 1 if len(a) != len(b) else None


def pairs(app, seed, record):
    with record.step(f"{seed}.studio"):
        source = studio(app, seed)
        initial = observe(app, source)
        d = app.resident(1)
        record.results['wire'] = 'revision' if modern(app) else 'set_job'
        check(initial["partner"] == 2 and any(
            (d["family"][role] or {}).get("id") == 3 for role in ("mother", "father")),
            "fixture has no relatives")
        check(initial["wage"] == 1111111 and initial["occupation"] == {
            "field": "service", "schedule": "part_time"}, "free profession not created")
        app.close()
    result = {"seed": seed, "initial": initial, "arms": {}, "contrasts": {}}
    record.results["worlds"].append(result)
    traces, logs = {}, {}
    for arm in ("A", "AA", "B", "C", "sham"):
        with record.step(f"{seed}.{arm}.complete"):
            result["arms"][arm], traces[arm], logs[arm] = simulate(
                app, source, initial, arm, record, seed)
    record.verdict(f"{seed}.AA", logs["A"] == logs["AA"] and
                   result["arms"]["A"] == result["arms"]["AA"],
                   first_unequal_seq=first_sequence(logs["A"], logs["AA"]),
                   lengths=[len(logs["A"]), len(logs["AA"])])
    for left, right in [("A", "B"), ("A", "C"), ("A", "sham"), ("sham", "B"), ("sham", "C")]:
        a, b = (result["arms"][x] for x in [left, right])
        result["contrasts"][left + ":" + right] = {
            "first_action_difference": compare(traces[left], traces[right]),
            "cash_delta": b["days"][30]["cash"] - a["days"][30]["cash"],
            "earned_delta": b["days"][30]["earned"] - a["days"][30]["earned"],
            "minutes_delta": b["minutes"] - a["minutes"],
        }
    # Positive income sensitivity at a common first pay point. Do not
    # attribute unpaired later actions or changes of employer to the edit.
    a, b = (result["arms"][arm]["pay"] for arm in ("A", "B"))
    if a and b and a[0][1:3] == b[0][1:3] and a[0][2] == "outside":
        record.verdict(f"{seed}.pay_response", 0 < a[0][-1] < b[0][-1],
                       before=a[0][-1], after=b[0][-1])
    else:
        record.missing(f"{seed}.pay_response", "no common first payday", SKIP)
    with record.step(f"{seed}.restore"):
        app.open(source)
        check(observe(app, source) == initial, "returned to a different source")
        app.close()


def one_cent(app, source, original):
    key = app.clone(source)
    seq, raw = app.query(key,
        "SELECT seq,payload FROM events WHERE kind='born' AND subject=1")[0]
    event = json.loads(raw)
    check(event["id"] == 1 and event["wage_minor"] == original["wage"] == 1111111,
          "incorrect test input")
    event["wage_minor"] += 1
    with closing(sqlite3.connect(app.db(key))) as db:
        check(db.execute("UPDATE events SET payload=? WHERE seq=?",
                         (json.dumps(event), seq)).rowcount == 1, "no mutation")
        db.commit()
    try:
        app.open(key)
    except HTTPError as err:
        check(err.code in (400, 409), "unrelated restore error")
        result = {"changed_seq": seq, "rejected": err.code}
    else:
        changed = observe(app, key)
        app.close()
        diff = delta(original, changed)
        check(diff.get("wage") == [1111111, 1111112] and "log" in diff,
              "failed to detect a changed cent in the replay")
        result = {"changed_seq": seq, "detected": diff}
    app.open(source)
    check(observe(app, source) == original, "negative control damaged source")
    app.close()
    return result


def damaged(app, record, source):
    key = app.clone(source)
    before = app.events(source)
    with closing(sqlite3.connect(app.db(key))) as db:
        check(db.execute("DELETE FROM events WHERE seq=2").rowcount == 1, "fault injection")
        db.commit()
    damaged_rows = app.events(key)
    try:
        app.open(key)
    except HTTPError as err:
        check(err.code in (400, 409), "corruption not reported")
    else:
        app.close()
        raise AssertionError("accepted a gap in the journal")
    check(before == app.events(source) and damaged_rows == app.events(key), "silently modified file")
    record.results["negative_control"] = {"removed_seq": 2, "correctly_rejected": True}


def first_hire(app, seed):
    # Use the game's own hiring process, not a crafted employee row.
    key = studio(app, seed, firm=True)
    for week in range(1, 5):
        app.call("/api/run", {"days": 7})
        hires = [r for r in app.world()["residents"] if r["alive"] and r["employer"]]
        if hires:
            break
    app.close()
    employee = next((r for r in hires if r["occupation"]), hires[0]) if hires else None
    return key, week, employee["id"] if employee else None


def employment(app, record, seed):
    key, week, hero = first_hire(app, seed)
    if hero is None:
        record.missing("salary.employee", "no employee after 28 days", SKIP)
        return
    copy = app.clone(key)
    app.open(copy)
    before = observe(app, copy, hero)
    if not before["occupation"]:
        record.missing("salary.combined", "no employee with field + schedule in hiring fixture", SKIP)
    expected = before["wage"] + 33333
    after = edit(app, copy, before, before["job"], expected)
    record.verdict("salary.employee", exact_edit(before, after, expected), hero=hero, week=week,
                   diff=delta(before, after), initial_firms=before["firms"])
    app.close()
    app.open(copy)
    check(after == observe(app, copy, hero), "employment changed on restart")
    app.close()
    for label, k in (("employee-control", key), ("employee-edited", copy)):
        with record.step(label) as evidence:
            app.open(k)
            app.call("/api/run", {"days": 30})
            final = observe(app, k, hero)
            pay = [row for row in payroll(app.events(k), hero) if row[0] > before["events"]]
            evidence.update(pay=pay, final_firms=final["firms"], cash=final["cash"])
            check(unique_payments(pay), "duplicate wages")
            if not pay:
                record.missing(label + ".payment", "no payroll for selected worker", SKIP)
            app.close()
