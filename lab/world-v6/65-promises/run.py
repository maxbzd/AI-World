"""Offline R6 experiment in synthetic temporary worlds, assertions and exact reruns."""
import argparse
import collections
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from audit import audit

ROOT = Path(__file__).resolve().parents[3]
TARGET = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target"))
BIN = TARGET / "debug/examples" / ("promises.exe" if os.name == "nt" else "promises")
MODES = ("off", "strict", "scoped")
SUITES = {
    # First eight development worlds are the original #50 cohort.
    "baseline": (range(50501, 50509), 12, 30, ("off",)),
    "dev": (range(50501, 50509), 12, 30, MODES),
    "compare": (range(65101, 65117), 12, 60, MODES),
    "owner": (range(65201, 65205), 24, 60, MODES),
}


def run(seed, mode, n, days, split):
    with tempfile.TemporaryDirectory(prefix="aw65-") as folder:
        db = Path(folder).resolve() / "world.db"
        cmd = [BIN, db, mode, str(seed), str(n), str(days), str(split)]
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
        state = subprocess.check_output(cmd, text=True, env=env).strip()
        counts, log, traces = audit(db)
        return dict(seed=seed, mode=mode, state=state, log=log, counts=dict(+counts), traces=traces)


def pick_examples(examples, row):
    for key, steps in row["traces"].items():
        # Terminal outcomes and decisions have different widths.
        labels = {event[0] for event in steps}
        for label in ("renew", "respect", "missed", "met", "expire"):
            if label in labels:
                examples.setdefault(label, (row["seed"], key, steps))


def check_baseline(row):
    with Path(__file__).with_name("BASELINE.csv").open(encoding="utf-8") as f:
        old = next(entry for entry in csv.DictReader(f, delimiter=";")
                   if int(entry["seed"]) == row["seed"])
    assert row["log"] == old["journal_sha256"] and row["state"] == old["state_fnv"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("--details", action="store_true", help="also print per-seed counts and event IDs")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O. Assertions are part of the audit.")
    if not BIN.exists():
        raise SystemExit("Build first: cargo build --locked -p aiworld-core --example promises")
    seeds, n, days, modes = SUITES[args.suite]
    for mode in modes:
        total = collections.Counter()
        series = hashlib.sha256()
        examples = {}
        for seed in seeds:
            row = run(seed, mode, n, days, 0)
            if args.suite == "owner":
                other = run(seed, mode, n, days, 17)
                assert row == other, ("restart mismatch", seed, mode, row["log"], other["log"])
            counts = collections.Counter(row["counts"])
            total.update(counts)
            for field in ("covered", "agreed", "linked_met"):
                total[field + "_worlds"] += int(counts[field] > 0)
            pick_examples(examples, row)
            if args.suite in ("baseline", "dev") and mode == "off":
                check_baseline(row)
            data = json.dumps(row, sort_keys=True)
            series.update((data + "\n").encode())
            if args.details:
                print(data)
        if args.suite in ("baseline", "dev") and mode == "off":
            assert (total["events"], total["plans"], total["tagged_text"]) == (2369, 34, 0)
        print(json.dumps(dict(suite=args.suite, mode=mode, worlds=len(seeds), founders=n, days=days,
                              restarts=len(seeds) if args.suite == "owner" else 0,
                              sha256=series.hexdigest(), total=total, examples=examples), sort_keys=True),
              flush=True)


if __name__ == "__main__":
    main()
