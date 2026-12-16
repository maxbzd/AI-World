#!/usr/bin/env python3
"""One local experiment, no network, persistent profiles or player data.

Run at repository root with three binaries: untouched R6, candidate CLI and
the attention95 example. stdout contains independently verifiable JSONL.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path


def run(*args):
    # Linux wait4 gives this process's peak rather than a running maximum
    # of all previous worlds. Include startup and reopening in wall_ms.
    with tempfile.TemporaryFile() as output:
        start = time.perf_counter_ns()
        proc = subprocess.Popen(args, stdout=output)
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, args)
        output.seek(0)
        return output.read().decode(), {
            "wall_ms": round(elapsed, 2),
            "cpu_ms": round((usage.ru_utime + usage.ru_stime) * 1000, 2),
            "rss_kib": usage.ru_maxrss,
        }


def inspect(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        events = list(db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))
        meta = dict(db.execute("SELECT key,value FROM meta"))
        assert events and list(range(1, len(events) + 1)) == [r[0] for r in events]
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    return meta, events


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, separators=(",", ":")).encode()).hexdigest()


def vanilla(exe, db, seed, days):
    run(exe, "new", "--db", db, "--seed", str(seed), "--residents", "24")
    _, timing = run(exe, "run", "--db", db, "--days", str(days), "--mind", "mock")
    snapshot = inspect(db)
    assert int(snapshot[0]["now"]) == 1440 * days
    assert not any(e[2] == "attention" for e in snapshot[1])
    return snapshot, timing


def compare(args, tmp, seed):
    runs = {}
    for label in (["base", "stock"] if seed % 2 else ["stock", "base"]):
        runs[label] = vanilla(getattr(args, label), tmp / label, seed, 8)
    assert runs["base"][0] == runs["stock"][0], f"OFF mismatch: {seed}"
    trials = {}
    for label in (["a", "b", "repeat"] if seed % 2 else ["b", "a", "repeat"]):
        db = tmp / label
        text, timing = run(args.runner, "on" if label == "b" else "off", db, str(seed))
        row = json.loads(text)
        snapshot = inspect(db)
        assert len(snapshot[1]) == row["events"] and row["now"] == 8 * 1440
        assert row["setup_minutes"] > 0 and row["purchases_minor"] > 0
        trials[label] = snapshot, row, timing
    assert trials["a"][0] == trials["repeat"][0], f"A/A journal mismatch: {seed}"
    a, b = trials["a"], trials["b"]
    assert (b[1]["allowed"] + b[1]["declined"], b[1]["delivery"]) == (40, 8)
    assert b[1]["reserved_minutes"] == b[1]["allowed"] * 20 <= 480
    assert a[1]["purchases_minor"] == b[1]["purchases_minor"]
    assert a[1]["setup_minutes"] == b[1]["setup_minutes"]
    assert not any(e[2] == "attention" for e in a[0][1])
    occupied, endpoints, daily = {}, {}, {}
    for seq, t, kind, who, payload in b[0][1]:
        if kind != "attention":
            continue
        req = json.loads(payload)["record"]["intent"]
        assert (req["expected_revision"], req["expected_minute"], req["actor"]) == (seq - 1, t, who)
        cmd = req["command"]
        if cmd["kind"] != "use":
            continue
        n = cmd["duration_minutes"]
        if cmd["activity"] == "delivery":
            assert n == 0
            continue
        ep = tuple(sorted(cmd["endpoint"].items()))
        assert 0 < n <= 60 and t >= max(occupied.get(who, 0), endpoints.get(ep, 0))
        occupied[who] = endpoints[ep] = t + n
        key = who, t // 1440
        daily[key] = daily.get(key, 0) + n
        assert daily[key] <= 60
    assert sum(daily.values()) == b[1]["reserved_minutes"]

    def ordinary(trial):
        return [r[1:] for r in trial[0][1] if r[2] != "attention"]

    return {
        "seed": seed, "off_equal": True, "aa_equal": True,
        "stock_sha256": fingerprint(runs["stock"][0]),
        "off_events": len(runs["stock"][0][1]),
        "base": runs["base"][1], "stock": runs["stock"][1],
        "aa_sha256": fingerprint(a[0]), "on_sha256": fingerprint(b[0]),
        "ordinary_equal": ordinary(a) == ordinary(b),
        "a": a[1] | a[2], "b": b[1] | b[2],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "stock", "runner"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("group", choices=["dev", "holdout", "fresh", "trace"])
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("require Python assertions")
    if args.group == "trace":
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = root / "old"
            snapshot, _ = vanilla(args.base, original, 95101, 1)
            for task, src in [("trace", "95001"), ("legacy", original)]:
                text, _ = run(args.runner, task, root / task, src)
                rows = [json.loads(line) for line in text.splitlines()]
                assert len(rows) >= 7 and any(r.get("reopen") for r in rows)
                for r in rows:
                    print(json.dumps({"case": task, **r}, sort_keys=True))
            assert inspect(original) == snapshot
        return
    group = {"dev": range(95001, 95004), "holdout": range(95101, 95109),
             "fresh": range(95201, 95205)}[args.group]
    for seed in group:
        with tempfile.TemporaryDirectory() as folder:
            print(json.dumps(compare(args, Path(folder), seed), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()

