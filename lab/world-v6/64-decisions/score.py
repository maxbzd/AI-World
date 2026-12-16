"""Evidence tables, computed from complete trials rather than model prose."""

import argparse
import json
from collections import Counter
from pathlib import Path

from ledger import require
from measure import quant


def panel(data):
    from bench import arms, digest, series, stable
    require(data["outcome"] == digest(stable([data["trials"], data["calls"]])), "bad result hash")
    rules = data["meta"]["source"] == "control"
    expected = set()
    for slot, seed, scene, days in series(data["meta"]["split"]):
        for arm in arms(scene, rules):
            expected.add((seed, scene.name if scene else None, days, arm))
    calls = []
    for t in data["trials"]:
        key = (t["seed"], t.get("name"), t.get("days", 0), t["arm"])
        require(key in expected, "unknown/duplicate trial")
        expected.remove(key)
        if "name" in t:
            require(len(t["choices"]) == 1, "bad card")
            if t["arm"] == "G":
                calls.append(t["motive"]["call"])
        for c in t["choices"]:
            require(("call" in c) == (c["gate"] and t["arm"][0] in "GUK"), "gate drift")
            if "call" in c:
                calls.append(c["call"])
                require(c["gate"] and t["arm"][0] in "GUK", "call outside gate")
                require(c["accepted"] == (c["by"] == t["arm"][0]), "false author")
            else:
                require(not c["accepted"] and c["by"] in ("rule", "stock"), "missing call")
    require(not expected, "incomplete panel")
    require(calls == list(range(len(data["calls"]))), "call log out of order")


def cost(answers):
    return dict(calls=len(answers), tokens=[sum(x[k] for x in answers) for k in ("input", "output")],
                truncated=sum(not x["complete"] for x in answers),
                inference_s=quant([x["seconds"] for x in answers]),
                inference_total_s=round(sum(x["seconds"] for x in answers), 4))


def funnel(choices, calls):
    attempts = [c for c in choices if "call" in c]
    accepted = [c for c in attempts if c["accepted"]]
    return dict(cost([calls[c["call"]] for c in attempts]),
                parsed=sum(c["parsed"] for c in attempts), accepted=len(accepted),
                share=round(len(accepted) / len(attempts), 4) if attempts else None,
                declines=sum(c["code"] == "decline" for c in accepted),
                attempted=sum(c["attempt"] for c in accepted),
                executed=sum(c["executed"] for c in accepted),
                effects=sum(c["changed"] for c in accepted),
                useful=sum(bool(c["benefit"]) for c in accepted),
                fallback_useful=sum(bool(c["benefit"]) for c in attempts if not c["accepted"]),
                authors=dict(Counter(c["by"] for c in choices)))


def paired(results, include_backup):
    def ok(c):
        return c["passed"] and (include_backup or "call" not in c or c["accepted"])

    singles = [c for name, c in results.items() if not name.startswith("P")]
    lefts = [name for name in results if name.startswith("P") and name.endswith("a")]
    pairs = [(results[key], results[key[:-1] + "b"]) for key in lefts]
    return dict(single=sum(map(ok, singles)), total=sum(map(ok, results.values())),
                pairs=sum(ok(a) and ok(b) and a["label"] != b["label"] for a, b in pairs),
                declines=sum(c["label"] == "decline" and ok(c) for c in results.values()))


def cards(trials, calls):
    def by_arm(arm):
        return {t["name"]: t["choices"][0] for t in trials if t["arm"] == arm}

    stats = {}
    for arm in sorted({t["arm"] for t in trials}):
        rows = by_arm(arm)
        choices = list(rows.values())
        stat = dict(funnel(choices, calls), n=len(rows), direct=paired(rows, False),
                    with_backup=paired(rows, True))
        if arm[0] in "UK":
            stat.update(first_position=sum(c["proposed"] == c["order"][0] for c in choices),
                        pruned=sum(len(c["legal"]) < 9 for c in choices))
            if len(arm) == 1:
                other = by_arm(arm + "-")
                stat["flips"] = sum(c["proposed"] != other[k]["proposed"] for k, c in rows.items())
        elif arm == "G":
            opts = [(t["accepts"], set(t["choices"][0]["options"]) &
                     set(t["choices"][0]["legal"])) for t in trials if t["arm"] == arm]
            stat.update(two_legal=sum(len(names) == 2 for _, names in opts),
                        includes_target=sum(bool(names & set(target)) for target, names in opts))
        stats[arm] = stat
    motives = [t for t in trials if "motive" in t]
    if motives:
        stats["motive"] = dict(cost([calls[t["motive"]["call"]] for t in motives]),
                               correct=sum(t["motive"]["prediction"] == t["target"] for t in motives),
                               labels=dict(Counter(t["motive"]["prediction"] or "unparsed" for t in motives)))
    return stats


def repeated(trial):
    previous = {}
    repeat = 0
    for c in trial["choices"]:
        who, week = c["view"]["id"], c["week"]
        if c["first"] == "sleep" and previous.get(who) == week - 1:
            repeat += 1
        previous[who] = week if c["first"] == "sleep" else None
    return repeat


def weeks(trials, calls, replay):
    stats = {}
    for arm in sorted({t["arm"] for t in trials}):
        group = [t for t in trials if t["arm"] == arm]
        choices = [c for t in group for c in t["choices"]]
        gated = [c for c in choices if c["gate"]]
        per_world = [sum(bool(c["benefit"]) for c in t["choices"] if c["gate"]) for t in group]
        count = len(group) * 8
        row = dict(funnel(gated, calls), n=len(choices), gate=len(gated),
                   useful_by_world=per_world, applied_useful=sum(per_world),
                   all_useful=sum(bool(c["benefit"]) for c in choices),
                   applied_100=round(100 * sum(per_world) / count, 4),
                   sleeps=sum(c["first"] == "sleep" for c in choices),
                   repeats=sum(repeated(t) for t in group),
                   all_ok=sum(t["ok"] for t in group), all_refused=sum(t["refused"] for t in group))
        row.update(direct_model_100=round(100 * row["useful"] / count, 4),
                   calls_100=round(100 * row["calls"] / count, 4))
        if not replay:
            row.update(world_s=quant([t["wall_s"] for t in group]),
                       world_total_s=round(sum(t["wall_s"] for t in group), 4),
                       gate_s=quant([c["decision_s"] for c in gated]))
        stats[arm] = row
    baseline = stats["R"]
    for row in stats.values():
        row["wins"] = sum(a > b for a, b in zip(row["useful_by_world"], baseline["useful_by_world"]))
        if not replay:
            row["cost_ratio"] = round(row["world_total_s"] / baseline["world_total_s"], 3)
    return stats


def summarize(data):
    panel(data)
    out = {}
    deck = [t for t in data["trials"] if "name" in t]
    worlds = [t for t in data["trials"] if "days" in t]
    if deck:
        out["cards"] = cards(deck, data["calls"])
    if worlds:
        out["weeks"] = weeks(worlds, data["calls"], data["meta"]["source"] == "replay")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("file", type=Path)
    d = json.loads(p.parse_args().file.read_text(encoding="utf-8"))
    result = summarize(d)
    require(result == d["summary"], "summary mismatch")
    print(json.dumps(result, ensure_ascii=False, indent=2))
