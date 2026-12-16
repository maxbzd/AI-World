"""Recreate old R6 saves only in an empty path. Compare the whole journal, not CLI banners."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from resource import RUSAGE_CHILDREN, getrusage

PILOT = [144001, 144002, 144003, 144004]
HOLDOUT = [144801, 144802, 144803, 144804]


def play(exe, destination, seeds):
    root = Path(destination).resolve()
    root.mkdir()
    for seed in seeds:
        db = root / f"{seed}.db"
        env = dict(os.environ, AIWORLD_SOCIAL="OFF")
        for sub, more in [("new", ["--seed", str(seed), "--residents", "16"]),
                          ("run", ["--days", "7", "--mind", "mock"])]:
            t = time.perf_counter()
            subprocess.run([exe, sub, "--db", db, *more], env=env, check=True,
                           stdout=subprocess.DEVNULL)
            elapsed_ms = round((time.perf_counter()-t)*1000, 2)
        with sqlite3.connect(db.as_uri()+"?mode=ro", uri=True) as cx:
            rows = list(cx.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))
            if not rows or dict(cx.execute("SELECT key,value FROM meta"))["now"] != "10080":
                raise ValueError("empty or unfinished run")
        events = [json.loads(row[4]) for row in rows]
        if not any("kind" in a["primitive"] for e in events for a in e.get("actions",[])):
            raise ValueError("no typed actions")
        buy = [a for ev in events for a in ev.get("actions", [])
               if a.get("primitive",{}).get("kind") == "buy" and a.get("ok")]
        print(json.dumps(dict(seed=seed, events=len(rows),
            sha256=hashlib.sha256(json.dumps(rows,separators=(",",":")).encode()).hexdigest(),
            buy=len(buy), sold=sum(any(e[1]["type"]=="sale" for e in a["effects"]) for a in buy),
            reviews=sum(r[2]=="reputation" for r in rows),
            meetings=sum(1 for ev in events for a in ev.get("actions", [])
                         if a.get("primitive",{}).get("kind")=="meet" and a.get("ok")),
            run_ms=elapsed_ms, peak_kib=getrusage(RUSAGE_CHILDREN).ru_maxrss)), flush=True)


if __name__ == "__main__":
    play(sys.argv[1], sys.argv[2], PILOT if len(sys.argv)==3 else HOLDOUT)
