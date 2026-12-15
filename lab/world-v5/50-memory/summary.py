"""Read only a complete series emitted by memory-lab. Python 3.9+, no dependencies."""
import collections
import hashlib
import itertools
import json
import math
import sys

MODES = ("Agenda", "Lookup", "Recent", "Target")
DAYS = (1, 7, 30)
CASES = """Guitar Recover Ill EarlySolo ClosedSolo Practised Confirmed Declined Moved
Revoked Conflicting Suspended Ambiguous NoReply Namesake Rumour Correction WrongPlan
WrongRevision Private Future Early Close Changed NewSlot SickGuest Expired ForeignNo
MistakenQuote""".split()
SEEDS = {50001: 4, 50101: 12, 50201: 12}
TIMES = {"ns", "load_ns", "project_ns"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(stream):
    values = []
    keys = set()
    digest = hashlib.sha256()
    for line in stream:
        obs = json.loads(line)
        key = obs["seed"], obs["days"], obs["case"]
        check(key not in keys, f"duplicate {key}")
        keys.add(key)
        rows = obs["rows"]
        check(sorted(row["mode"] for row in rows) == sorted(MODES), f"bad modes {key}")
        for row in rows:
            check(row["right"] == (row["action"] == obs["gold"]), f"bad label {key}")
            check(row["eligible"] == (obs["gold"] in ("Practice", "Move", "Go")), f"bad target {key}")
            check(not row["first"] or row["hit"], f"bad hit {key}")
            check(0 <= row["returned"] <= 5, f"bad slots {key}")
            check(not row["stale"] or not row["attempt"], f"stale submitted {key}")
            check(not row["accepted"] or row["attempt"], f"unexpected success {key}")
            values.append(dict(row, seed=key[0], days=key[1], case=key[2]))
            for name in TIMES:
                del row[name]
        digest.update((json.dumps(obs, sort_keys=True) + "\n").encode())
    start = min(key[0] for key in keys)
    check(start in SEEDS, f"unknown block {start}")
    seeds = range(start, start + SEEDS[start])
    check(keys == set(itertools.product(seeds, DAYS, CASES)), "incomplete series")
    check(len({v["ctx_bytes"] for v in values}) == 1, "unequal budgets")
    print("non-timing sha256:", digest.hexdigest())
    return seeds, values


def timing(rows, name, unit=1):
    values = sorted(x[name] / unit for x in rows)
    return "/".join(f"{values[math.ceil(q*len(values))-1]:g}" for q in (0.5, 0.95, 1))


def report(seeds, values):
    by_mode = {m: [x for x in values if x["mode"] == m] for m in MODES}
    print("days mode n first hit right timely eligible stale false_yes repeat submitted accepted minutes")
    for day in [*DAYS, "all"]:
        for mode, full in by_mode.items():
            rows = [x for x in full if day == "all" or x["days"] == day]
            timely = sum(x["eligible"] and x["right"] for x in rows)
            total = collections.Counter()
            for x in rows:
                total.update({k: int(v) for k, v in x.items() if isinstance(v, (int, bool))})
            print(day, mode, len(rows), total["first"], total["hit"], total["right"], timely,
                  *[total[k] for k in ("eligible", "stale", "false_yes", "repeat_proposal",
                                        "attempt", "accepted", "minutes")])

    print("mode hits_without_health n accepted_timely receipts")
    for mode, rows in by_mode.items():
        visible = [x for x in rows if x["case"] not in ("Ill", "Recover")]
        receipts = collections.Counter(x["receipt"] for x in rows if "receipt" in x)
        print(mode, sum(x["hit"] for x in visible), len(visible),
              sum(x["eligible"] and x["right"] and x["accepted"] for x in rows),
              dict(sorted(receipts.items())))

    print("seed", *(m + ":hit/right/timely" for m in MODES))
    for seed in seeds:
        stats = []
        for rows in by_mode.values():
            current = [x for x in rows if x["seed"] == seed]
            stats.append("/".join(map(str, (sum(x["hit"] for x in current),
                                           sum(x["right"] for x in current),
                                           sum(x["right"] and x["eligible"] for x in current)))))
        print(seed, *stats)

    print("mode context_bytes context_json_p50/p95/max select_us_p50/p95/max")
    for mode, rows in by_mode.items():
        print(mode, rows[0]["ctx_bytes"], timing(rows, "ctx_json"), timing(rows, "ns", 1000))
    rows = by_mode["Target"]
    print("D p50/p95/max: cards", timing(rows, "index_cards"), "payload_bytes", timing(rows, "index_bytes"),
          "load_us", timing(rows, "load_ns", 1000), "projection_us", timing(rows, "project_ns", 1000))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        report(*read(sys.stdin))
    else:
        with open(sys.argv[1], encoding="utf-8-sig") as file:
            report(*read(file))
