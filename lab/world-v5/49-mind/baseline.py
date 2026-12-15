"""Independent CLI replay control on an unmodified aiworld binary."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXPECTED = "65db19f657660f0c873a5d288b06532bfa9bcbaa977d3343eadb9ea7687d6466"


def journal(path):
    db = sqlite3.connect(path)
    try:
        rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
        if db.execute("SELECT count(*) FROM llm_calls").fetchone()[0] != 0:
            raise ValueError("unexpected non-laboratory LLM calls")
    finally:
        db.close()
    return rows, hashlib.sha256(repr(rows).encode()).hexdigest()


def baseline(exe):
    with tempfile.TemporaryDirectory() as d:
        for suffix in ["a", "b"]:
            file = Path(d) / (suffix + ".db")
            for cmd, options in [
                ("new", ["--residents", "8", "--seed", "49000"]),
                ("run", ["--days", "14", "--mind", "mock", "--parallel", "0"]),
            ]:
                subprocess.run([exe, cmd, "--db", file, *options], cwd=ROOT, check=True)
            rows, sha = journal(file)
            print(len(rows), sha)
            if sha != EXPECTED:
                raise ValueError("stock journal changed: verify build and pack")
            real = [json.loads(r[4]) for r in rows if r[2] in {"reflected", "action_resolved"}]
            print(json.dumps(real[:2], ensure_ascii=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("exe", type=Path)
    baseline(p.parse_args().exe.resolve())
