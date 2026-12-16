"""Run from repository root. Create isolated fictional saves; never overwrite."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

PILOT = (143001, 143002, 143003, 143004)
HOLDOUT = (143501, 143502, 143503, 143504)


def fingerprint(path):
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("select value from meta where key='now'").fetchone() == ("10080",)
        data = list(db.execute("select seq,t,kind,subject,payload from events order by seq"))
    assert data and not any(row[2] in ("delivery", "checkout", "payment") for row in data)
    digest = hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()
    return {"events": len(data), "delivery": 0, "sha256": digest}


def run(binary, output):
    output = Path(output).resolve()
    output.mkdir()
    for seed in PILOT + HOLDOUT:
        path = output / f"{seed}.db"
        for command in (["new", "--seed", str(seed), "--residents", "16"],
                        ["run", "--days", "7", "--mind", "mock"]):
            subprocess.run([binary, *command, "--db", path], check=True,
                           env={**os.environ, "AIWORLD_SOCIAL": "OFF"},
                           stdout=subprocess.DEVNULL)
        print(json.dumps({"seed": seed, **fingerprint(path)}))


if __name__ == "__main__":
    run(*sys.argv[1:])
