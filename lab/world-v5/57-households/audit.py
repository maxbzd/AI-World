"""Re-read R6. Match promises to receipts independently of the planner's counters."""
from collections import Counter, defaultdict

from engine import DAY, END, Log, activity, calendar, receipt, require
from planner import ADULTS, calendar_for

CHAT = ("asked", "accepted", "declined", "busy", "thanked")
WORK = ("done", "own")


def check_path(task, log, tracked):
    steps = [stage for stage, _, _ in task.steps]
    require(len(steps) == len(set(steps)) and steps, "duplicate or empty history")
    valid = [s for s in steps if s in (*CHAT, *WORK, "intent", "self")]
    require(valid in ([], ["self"], ["self", "own"], ["intent"], ["intent", "asked"],
                      ["intent", "asked", "accepted"], ["intent", "asked", "accepted", "done"],
                      ["intent", "asked", "accepted", "done", "thanked"],
                      ["intent", "asked", "declined"], ["intent", "asked", "busy"]),
            f"invalid transition {steps}")
    last = task.day * DAY
    for stage, at, seq in task.steps:
        require(last <= at < (task.day + 1) * DAY, "stage out of order")
        last = at
        if stage not in (*CHAT, *WORK):
            if seq is not None:
                require(not log.by_seq[seq][1]["actions"][0]["ok"], "invisible success")
            continue
        require(seq in log.by_seq and seq not in tracked, "missing or reused receipt")
        time, event = log.by_seq[seq]
        actor, target = task.owner, task.helper
        if stage in ("accepted", "declined", "busy", "done"):
            actor, target = target, actor
        require(time == at and event["id"] == actor and actor in ADULTS
                and event["intent"] == task.key + "/" + ("work" if stage in WORK else stage),
                "wrong actor, time or task")
        action, = event["actions"]
        require(action["ok"], "rejection misreported as success")
        if stage in WORK:
            require(activity(action) == "chores" and action["minutes"] == 75, "not a chore")
        else:
            require(target in ADULTS and actor != target and activity(action) == "message"
                    and action["primitive"]["to"] == target, "wrong recipient")
        tracked.add(seq)
        last = at + action["minutes"]
    return steps


def duties(seed, ledger, log, per, m):
    expected = {t.key for day in range(60) for t in calendar_for(seed, day)}
    require(set(ledger.book) == expected, "calendar changed")
    m["due"] = len(expected)
    m["withdrawn_invite"] = sum(q["status"] == "cancelled" for q in ledger.meetings.values())
    handled = set()
    pairs = Counter()
    visits = defaultdict(list)
    active = set()
    for t in ledger.book.values():
        stages = check_path(t, log, handled)
        m.update(stages)
        if "asked" in stages:
            for who in [t.helper, t.owner]:
                require((t.day, who) not in active, "multiple roles in one day")
                active.add((t.day, who))
        if "done" in stages:
            visits[t.helper].append(t.day)
            per[t.helper]["help"] += 1
            per[t.owner]["received"] += 1
            pairs[t.helper, t.owner] += 1
            m["for_" + t.kind] += 1
        performed = "done" in stages or "own" in stages
        # At most one native general home session credited on the same calendar day.
        native = t.kind == "home" and (t.day, t.owner) in log.native_chores
        m["potential_double"] += int(native and performed)
        m["native_match"] += int(native and not performed)
        m["completed"] += int(native or performed)
    require(handled == {s for s, (_, e) in log.by_seq.items()
                        if e.get("intent", "").startswith("57/") and e["actions"][0]["ok"]
                        and activity(e["actions"][0]) in ("chores", "message")},
            "unreported duty action")
    m["repeat_pair"] = sum(pairs.values()) - len(pairs)
    m["both_ways"] = sum(1 for i, j in pairs if i < j and pairs[j, i])
    m["peak_week"] = max((sum(d <= t < d + 7 for t in days)
                          for days in visits.values() for d in days), default=0)
    require(m["peak_week"] <= 2, "aid cap exceeded")
    m["unfulfilled"] = m["accepted"] - m["done"]


