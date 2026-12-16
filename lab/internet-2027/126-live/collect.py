"""Collect actual, nonempty test output. Do not infer success from empty logs."""
from pathlib import Path
import json
import re
import statistics
import sys

root = Path(sys.argv[1])


def complete(name):
    text = (root / f"{name}.log").read_text()
    match = re.search(r"test result: ok\. (\d+) passed; 0 failed; (\d+) ignored",text)
    assert match and int(match[1]) > 0, name
    return [int(match[1]), int(match[2])]


def summary(name, seeds):
    text = (root / f"{name}.log").read_text()
    rows = [json.loads(raw) for raw in re.findall(r"TRACE126 (\{.+\})",text)]
    assert complete(name) == [8,0]
    assert len(rows) == len(seeds)*5
    audit = []
    for seed in seeds:
        batch = [row for row in rows if row["seed"] == seed]
        assert len(batch) == 5
        off = [row for row in batch if not row["enabled"]]
        on = [row for row in batch if row["enabled"]]
        assert len(off)==2 and len(on)==3 and sum(r["reopen"] for r in on)==1
        assert len(set(r["digest"] for r in on)) == len(set(r["digest"] for r in off)) == 1
        target=on[0]["show"]
        assert target["audience"] == dict(live_minutes=13,replay_minutes=4,online=0,peak=2,unique=3,replay_unique=1)
        assert target["clips"][0]["scene"] == target["scenes"][0]["seq"] and target["chat"]==[]
        audit.append(dict(seed=seed,off=off[0]["digest"],on=on[0]["digest"],
                          show=target["show"],scene=target["scenes"][0]["seq"],
                          clip=target["clips"][0]["seq"],entries=on[0]["entries"],
                          rows=on[0]["rows"],bytes=on[0]["bytes"],cash_delta=on[0]["cash"]-off[0]["cash"],
                          us=[row["elapsed_us"] for row in [*off,*on]]))
    return dict(worlds=audit, median_us=[statistics.median(
        row["elapsed_us"] for row in rows if (row["enabled"], row["reopen"])==key)
        for key in ((False,False),(True,False),(True,True))])


def old(name, n):
    data = [json.loads(line) for line in (root/f"{name}.jsonl").read_text().splitlines()]
    assert len(data) == n+1 and all(row["events"]>24 for row in data[:-1])
    return data


joint = json.loads((root / "joint.log").read_text().split("JOINT126 ")[1].splitlines()[0])
bridge = (root / "bridge.log").read_text().strip()
assert bridge.startswith("Verified #84:") and joint["paid_minutes"]==5
print(json.dumps({
    "tests_passed_ignored":{k:complete(k) for k in ["retest","held","server","lib","joint"]},
    "measure_order":"us = OFF, OFF, ON, ON, ON+mid-run reload; median_us = OFF, ON, ON+mid-run reload",
    "pilot":summary("retest",range(12601,12604)),
    "holdout":summary("held",range(12651,12657)),
    "legacy_order":"stock, candidate OFF, legacy opened with candidate",
    "legacy_pilot":old("offpilot",3),
    "legacy_holdout":old("offheld",6),
    "temporary_95":joint,"temporary_84":bridge,
},ensure_ascii=False,indent=2))
