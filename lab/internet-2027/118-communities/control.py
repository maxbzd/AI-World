"""Old binary vs OFF: compare full journal rows, not matching event counts."""
import argparse
import hashlib
import json
import pathlib
import sqlite3
import subprocess
import tempfile
import time


def play(binary, db, seed, days):
    t0 = time.perf_counter()
    subprocess.run([binary, "new", "--db", db, "--residents", "96", "--seed", str(seed)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([binary, "run", "--db", db, "--days", str(days), "--parallel", "0"], check=True, stdout=subprocess.DEVNULL)
    elapsed = time.perf_counter() - t0
    with sqlite3.connect(db) as c:
        rows = list(c.execute("select * from events order by seq"))
        assert len(rows) > 97
        assert not any(row[2] == "community" for row in rows)
        return rows, round(elapsed * 1000, 1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("binaries", nargs="+")
    p.add_argument("--first", type=int, default=118001)
    p.add_argument("--count", type=int, default=3)
    args = p.parse_args()
    for seed in range(args.first, args.first + args.count):
        with tempfile.TemporaryDirectory() as d:
            runs = [play(b, pathlib.Path(d) / f"{i}.db", seed, 4) for i, b in enumerate(args.binaries)]
            ref = runs[0][0]
            assert all(run == ref for run, _ in runs)
            print(json.dumps(dict(seed=seed, rows=len(ref), community=0,
                                  sha256=hashlib.sha256(json.dumps(ref).encode()).hexdigest(),
                                  wall_ms=[v for _, v in runs])))
