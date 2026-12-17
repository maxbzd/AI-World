"""Generate a stock R6 save and compare the dormant reader on independent copies."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess as sp
import sys
import tempfile

from owner import require
from serve import BIN, ROOT


def rows(db):
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
        return c.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()


def test(stock, changed):
    current = BIN.with_name("aiworld")
    off = os.environ.copy()
    off.pop("AIWORLD_GAMES", None)
    def run(*args, success=True):
        r = sp.run(args, cwd=ROOT, env=off, capture_output=True, text=True)
        require((r.returncode == 0) == success, args, r.stderr[:160])
        return r.stdout if success else r.stderr

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        old = path / "stock.db"
        run(stock, "new", "--db", old, "--seed", "12801", "--residents", "12")
        run(stock, "run", "--db", old, "--days", "14", "--parallel", "0")
        original = rows(old)
        require(len(original) == 168 and not any('"game"' in r[-1] for r in original))
        expected = run(stock, "report", "--db", old)
        hashes = {}
        for i, binary in enumerate([stock, current, current]):
            f = path / f"copy-{i}.db"
            shutil.copyfile(old, f)
            require(expected == run(binary, "report", "--db", f))
            require("off" in run(BIN, "--db", f, "--author", "1", "--work", "1", success=False))
            require(original == rows(f))
            run(binary, "run", "--db", f, "--days", "35", "--parallel", "0")
            hashes[i] = hashlib.sha256(json.dumps(rows(f)).encode()).hexdigest()
        require(len(set(hashes.values())) == 1)
        copy = path / "with-games.db"
        shutil.copyfile(changed, copy)
        before = rows(copy)
        require(any(r[2] == "game_v1" for r in before))
        require("game_v1" in run(stock, "report", "--db", copy, success=False))
        require("game_v1" in run(current, "report", "--db", copy))
        require(before == rows(copy))
        return dict(seed=12801, initial=Counter(row[2] for row in original),
                    digest=expected.splitlines()[0].split()[-1], events_after_35d=hashes,
                    disabled_refused=True, stock_rejects_new_event=True, off_replays_new_event=True)


if __name__ == "__main__":
    print(json.dumps(test(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())))
