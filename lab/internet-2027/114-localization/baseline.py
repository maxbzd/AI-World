"""Run with a fresh working directory; no player saves or network services."""
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

binary, folder, *seeds = sys.argv[1:]
out = Path(folder)
out.mkdir()
for seed in seeds or ["11401", "11402", "11403"]:
    for trial in ("A", "AA"):
        db = out / f"{seed}-{trial}.db"
        for args in (["new", "--residents", "24", "--seed", seed],
                     ["run", "--days", "14", "--mind", "mock", "--parallel", "0"]):
            subprocess.run([binary, *args, "--db", db], check=True, stdout=subprocess.DEVNULL)
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            events = conn.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()
            posts = [effect for _, _, kind, _, raw in events if kind == "action_resolved"
                     for action in json.loads(raw)["actions"] if action["ok"]
                     for _, effect in action["effects"] if effect["type"] == "post"]
            assert posts
            result = dict(seed=seed, events=len(events), posts=len(posts),
                          declared_languages=sum("language" in p for p in posts),
                          declared_regions=sum("region" in p for p in posts),
                          mentions=sum(any(c in p["text"].lower() for c in ["kyiv", "warsaw"]) for p in posts),
                          journal=hashlib.sha256(json.dumps(events).encode()).hexdigest())
            if trial == "A":
                first = result
            else:
                assert result == first
                print(json.dumps(dict(result, identical_repeat=True)))
