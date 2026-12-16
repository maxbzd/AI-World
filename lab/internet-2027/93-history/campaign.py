"""Run the real R6 tests in independent processes; no existing saves needed.

Run from the repository root. The legacy binary must be built separately
on the pinned base, as described in README.md. Neither binary is downloaded.
"""
import argparse
import csv
import json
import os
import pathlib
import resource
import statistics
import subprocess
import tempfile

PROOF = "history::digital::tests::real_recovery"
FIELDS = (
    "seed", "age", "initial_seq", "control_seq", "seq", "control_bytes", "bytes",
    "control_fnv", "journal_fnv", "state_digest", "minutes", "denials",
    "off_messages", "messages", "off_relations", "relations",
    "off_us", "turn_us", "off_reopen_us", "reopen_us", "confirm_us",
)


def measure(args, seed, age):
    env = dict(os.environ, HISTORY93_LEGACY=str(args.legacy.resolve()),
               HISTORY93_SEED=str(seed), HISTORY93_AGE=age)
    env.pop("HISTORY93_INTERRUPT", None)
    with tempfile.TemporaryDirectory(prefix="case-93-") as temp:
        env["TMPDIR"] = temp
        child = subprocess.run(
            [args.tests.resolve(), "--exact", PROOF, "--nocapture", "--test-threads=1"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
            timeout=150,
        )
    if child.returncode or "1 passed" not in child.stdout:
        raise SystemExit(f"{seed} {age}: {child.stdout[-3000:]}")
    lines = [line.partition("HISTORY93 ")[2] for line in child.stdout.splitlines()
             if "HISTORY93 {" in line]
    if len(lines) != 1:
        raise RuntimeError("missing or multiple measurements")
    data = json.loads(lines[0])
    a, off = data["first"], data["control"]
    assert data["age"] == age and a["seed"] == seed and len(data["links"]) == 8
    assert a["now"] - a["start"] == 43200
    for mode in ["repeat", "before", "after"]:
        assert data[mode]["journal_fnv"] == a["journal_fnv"]
        assert data[mode]["digest"] == a["digest"]
    return data, dict(zip(FIELDS, (
        seed, age, a["initial_seq"], off["seq"], a["seq"], off["journal_bytes"],
        a["journal_bytes"], off["journal_fnv"], a["journal_fnv"], a["digest"],
        a["minutes"], data["repeat"]["denied"], off["messages"], a["messages"],
        off["relationships"], a["relationships"], off["turn_us"], a["turn_us"],
        off["reopen_us"], a["reopen_us"], a["confirms_us"],
    ), strict=True))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("legacy", type=pathlib.Path)
    p.add_argument("tests", type=pathlib.Path)
    p.add_argument("sample", choices=["pilot", "holdout", "clean"])
    p.add_argument("output", type=pathlib.Path)
    args = p.parse_args()
    starts = {"pilot": 93001, "holdout": 93101, "clean": 93201}
    first = starts[args.sample]
    count = 3 if args.sample == "pilot" else 8
    args.output.mkdir(parents=True, exist_ok=True)
    results = []
    for i in range(count):
        for age in ("fresh", "old"):
            data, row = measure(args, first + i, age)
            results.append(row)
            if i == 0 and age == "old":
                (args.output / (args.sample + "-trace.json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
            print(row["seed"], row["age"], row["journal_fnv"], flush=True)
    assert len(results) == count * 2
    with (args.output / (args.sample + ".csv")).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print("pairs", len(results), "process interrupts", len(results)*16,
          "peak child RSS KiB (Linux)", resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    for k in ("off_us", "turn_us", "off_reopen_us", "reopen_us", "confirm_us"):
        print("median", k, statistics.median(row[k] for row in results))


if __name__ == "__main__":
    main()
