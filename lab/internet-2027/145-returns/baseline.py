"""Run from repository root with the original or candidate aiworld binary."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

PILOT = (145001, 145002, 145003, 145004)
RESERVE = (145501, 145502, 145503, 145504)


def fingerprint(path):
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("select value from meta where key='now'").fetchone() == ("10080",)
        journal = list(db.execute("select seq,t,kind,subject,payload from events order by seq"))
    assert journal and not any(r[2] in {"payment", "delivery", "returns"} for r in journal)
    return dict(events=len(journal), returns=0,
                sha256=hashlib.sha256(json.dumps(journal, separators=(",", ":")).encode()).hexdigest())


def run(exe, output):
    root = Path(output).resolve()
    root.mkdir()
    for seed in PILOT + RESERVE:
        db = root / f"{seed}.db"
        for args in (["new", "--seed", str(seed), "--residents", "16"],
                     ["run", "--days", "7", "--mind", "mock"]):
            start = time.perf_counter()
            subprocess.run([exe, *args, "--db", db], check=True,
                           env={**os.environ, "AIWORLD_SOCIAL":"OFF"}, stdout=subprocess.DEVNULL)
        print(json.dumps(dict(seed=seed, run_ms=round((time.perf_counter()-start)*1000, 2),
                              **fingerprint(db))), flush=True)


if __name__ == "__main__":
    run(*sys.argv[1:])
