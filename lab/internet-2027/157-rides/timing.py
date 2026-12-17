"""Diagnose noisy wall time. Same six worlds, same stock seed file, ABBA/BAAB."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import statistics
import subprocess
import tempfile
import time

parser = argparse.ArgumentParser()
parser.add_argument("stock", type=Path)
parser.add_argument("--target", type=Path, default=Path(os.environ.get("CARGO_TARGET_DIR", "target")) / "debug")
args = parser.parse_args()
programs = {"A": args.stock.absolute(), "B": (args.target / "aiworld").absolute()}
env = dict(os.environ, AIWORLD_SOCIAL="OFF")
env.pop("AIWORLD_RIDES", None)

for seed in range(157021, 157027):
    with tempfile.TemporaryDirectory(prefix="timing157-") as temp:
        root = Path(temp)
        source = root / "start.sim"
        subprocess.run([programs["A"], "new", "--db", source, "--seed", str(seed), "--residents", "24"],
                       check=True, stdout=subprocess.DEVNULL, env=env)
        observations, expected = [], None
        order = "ABBA" if seed % 2 else "BAAB"
        for n, mode in enumerate(order):
            save = root / f"{n}.sim"
            shutil.copyfile(source, save)
            exe = str(programs[mode])
            with tempfile.TemporaryFile() as output:
                start = time.perf_counter_ns()
                pid = os.posix_spawn(exe, [exe, "run", "--db", str(save), "--days", "7", "--mind", "mock"],
                                     env, file_actions=[(os.POSIX_SPAWN_DUP2, output.fileno(), fd) for fd in (1, 2)])
                _, code, stats = os.wait4(pid, 0)
                wall = (time.perf_counter_ns() - start) // 1000
                assert code == 0
            db = sqlite3.connect(f"file:{save}?mode=ro", uri=True)
            journal = db.execute("select * from events order by seq").fetchall()
            db.close()
            if expected is None:
                expected = journal
            assert journal == expected
            observations.append([mode, wall, round(1e6 * (stats.ru_stime + stats.ru_utime)), stats.ru_maxrss])
        means = {k: [statistics.mean(r[i] for r in observations if r[0] == k) for i in (1, 2, 3)] for k in programs}
        print(json.dumps({"seed": seed, "events": len(expected), "order": order,
                          "wall_us_cpu_us_rss_kib": observations, "means": means}), flush=True)
