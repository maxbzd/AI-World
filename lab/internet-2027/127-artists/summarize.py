"""Check the archived six-world holdout without building Rust or changing any save."""
import hashlib
import json
from pathlib import Path
import statistics
import sys


def summarize(path):
    data = path.read_bytes()
    rows = [json.loads(line) for line in data.splitlines()]
    if [r["seed"] for r in rows] != list(range(127011, 127017)):
        raise ValueError("missing, duplicate or reordered holdout seeds")
    for r in rows:
        def check(test, what):
            if not test:
                raise ValueError(f"{r['seed']}: {what}")

        route = r["route"]
        check(all(r[k]["sha"] == r["base"]["sha"] for k in ("aa", "off", "passive")), "baseline digest")
        check(all(r["on"][k] == r["repeat"][k] for k in ("sha", "after_7d")), "replay digest")
        check(r["restricted"]["stop"] == "GrantExpired" and not r["restricted"]["releases"], "no permission")
        a, b = route["first_cast"]
        a2, c = route["second_cast"]
        buyer = route["buyer"]
        check(a == a2 and len({a, b, c, buyer}) == 4, "separate parties")
        before, after = route["before"], route["after"]
        delta = {int(i): after[i] - v for i, v in before.items()}
        check(delta == {buyer: -12345, min(a, b): 6173, max(a, b): 6172, c: 0}, "wallet conservation")
        check([x["release"] for x in route["catalog"]] == r["on"]["releases"] and
              len(set(r["on"]["releases"])) == 2, "release receipts")
        check([[p["member"] for p in x["credits"]] for x in route["catalog"]] ==
              [route["first_cast"], route["second_cast"]], "credits")
        check(set(r["rejected"]) == {"duplicate_amount", "duplicate_receiver", "wrong_revision",
              "wrong_version", "wrong_prefix", "wrong_kind", "wrong_actor_index", "gap", "truncated",
              "pending"}, "damaged copies")
    result = {"sha256": hashlib.sha256(data).hexdigest(), "worlds": len(rows),
              "releases": sum(len(r["on"]["releases"]) for r in rows),
              "negative_copies": sum(len(r["rejected"]) for r in rows)}
    for mode in ("base", "aa", "off", "passive", "on", "repeat", "restricted"):
        m = [r[mode] for r in rows]
        result[mode] = {k: sum(x[k] for x in m) for k in ("events", "artists", "meet", "works", "ok_actions",
                                                            "personal_sessions", "personal_minutes", "sqlite_bytes")}
        result[mode].update(median_process_ms=round(statistics.median(x["ms"] for x in m), 2),
                            max_process_kib=max(x["peak_kib"] for x in m))
    return result


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("holdout.jsonl")
    print(json.dumps(summarize(path), ensure_ascii=False, indent=2))
