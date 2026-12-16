"""Independent reader: no Rust ledger, future text search or private conversation output."""
from collections import Counter
import hashlib
import json
import sqlite3

DAY = 1440
ANSWERS = {"yes": "буду", "later": "давай на два дня позже", "no": "отказываюсь"}


def calendars(effects):
    return {person: d["record"] for person, d in effects
            if d["type"] == "life" and d["record"]["change"] == "calendar"}


def audit(db):
    c = Counter()
    digest = hashlib.sha256()
    serial = Counter()
    active, appointments, reflections = {}, {}, {}
    traces, active_turn = {}, {}
    covered, agreed = set(), set()
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        end = int(conn.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        rows = conn.execute("SELECT seq,t,payload FROM events ORDER BY seq")
        for seq, at, payload in rows:
            c["events"] += 1
            assert seq == c["events"]
            digest.update(f"{seq}:{at}:{payload}\n".encode())
            event = json.loads(payload)
            actor = event.get("id")
            if event["type"] == "reflected":
                reflections[actor] = (seq, at)
            if event["type"] == "effects" and event["cause"] == "Встреча":
                pair = calendars(event["effects"])
                guest = pair[actor]["other"]
                assert set(pair) == {actor, guest} and pair[guest]["other"] == actor
                due, who, trace = appointments.pop(actor)
                assert who == guest and at >= due
                assert pair[guest]["attended"] == pair[actor]["attended"]
                assert all(p["booking"] is None and p["failed"] != p["attended"] for p in pair.values())
                result = "met" if pair[actor]["attended"] else "missed"
                c[result] += 1
                c["late_meeting"] += int(at > due)
                if trace:
                    c["linked_" + result] += 1
                    trace.append([result, seq, actor, at])
            for a in event.get("actions", []):
                p, effects = a["primitive"], a["effects"]
                messages = [(s, d["to"], d["text"]) for s, d in effects if d["type"] == "message"]
                cal = calendars(effects)
                tag = a.get("promise")
                step = tag and tag["kind"]
                instant = p["kind"] == "leisure" and p["activity"] == "invite"
                c["attempts"] += int(instant or step == "invite")
                if not a["ok"]:
                    if tag:
                        c["blocked_" + step] += 1
                        c["similarity_blocks"] += int("same" in a["note"])
                        assert not messages and not cal
                    continue
                c["messages"] += len(messages)
                c["tagged_text"] += sum(t.startswith("Встреча ") and ": " in t for _, _, t in messages)
                if p["kind"] == "plan":
                    serial[actor] += 1
                    c["plans"] += 1
                    c["addressed"] += int(p["to"] is not None)
                    c["addressed_delivery"] += sum(actor == sender and p["to"] == to
                                                   for sender, to, _ in messages)
                    c["study"] += int(p["goal"] == "Вернуться к занятиям")
                elif p["kind"] == "review":
                    c["closed" if p["next"] is None else "changed"] += 1
                trace = None
                if instant:
                    h, g = actor, p["who"]
                    assert [(s, r) for s, r, _ in messages] == [(h, g), (g, h)]
                    c["instant"] += 1
                    if cal[h]["booking"]:
                        c["instant_book"] += 1
                        c["instant_later"] += int(cal[h]["booking"]["when"] // DAY - at // DAY == 4)
                    else:
                        c["instant_no"] += 1
                elif tag:
                    h, g, plan, version, when = (tag[k] for k in ("host", "guest", "plan", "version", "when"))
                    root = (h, plan)
                    assert h != g and when % DAY == 18 * 60
                    c[step] += 1
                    if step == "invite":
                        assert actor == h and p["kind"] == "plan" and p["to"] == g
                        assert root not in traces and plan == serial[h] and version == 0
                        traces[root] = []
                    else:
                        old = active[root]
                        assert g == old["guest"] and actor in (g, h) and at >= old["sent"]
                        assert (version, when) == (old["version"] + int(step == "renew"),
                                                   old["when"] + (2 * DAY if step == "renew" else 0))
                        assert reflections[actor][1] == at
                        active_turn[actor] = (reflections[actor][0], g if actor == h else h)
                    trace = traces[root]
                    if step != "invite":
                        trace.append(["wake", reflections[actor][0], actor, at])
                    trace.append([step, seq, actor, at, version, when])
                    if step in ("invite", "renew"):
                        if step == "renew":
                            assert old["answer"] == "later" and actor == h and p["id"] == plan
                            assert p["kind"] == "review" and at < old["when"]
                        assert len(messages) == 1 and messages[0][:2] == (h, g)
                        assert p["next"] == f"Встреча {plan}.{version}" and p["next"] in messages[0][2]
                        assert at // DAY + p["days"] == when // DAY
                        active[root] = dict(version=version, guest=g, when=when, sent=at, seq=seq,
                                            deadline=at + p["days"] * DAY, answer=None)
                    elif step in ANSWERS:
                        assert old["answer"] is None and actor == g
                        assert old["seq"] < reflections[actor][0] < seq
                        assert p["kind"] == "message" and p["to"] == h
                        assert messages == [(g, h, f"Встреча {plan}.{version}: {ANSWERS[step]}")]
                        c["late_answer"] += int(at >= min(when, old["deadline"]))
                        assert at < min(when, old["deadline"])
                        old["answer"] = step
                        covered.add(root)
                        if step == "yes":
                            assert root not in agreed and cal[h]["booking"]["when"] == when
                            agreed.add(root)
                    else:
                        assert actor == h and p["kind"] == "review" and p["id"] == plan and p["next"] is None
                        assert step == {None: "expire", "yes": "confirm", "no": "respect", "later": "cancel"}[old["answer"]]
                        c["late_review"] += int(at > old["deadline"])
                        if step == "expire":
                            assert at >= min(when, old["deadline"])
                        active.pop(root)
                    if step != "yes":
                        assert not cal
                else:
                    assert not cal
                    if p["kind"] == "review":
                        assert (actor, p["id"]) not in active
                    if p["kind"] == "message" and actor in active_turn:
                        if active_turn[actor] == (reflections[actor][0], p["to"]):
                            c["extra_message_same_turn"] += 1
                if cal:
                    assert set(cal) == {h, g} and cal[g]["other"] == h and cal[h]["other"] == g
                    booking = cal[h]["booking"]
                    assert cal[g]["booking"] == booking
                    if booking:
                        assert (booking["host"], booking["guest"]) == (h, g)
                        assert all(not ({h, g} & {host, guest}) for host, (_, guest, _) in appointments.items())
                        appointments[h] = (booking["when"], g, trace)
                        c["booked"] += 1
                        if booking["when"] <= end:
                            c["due"] += 1
                            c["linked_due"] += int(bool(tag))
                        else:
                            c["future"] += 1
    c["covered"] = len(covered)
    c["agreed"] = len(agreed)
    c["pending"] = len(active)
    c["pending_unanswered"] = sum(v["answer"] is None for v in active.values())
    c["overdue_unanswered"] = sum(v["answer"] is None and min(v["deadline"], v["when"]) <= end
                                  for v in active.values())
    assert c["met"] + c["missed"] == c["due"] and len(appointments) == c["future"]
    assert c["linked_met"] + c["linked_missed"] == c["linked_due"]
    assert c["attempts"] == c["instant"] + c["invite"] + c["blocked_invite"]
    assert c["invite"] == c["pending"] + sum(c[k] for k in ("respect", "expire", "cancel", "confirm"))
    assert c["yes"] == c["agreed"] and c["booked"] == c["agreed"] + c["instant_book"]
    return c, digest.hexdigest(), {f"{h}.{i}": t for (h, i), t in traces.items()}
