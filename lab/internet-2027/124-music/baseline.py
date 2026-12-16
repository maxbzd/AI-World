"""Run stock and OFF against fresh synthetic profiles. JSON Lines, no private data."""
import hashlib
import json
import re
import resource
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter
import os

def cli(binary, db, command, *args, env=None):
    return subprocess.check_output(
        [binary, command, "--db", db, *map(str, args)],
        text=True,
        env={**os.environ, "AIWORLD_MUSIC": "0", **(env or {})},
    )


def measure(binary, db, seed):
    cli(binary, db, "new", "--seed", seed, "--residents", 36)
    begin = perf_counter()
    cli(binary, db, "run", "--months", 5, "--parallel", 0)
    duration = perf_counter() - begin
    report = cli(binary, db, "report", "--sample", 0)
    digest = re.search("Слепок состояния: ([0-9a-f]{16})", report)[1]
    songs, albums, finished = set(), set(), set()
    journal = hashlib.sha256()
    n = revenue = music = 0
    with sqlite3.connect(db) as c:
        for n, t, kind, subject, payload in c.execute("SELECT * FROM events ORDER BY seq"):
            journal.update(f"{n}|{t}|{kind}|{subject}|{payload}\n".encode())
            if kind == "action_resolved":
                for action in json.loads(payload)["actions"]:
                    for actor, effect in action["effects"]:
                        if action["ok"] and effect["type"] == "start_work":
                            w = effect["work"]
                            if w["kind"] in ("song", "album"):
                                (songs if w["kind"] == "song" else albums).add((actor, w["id"]))
            elif kind == "work_monthly":
                e = json.loads(payload)
                key = e["id"], e["work"]
                if key in songs:
                    if e.get("finished_quality") is not None:
                        finished.add(key)
                    revenue += e["income_minor"]
            elif kind == "music":
                music += 1
    assert n > 37 and music == 0
    return dict(seed=seed, residents=36, months=5, events=n, journal=journal.hexdigest(),
                digest=digest, song_starts=len(songs), album_starts=len(albums),
                finished_songs=len(finished), song_takings_minor=revenue,
                music_events=music, run_ms=round(duration * 1000, 3),
                child_hwm_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


if __name__ == "__main__":
    assert __debug__ and len(sys.argv) > 2
    for seed in map(int, sys.argv[2:]):
        with tempfile.TemporaryDirectory() as path:
            print(json.dumps(measure(Path(sys.argv[1]).resolve(), Path(path)/"world.db", seed)),
                  flush=True)
