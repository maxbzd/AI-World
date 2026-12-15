"""Outcomes from the journal, not from model text."""

import json
import math
from collections import defaultdict
from statistics import mean

from policy import PAUSES


def kind(a):
    p = a["primitive"]
    k = p["kind"]
    if k == "apply":
        return "search"
    if k == "leisure" and p["activity"] in {
        "book",
        "course",
        "video",
        "practice",
        "mentor",
        "conference",
    }:
        return "study"
    if k == "spend_time":
        act = p["activity"]
        return {"relax": "rest", "work_extra": "work", "job_search": "search"}.get(act, act)
    return k


def evidence(case, record, code):
    actions = record["actions"]
    before, after = record["before"], record["after"]
    delta = after["cash"] - before["cash"]
    if delta != sum(
        amount["amount"]
        for a in actions
        for who, amount in a["effects"]
        if who == 1 and amount.get("type") == "cash"
    ):
        raise ValueError("receipt and cash differ")
    names = [kind(a) for a in actions]
    if not names:
        names = [code if code in PAUSES else "invalid"]

    # An optional reminder isn't a second competing activity. Its cost and
    # success are still included below. The stock planner attaches these.
    # A gym membership can be part of a real training session. Never credit
    # the purchase on its own, or if any component failed.
    def incidental(i, n):
        return n == "plan" or (
            n == "buy"
            and "exercise" in names
            and actions[i]["primitive"].get("category") == "gym_membership_month"
        )

    label = "+".join(n for i, n in enumerate(names) if not incidental(i, n)) or "plan"
    minutes = sum(a["minutes"] for a in actions)
    attempted = bool(actions) or record.get("intent") is not None
    executable = bool(actions) and all(a["ok"] for a in actions)
    facts = [a["primitive"] for a in actions]
    # Special check for this two-person fixture. Stock can use wider world
    # knowledge; audit resident references, not arbitrary truth of prose.
    recipients = []
    for p in facts:
        for key in ("who", "to", "with", "person", "victim"):
            value = p.get(key)
            if isinstance(value, int) and value > 0:
                recipients.append(value)
        recipients.extend(p.get("guests", []))
    unknown = not set(recipients).issubset({2} if case.card["contact"] else set())
    valid = (executable and minutes > 0) or (not attempted and code in PAUSES)
    ok = valid and not unknown and label in case.accepts and minutes <= case.limit
    if "meet" in names and any("did not turn up" in a["note"] for a in actions):
        ok = False
    if case.reserve and delta < 0:
        ok = False
    if "work" in names and delta <= 0:
        ok = False
    if "exercise" in names and after["fitness"] <= before["fitness"]:
        ok = False
    if label in {"rest", "sleep"} and after["energy"] <= before["energy"]:
        ok = False
    return dict(
        label=label,
        attempted=attempted,
        executed=executable,
        passed=ok,
        unknown=unknown,
        minutes=minutes,
        cents=delta,
        notes=[a["note"] for a in actions],
    )


def weekly(rows):
    """First wish only, never count an implicit free-time routine as the wish."""
    output = []
    for i, (_, t, kind_, _, body) in enumerate(rows):
        if kind_ != "reflected":
            continue
        e = json.loads(body)
        if e["reason"] != "weekly":
            continue
        if e["intents"]:
            action = json.loads(rows[i + 1][-1])
            if (action["type"], action["id"], action["intent"]) != (
                "action_resolved",
                e["id"],
                e["intents"][0],
            ):
                raise ValueError("first wish has no matching receipt")
            labels = [kind(a) for a in action["actions"] if a["ok"]]
            # Distinguish executed from failed even in a compound first wish.
            first = "+".join(labels) or "failed"
        else:
            first = "idle"
        output.append([t // 10080, e["id"], first])
    return output


def variety(traces):
    # Per world: mean distinct fraction by person and by week. Singletons
    # carry no within-person/within-week evidence. No novelty bonus in rubric.
    def grouped(index):
        groups = defaultdict(list)
        for row in traces:
            groups[row[index]].append(row[2])
        rates = [len(set(g)) / len(g) for g in groups.values() if len(g) > 1]
        return mean(rates) if rates else None

    return [grouped(1), grouped(0)]


def quant(values):
    vals = sorted(values)
    return [round(vals[math.ceil(q * len(vals)) - 1], 6) for q in (0.5, 0.95)] if vals else None


def summary(data):
    out = {}
    modes = sorted({r["mode"] for r in data})
    for mode in modes:
        subset = [r for r in data if r["mode"] == mode]
        cards = [r for r in subset if "card" in r]
        worlds = [r for r in subset if "weekly" in r]
        single = [r for r in cards if not r["name"].startswith("P")]
        pairs = [r for r in cards if r["name"].startswith("P")]
        pair_ok = sum(
            a["passed"] and b["passed"] and a["label"] != b["label"]
            for a, b in zip(pairs[::2], pairs[1::2])
        )

        def costs(rows):
            d = [x for r in rows for x in r["choices"]]
            calls = [x for x in d if "input" in x]
            return dict(
                calls=len(calls),
                tokens=[sum(x[k] for x in calls) for k in ("input", "output")],
                inference_s=quant([x["seconds"] for x in calls]),
                veto=sum(x.get("veto", False) for x in calls),
                unparsed=sum(x["proposed"] == "invalid" for x in calls),
                blocked=sum(x["outside"] for x in calls),
            )

        out[mode] = dict(
            single=sum(r["passed"] for r in single),
            pairs=pair_ok,
            pair_sides=sum(r["passed"] for r in pairs),
            active=sum(r["attempted"] for r in cards),
            executed=sum(r["executed"] for r in cards),
            unknown=sum(r["unknown"] for r in cards),
            abstained=sum(r["label"] in PAUSES for r in cards),
            appropriate_pause=sum(r["label"] in PAUSES and r["passed"] for r in cards),
            card_s=quant([r["elapsed"] for r in cards]),
            card_cost=costs(cards),
            world_s=quant([r["seconds"] for r in worlds]),
            world_cost=costs(worlds),
            per_100_day=round(100 * costs(worlds)["calls"] / sum(r["days"] * 8 for r in worlds), 4)
            if worlds
            else None,
            world_ok=sum(r["ok"] for r in worlds),
            world_refused=sum(r["refused"] for r in worlds),
            variety=[
                round(mean(vals), 5) if vals else None
                for i in [0, 1]
                for vals in [
                    [variety(r["weekly"])[i] for r in worlds if variety(r["weekly"])[i] is not None]
                ]
            ],
            weekly=sum(len(r["weekly"]) for r in worlds),
        )
    return out
