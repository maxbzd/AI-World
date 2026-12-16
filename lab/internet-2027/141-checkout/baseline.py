"""Run from repo root. Only fresh, fictional R6 files; never touch an existing profile."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

SEEDS = (141001, 141002, 141003, 141501, 141502, 141503)


def fingerprint(path):
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        rows = list(db.execute("select seq,t,kind,subject,payload from events order by seq"))
        assert rows and all(r[2] != "checkout" for r in rows)
        assert dict(db.execute("select key,value from meta"))["now"] == str(7 * 1440)
        return len(rows), hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def main(binary, new_dir):
    directory = Path(new_dir).resolve()
    directory.mkdir()
    env = dict(os.environ, AIWORLD_SOCIAL="OFF")
    for seed in SEEDS:
        db = directory / f"{seed}.db"
        for sub, args in (("new", ["--seed", str(seed), "--residents", "16"]),
                          ("run", ["--days", "7", "--mind", "mock"])):
            subprocess.run([binary, sub, "--db", db, *args], check=True,
                           stdout=subprocess.DEVNULL, env=env)
        size, digest = fingerprint(db)
        print(json.dumps(dict(seed=seed, events=size, checkout=0, sha256=digest)))


if __name__ == "__main__":
    main(*sys.argv[1:])
