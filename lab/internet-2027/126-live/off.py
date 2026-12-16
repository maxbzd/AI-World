"""Linux: compare untouched R6, no controller, and continuation of a legacy copy."""
from pathlib import Path
import contextlib
import hashlib
import json
import os
import sqlite3
import statistics
import subprocess as sp
import sys
import tempfile
import time

base, candidate = (str(Path(f).absolute()) for f in sys.argv[1:3])
seeds = range(12651, 12657) if "--holdout" in sys.argv else range(12601, 12604)


def digest(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        rows = list(db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))
        assert rows and not any(x[2] == 'live' for x in rows)
        return [len(rows), hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
                db.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0]]


def run(binary, path):
    start = time.perf_counter_ns()
    with sp.Popen([binary, "run", "--days", "1", "--db", path], stdout=sp.DEVNULL) as process:
        _, status, usage = os.wait4(process.pid, 0)
        process.returncode = os.waitstatus_to_exitcode(status)
        assert process.returncode == 0
    return [round((time.perf_counter_ns() - start)/1e6, 3), usage.ru_maxrss]


def compare():
    times = [[] for _ in range(3)]
    for seed in seeds:
        variants = [(base, base), (candidate, candidate), (base, candidate)]
        data = [None] * 3
        for k in range(3):
            which = (k+seed) % 3
            new, resume = variants[which]
            with tempfile.TemporaryDirectory() as d:
                path = str(Path(d) / "world.db")
                sp.run([new, "new", "--seed", str(seed), "--residents", "24", "--db", path],
                       check=True, stdout=sp.DEVNULL)
                times[which].append(run(resume, path))
                data[which] = digest(path)
        assert data[0] == data[1] == data[2], data
        print(json.dumps(dict(seed=seed, events=data[0][0], sha256=data[0][1],
                              now=data[0][2], ms_kib=[x[-1] for x in times])))
    print(json.dumps({"median_ms_kib_per_run": [
        [statistics.median(col) for col in zip(*variant)] for variant in times]}))


if __name__ == "__main__":
    compare()
