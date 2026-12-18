"""Linux: replay the same old R6 copy with the old and new executables.
Usage: measure.py BASE_BINARY FOOD_BUILD_OF_AIWorld 159001,159002
"""
import hashlib
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time


def measured(binary, db, name):
    started = time.perf_counter_ns()
    with subprocess.Popen([binary, "run", "--db", db, "--mind", "mock", "--days", "7"],
                          stdout=subprocess.DEVNULL) as proc:
        pid, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        assert pid == proc.pid and proc.returncode == 0, name
    elapsed = (time.perf_counter_ns() - started) // 1000
    with sqlite3.connect(db) as conn:
        rows = list(conn.execute("select * from events order by seq"))
        now = int(conn.execute("select value from meta where key='now'").fetchone()[0])
    assert len(rows) > 17 and now == 7 * 1440
    assert all(row[2] != "food_v1" for row in rows)
    return rows, dict(us=elapsed, peak_kib=usage.ru_maxrss)


def one(base, candidate, seed):
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp)
        original = path / "original"
        subprocess.run([base, "new", "--db", original, "--seed", str(seed), "--residents", "16"],
                       stdout=subprocess.DEVNULL, check=True)
        order = [("base", base), ("off", candidate), ("repeat", candidate)]
        if seed % 2:
            order[:2] = reversed(order[:2])
        rows, metrics = {}, {}
        for name, binary in order:
            copy = path / name
            shutil.copyfile(original, copy)
            rows[name], metrics[name] = measured(binary, copy, name)
        assert rows["base"] == rows["off"] == rows["repeat"]
        data = rows['base']
        print(json.dumps(dict(seed=seed, events=len(data), **metrics,
                              sha256=hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest())))


if __name__ == "__main__":
    assert len(sys.argv) == 4 and __debug__, "pass two binary paths and non-empty comma-separated seeds"
    for seed in map(int, sys.argv[3].split(",")):
        one(sys.argv[1], sys.argv[2], seed)