def check_meeting(event):
    entries = calendar(event["effects"])
    require(len(entries) == 2, "one-sided attendance")
    (a, x), (b, y) = entries
    require(a != b and a == y["other"] and b == x["other"]
            and x["attended"] == y["attended"] and x["failed"] == y["failed"]
            and x["failed"] != x["attended"], "attendance disagreement")
    return (a, b), x["attended"]


def action_stats(e, at, seq, m, per, interests, practice, bookings):
    i = e["id"]
    lab = e["intent"].startswith("57/")
    for action in e["actions"]:
        kind = activity(action)
        minutes = min(action["minutes"], max(0, END - at))
        m["action_minor"] += sum(-f["amount"] for _, f in action["effects"]
                                 if f["type"] == "cash" and f["amount"] < 0)
        if lab:
            m["submitted"] += 1
            m["failed_action"] += not action["ok"]
            m["lab_minutes"] += minutes
            if kind == "message":
                per[i]["chat"] += minutes
        if action["ok"] and at < END:
            primitive = action["primitive"]
            if kind == "chores":
                per[i]["chores"] += minutes
            elif kind in ("walk", "series", "relax", "sleep"):
                per[i]["rest"] += minutes
            elif kind == "practice" and primitive["subject"] == interests.get(i):
                per[i]["hobby"] += minutes
                practice[i].add(at // DAY)
            elif kind == "invite":
                m["invited"] += 1
                record = calendar(action["effects"])[0][1]
                booking = record["booking"]
                if booking:
                    key = booking["when"], frozenset((booking["host"], booking["guest"]))
                    require(key not in bookings, "duplicate booking")
                    bookings[key] = lab, seq
                    m["booked"] += 1
                    m["lab_booked"] += lab
                else:
                    m["invite_declined"] += 1
            elif kind == "date" and {i, primitive["who"]} == {2, 4}:
                m["kin_pair"] += 1
        at += action["minutes"]


def measure(w, ledger, interests):
    observed = Log()
    observed.read(w.db)
    require(w.log.sha.digest() == observed.sha.digest(), "journal changed")
    m = Counter(events=len(observed.by_seq))
    per = defaultdict(Counter)
    bookings, practice = {}, defaultdict(set)
    matched = set()
    for seq, (at, e) in observed.by_seq.items():
        if e["type"] == "action_resolved":
            if e["intent"].startswith("57/"):
                ref, actor, command = w.commands[e["intent"]]
                require(ref == seq and ref not in matched and actor in ADULTS, "command mismatch")
                matched.add(ref)
                if receipt(e, actor, e["intent"], command):
                    minutes = e["actions"][0]["minutes"]
                    m["clash"] += observed.busy(actor, at, minutes, seq)
            action_stats(e, at, seq, m, per, interests, practice, bookings)
        elif e.get("cause") == "Встреча":
            pair, met = check_meeting(e)
            lab, _ = bookings.pop((at, frozenset(pair)))
            if met:
                m["met"] += 1
                m["lab_met"] += lab
                overlaps = sum(observed.busy(i, at, 90, seq) for i in pair)
                m["clash" if lab else "native_meeting_overlap"] += overlaps
                m["clear_met"] += not overlaps
                for i in pair:
                    per[i]["met"] += 1
            else:
                m["missed"] += 1
                m["lab_missed"] += lab
        elif e["type"] in ("child_costs", "living_costs"):
            m[e["type"]] += e["amount_minor"]
        elif e["type"] == "consumption":
            m["consumption"] += sum(cost for _, cost in e["purchases"]) + e["outside_minor"]
    require(len(matched) == len(w.commands), "missing command")
    require(not any(when <= END or lab for (when, _), (lab, _) in bookings.items()),
            "unresolved due meeting")
    m["future"] = len(bookings)
    duties(w.seed, ledger, observed, per, m)
    for i in ADULTS:
        p = per[i]
        p["returns"] = max(0, len(practice[i]) - 1)
        p["load"] = p["chores"] + p["chat"]
        for metric in ("rest", "hobby", "returns", "chores", "chat"):
            m[metric] += p[metric]
    m["max_load"] = max(p["load"] for p in per.values())
    for i in (1, 7):
        m[f"solo{i}"] = int(bool(per[i]["returns"] or per[i]["met"]))
    return m, per
