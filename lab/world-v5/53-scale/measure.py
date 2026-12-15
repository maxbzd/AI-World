"""Linux R6 scale matrix. Times: microseconds unless specified; all disk sizes: bytes."""
from collections import Counter
from contextlib import closing
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import sqlite3
import struct
import subprocess as sp
from tempfile import TemporaryDirectory
import time

from build import ROOT, BASE
from desktop import check

MIB = 1 << 20


def available():
    lines = Path("/proc/meminfo").read_text().splitlines()
    return int(next(x.split()[1] for x in lines if x.startswith("MemAvailable:"))) // 1024


def limits():
    for param, bound in ((resource.RLIMIT_AS, 1536 * MIB),
                         (resource.RLIMIT_FSIZE, 384 * MIB),
                         (resource.RLIMIT_CORE, 0)):
        _, hard = resource.getrlimit(param)
        resource.setrlimit(param, (bound if hard == resource.RLIM_INFINITY else min(hard, bound), hard))


def emit(**row):
    print(json.dumps(row, separators=(",", ":"), sort_keys=True), flush=True)


def audit(db):
    """Hash all ordered columns, not a JSON projection (same framing as scale #22)."""
    events, decisions = hashlib.sha256(), hashlib.sha256()
    counts, actions = Counter(), Counter()
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as c:
        check(c.execute("PRAGMA quick_check").fetchall() == [("ok",)], "SQLite integrity")
        check(not c.execute("SELECT 1 FROM llm_calls LIMIT 1").fetchone(), "unexpected LLM cache")
        sql = "SELECT seq,t,kind,subject,CAST(payload AS BLOB) FROM events ORDER BY seq"
        for i, (seq, t, kind, who, payload) in enumerate(c.execute(sql), 1):
            check(seq == i, "non-contiguous sequence")
            counts[kind] += 1
            label = kind.encode()
            header = struct.pack("<qq?qII", seq, t, who is None, who or 0, len(label), len(payload))
            for h in (events, decisions) if kind in {"reflected", "action_resolved"} else (events,):
                h.update(header)
                h.update(label)
                h.update(payload)
            if kind == "action_resolved":
                for action in json.loads(payload)["actions"]:
                    actions[action["primitive"]["kind"] + (":ok" if action["ok"] else ":no")] += 1
    check(counts["reflected"] and counts["action_resolved"] and actions, "empty decisions")
    return dict(events=events.hexdigest(), decisions=decisions.hexdigest(),
                counts=counts, actions=actions)


def launch(binary, db, n, seed, days=31, reopen=False):
    cmd = [binary, "--db", db, "--days", str(days), "--budget-mib", "512"]
    cmd += ["--reopen"] if reopen else ["--seed", str(seed), "--people", str(n)]
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
    start = time.monotonic()
    rows = []
    with (db.parent / "out").open("w+") as stream, sp.Popen(
            cmd, cwd=ROOT, stdout=stream, env=env, preexec_fn=limits) as proc:
        try:
            while proc.poll() is None:
                check(time.monotonic() - start < 180, "time budget")
                check(shutil.disk_usage(db.parent).free >= 128 * MIB, "disk reserve")
                time.sleep(.1)
            check(proc.returncode == 0, f"engine exited {proc.returncode}")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            stream.seek(0)
            for line in stream:
                rows.append(json.loads(line))
            emit(checkpoint=rows[-1].get("day", 0) if rows else None, status=proc.returncode,
                 variant=binary.name, n=n, seed=seed, reopen=reopen)
    check(len(rows) == days + 1, "short run")
    check(rows[0]["phase"] == ("open" if reopen else "create"), "wrong command")
    for day, row in enumerate(rows):
        check(row.get("day", 0) == day and row["db_bytes"] <= 512 * MIB, "day/disk")
        check(row["peak_kib"] is not None, "Linux VmHWM required")
        if day:
            check(row["timers"]["save"][0] == 1, "expected one save per day")
    return rows


def trial(binary, parent, n, seed, days=31):
    disk = shutil.disk_usage(parent).free // MIB
    ram = available()
    emit(start=binary.name, base=BASE, n=n, seed=seed, disk_mib=disk, ram_mib=ram)
    check(disk >= 640 and ram >= (1024 if n == 3000 else 512), "insufficient headroom")
    with TemporaryDirectory(dir=parent) as tmp:
        db = Path(tmp).resolve() / "world.db"
        rows = launch(binary, db, n, seed, days)
        hist = audit(db)
        states = [r["state"] for r in rows if r["state"] is not None]
        check(states[0]["population"] == states[0]["portraits"] == n, "bad roster")
        check(states[-1]["now"] == 1440 * days and states[-1]["seed"] == seed, "clock or seed")
        check(states[-1]["events"] == sum(hist["counts"].values()), "lost events")
        opened, = launch(binary, db, n, seed, 0, True)
        check(opened["state"] == states[-1], "replay drift")
        check(audit(db) == hist, "reader changed history")
        timers = Counter()
        for row in rows[1:]:
            timers.update({k: v[1] for k, v in row["timers"].items()})
        result = dict(n=n, seed=seed, variant=binary.name,
                      create_us=rows[0]["us"], open_us=opened["us"],
                      open_kib=opened["peak_kib"], live_kib=rows[-1]["peak_kib"],
                      file_bytes=db.stat().st_size, peak_bytes=max(r["db_bytes"] for r in rows),
                      scan_ns=opened["scan_ns"], cumulative_us=[r["us"] for r in rows[1:]],
                      save_ns=[r["timers"]["save"][1] for r in rows[1:]],
                      timers_ns=timers, states=states, proof=hist)
        emit(**result)
        return result


def compatible(a, b):
    for key in ("n", "seed", "states", "proof"):
        check(a[key] == b[key], f"mismatch in {key}: {a['n']}/{a['seed']}")


def guard(pilot):
    # From one month with 1,000, allow 2x slack on proportional RSS/disk growth.
    mem = 6 * max(pilot["live_kib"], pilot["open_kib"]) / 1024
    disk = 6 * pilot["peak_bytes"] / MIB
    emit(estimate_3000=dict(rss_mib=mem, disk_mib=disk))
    check(mem < min(1200, available() - 256) and disk < 384, "3,000 over pilot budget")


def matrix(folder, sizes, seeds, variants):
    for seed in seeds:
        for n in sizes:
            first = None
            order = variants if seed % 2 else variants[::-1]
            if n == 3000:
                check(1000 in sizes and sizes.index(1000) < sizes.index(3000), "first measure 1000")
                guard(pilot)
            for name in order:
                row = trial(folder / name, folder, n, seed)
                if first is None:
                    first = row
                    if n == 1000:
                        pilot = row
                else:
                    compatible(first, row)
            emit(verified=order, n=n, seed=seed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path, help="scratch folder with the built engines")
    cli.add_argument("--sizes", type=int, nargs="+", choices=[150, 500, 1000, 3000],
                     default=[150, 500, 1000, 3000])
    cli.add_argument("--seeds", type=int, nargs="+", default=[53001])
    cli.add_argument("--variants", nargs="+", choices=["a", "profile", "b", "c"], default=["a", "a"])
    args = cli.parse_args()
    matrix(args.folder.resolve(), args.sizes, args.seeds, args.variants)
