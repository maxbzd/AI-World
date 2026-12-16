"""Summarise the paired Rust test's stdout without access to live saves."""
import json
from pathlib import Path
import sys


def load(path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if "PAIR75 " in line:
            rows.append(json.loads(line.split("PAIR75 ", 1)[1]))
    seeds = [w["seed"] for w in rows]
    main = list(range(750101, 750109))
    fresh = list(range(750201, 750205))
    if seeds not in ([4701], main, fresh, main + [4701], main + [4701] + fresh):
        raise ValueError("incomplete, out-of-order or duplicated series")
    return rows


def matches(w):
    for a in w["A"]["trips"]:
        if not 7*1440 <= a["t"] < (7+30)*1440:
            continue
        if "kyiv" not in (a["from"], a["primitive"]["city"]):
            continue
        for b in w["B"]["trips"]:
            if not all(a[k] == b[k] for k in ("id", "t", "from", "primitive")):
                continue
            if (a["minutes"], a["charge"]) == (b["minutes"], b["charge"]):
                continue
            before = next(row for row in w["A"]["people"] if row[0] == a["id"])
            after = next(row for row in w["B"]["people"] if row[0] == b["id"])
            assert before[:2] == after[:2]
            yield {"seed": w["seed"], "A": a, "B": b, "day90_A": before, "day90_B": after}
            break


def summary(rows):
    stories = []
    worlds = []
    for w in rows:
        a, b = w["A"], w["B"]
        for samples in [a["samples"], b["samples"]]:
            assert [s["time"] for s in samples] == [(7 + d) * 1440 for d in (1,7,30,90)]
        assert all(s["rule"] is None for s in a["samples"])
        assert [s["rule"]["stopped"] for s in b["samples"]] == [None, None, 37*1440, 37*1440]
        pairs = list(zip(a["people"][:24], b["people"][:24], strict=True))
        assert len(pairs) == 24 and all(left[:2] == right[:2] for left, right in pairs)
        changes = list(matches(w))
        stories.extend(changes)
        for k in ("A","B"):
            for day in w[k]["samples"]:
                day.pop("rule")
        worlds.append({
            "seed": w["seed"], "prefix":w["prefix"], "source_bytes":w["source_bytes"],
            "A": a["samples"], "B": b["samples"],
            **({"first_difference": w["first"]} if "first" in w else {}),
            "different_final_cash": sum(x[3]!=y[3] for x,y in pairs),
            "different_final_city": sum(x[2]!=y[2] for x,y in pairs),
            "matched_changed_actions": len(changes),
        })
    report = {
        "sample_order_days":[1,7,30,90], "end_columns":["id","born","city","cash_minor","alive","profession"],
        "worlds": worlds, "matched_changed_actions": stories
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    summary(load(Path(sys.argv[1])))
