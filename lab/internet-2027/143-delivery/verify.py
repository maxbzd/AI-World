"""Separate validation over unmodified R6 files and captured five-path output."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time

import baseline


def run(command, **env):
    with tempfile.TemporaryFile() as log:
        started = time.monotonic_ns()
        with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                              env={**os.environ, "AIWORLD_SOCIAL":"OFF", **env}) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = (time.monotonic_ns() - started)//1000
        log.seek(0)
        lines = log.read().decode("utf-8")
        if child.returncode:
            raise RuntimeError((command, lines))
        return lines, {"wall_us":elapsed, "peak_kib":usage.ru_maxrss}


def trial(old, new, test, seeds):
    for seed in seeds:
        with tempfile.TemporaryDirectory(prefix="delivery143-control-") as tmp:
            old_db = Path(tmp) / "old.db"
            new_db = Path(tmp) / "off.db"
            profiles = {}
            for name, binary, db in [("base", old, old_db), ("off", new, new_db)]:
                run([binary,"new","--db",db,"--seed",str(seed),"--residents","16"])
                _, perf = run([binary,"run","--db",db,"--days","7","--mind","mock"])
                profiles[name] = {**perf, **baseline.fingerprint(db)}
            for field in ["events","delivery","sha256"]:
                if profiles["base"][field] != profiles["off"][field]:
                    raise RuntimeError((seed, field, profiles))
            data, perf = run([test,"checks::controls_identical_repeat_and_legacy_copy",
                              "--exact","--nocapture","--test-threads=1"],
                             DELIVERY_SEED=str(seed), DELIVERY_LEGACY=str(old_db))
            rows = [json.loads(line.split("SERIES ",1)[-1]) for line in data.splitlines() if "SERIES {" in line]
            if len(rows)!=1 or not rows[0]["legacy_reopen"] or "1 passed;" not in data:
                raise RuntimeError(data)
            print(json.dumps({**rows[0], **profiles, "three_studio_worlds":perf}, sort_keys=True),flush=True)


def audit(path):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()]
    visited = set()
    for row in rows:
        name = row["mode"]
        assert (row["seed"],name) not in visited
        visited.add((row["seed"],name))
        cancelled = name=="cancel"
        retry = name in ("address","refuse")
        assert row["received"]==int(not cancelled)
        assert row["available"]==int(cancelled)
        assert row["late"]==retry
        price = 12345 if name=="pickup" else 17345
        legs = [n-o for o,n in zip(row["before"],row["after"])]
        assert legs == ([0,0,0] if cancelled else [-price,price-345,345])
        seq, minutes, actions = zip(*row["trace"])
        assert list(seq)==sorted(set(seq)) and list(minutes)==sorted(minutes)
        assert seq[:4]==(row["lot"],row["order"],row["payment"],row["packing"])
        assert actions[:4]==("stores","checkout","settled","pack")
        expected={"cancel":["cancel","refunded"],"pickup":["depart","receive"],
                  "door":["depart","receive"],
                  "refuse":["depart","refuse","retry","depart","receive"],
                  "address":["depart","no_access","retry","depart","receive"]}[name]
        assert list(actions[4:])==expected
        assert row["handover"]==(None if cancelled else seq[-1])
        assert row["trip_minutes"]==(0 if cancelled else 105*(1+int(retry)))
        if not cancelled:
            assert minutes[4]==427 and minutes[-1]==(582 if retry else 477)
    seeds = set(r["seed"] for r in rows)
    if not rows or len(visited)!=5*len(seeds):
        raise RuntimeError("incomplete campaign")
    print(json.dumps({"seeds":sorted(seeds),"paths":len(rows),"units":sum(r["received"] for r in rows),
                      "full_refunds":sum(r["available"] for r in rows),
                      "late":sum(r["late"] for r in rows),
                      "round_trip_minutes":sum(r["trip_minutes"] for r in rows)}))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("assertions must be enabled")
    if sys.argv[1]=="audit":
        audit(sys.argv[2])
    elif sys.argv[1]=="trial":
        trial(*sys.argv[2:5], [int(s) for s in sys.argv[5:]] or baseline.PILOT+baseline.HOLDOUT)
    else:
        raise SystemExit("verify.py trial <base> <off> <test> [seeds...] | audit <joint.jsonl>")
