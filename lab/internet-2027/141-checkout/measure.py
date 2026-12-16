"""Measure the exact Cargo test binary, not compiler RSS. Run from repo root."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
from statistics import median

from baseline import SEEDS


def parse(output, tag):
    return [json.loads(line.split(tag, 1)[-1]) for line in output.splitlines() if tag in line]


def collect(seeds):
    process = subprocess.run(["cargo", "test", "--locked", "--offline", "--no-run", "-p",
                              "aiworld-core", "--test", "checkout141", "--message-format=json"],
                             text=True, check=True, stdout=subprocess.PIPE)
    results = [json.loads(line) for line in process.stdout.splitlines()]
    binary, = [r["executable"] for r in results if r.get("reason") == "compiler-artifact"
               and r.get("target", {}).get("name") == "checkout141" and r.get("executable")]
    for seed in seeds:
        env = {**os.environ, "AIWORLD_SOCIAL": "OFF", "CART_SEED": str(seed)}
        def run(case):
            return subprocess.check_output([binary, "checks::" + case, "--exact", "--test-threads=1",
                                            "--nocapture"], text=True, env=env)
        race, = parse(run("concurrent_last_unit"), "RACE ")
        rows = parse(run("matched_worlds"), "TRACE ")
        assert [row["mode"] for row in rows] == ["off", "view", "reserve", "restored", "cancel"]
        assert race["orders"] == 1 and race["held"] == 1 and race["loser"] == "stale"
        assert rows[0]["digest"] == rows[1]["digest"] and rows[2]["digest"] == rows[3]["digest"]
        assert [row["after"] for row in rows] == [1, 1, 0, 0, 1]
        assert len({row["normal_events"] for row in rows}) == 1
        for row in rows:
            assert row["seed"] == race["seed"] == seed and row["free_day7"] == 1
        yield {"race": race, "pairs": rows}


def report(groups):
    flat = [row for group in groups for row in group["pairs"]]
    assert Counter(row["seed"] for row in flat) == Counter({n: 5 for n in SEEDS})
    print("cases", len(groups), "exact_retries", sum(row["replays"] for row in flat))
    for mode in ["off", "view", "reserve", "restored", "cancel"]:
        cases = [row for row in flat if row["mode"] == mode]
        print(mode, {key: median(v) for key in ("run7_us", "peak_kib", "bytes", "confirm_us")
                     if (v := [case[key] for case in cases if case[key] is not None])})


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[0] == "report":
        report([json.loads(line) for path in args[1:] for line in Path(path).read_text().splitlines()])
    else:
        seeds = {"pilot": SEEDS[:3], "fresh": SEEDS[3:]}[args[0]]
        for group in collect(seeds):
            print(json.dumps(group, separators=(",", ":")), flush=True)

