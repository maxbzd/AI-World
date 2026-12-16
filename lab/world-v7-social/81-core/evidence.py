"""Recompute on synthetic worlds only. Called at the repo root. stdout is one JSON document."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import statistics
import subprocess
import tempfile

if not __debug__:
    raise RuntimeError("Assertions must be enabled")
ENV = os.environ.copy()
ENV.pop("AIWORLD_SOCIAL", None)
LAB = Path(__file__).resolve().parent


def run(binary, *args):
    return subprocess.check_output([str(binary), *map(str, args)], env=ENV)


def fingerprint(db):
    c = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    try:
        rows = c.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
        assert not any(row[2] == "social_v7" for row in rows)
        raw = json.dumps(rows, separators=(',', ':')).encode()
        return {"events": len(rows), "sha256": hashlib.sha256(raw).hexdigest()}
    finally:
        c.close()


def baseline(folder, stock, new, seed, residents, days):
    left = folder / f"stock-{seed}.db"
    right = folder / f"candidate-{seed}.db"
    args = seed, residents, days
    run(stock, left, *args)
    previous = fingerprint(left)
    run(new, left, "validate")
    run(new, right, *args)
    assert previous == fingerprint(left) == fingerprint(right)
    return dict(seed=seed, n=residents, days=days, **previous)


def sample(binary, seed, n):
    groups = {"off": [], "on": []}
    for i in range(3):
        for mode in (["on", "off"] if i % 2 else ["off", "on"]):
            row = json.loads(run(binary, "bench", seed, n, mode))
            assert row["rows"] == n+1+(8*n-6 if mode == "on" else 0)
            if mode == "on":
                assert row["audience"]["links"] == 2*(n-1)
                assert row["audience"]["unique_known"] == n-1
            groups[mode].append(row)
    medians = {}
    for mode, rows in groups.items():
        assert len({row['digest'] for row in rows}) == 1
        medians[mode] = {
            k: statistics.median(row[k] for row in rows)
            for k in ("create_us", "commands_us", "reopen_us", "p50_page_ns", "p95_page_ns", "peak_rss_bytes", "db_bytes")
            if rows[0][k] is not None
        }
    return {"seed":seed, "n":n, "medians":medians, "samples":groups}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--stock", type=Path, required=True, help="social80 built from ff81a749")
    p.add_argument("--examples", type=Path, required=True, help="candidate examples directory")
    p.add_argument("--holdout", action="store_true")
    args = p.parse_args()
    demo = args.examples / "social81"
    old = args.examples / "social80"
    assert run(demo) == (LAB / "contract.json").read_bytes()
    assert run(demo, "catalog") == (LAB / "catalog.json").read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        replay = baseline(Path(folder), args.stock, old, 81991 if args.holdout else 81001, 24, 35)
    seeds = (81973, 81979) if args.holdout else (81150, 81000)
    print(json.dumps({"off": replay, "pairs":[sample(demo, seed, n) for seed, n in zip(seeds, (150, 1000))]},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
