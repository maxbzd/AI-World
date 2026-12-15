"""Rebuild, test and replay the complete eight-world debug gate. Linux, Python 3.10+."""
from __future__ import annotations

import argparse
from contextlib import closing
import sqlite3
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import statistics
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent
SEEDS = range(360001, 360009)
WEEKS = 40 + 40 + 12 + 12 + 52


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def build():
    args = ["--locked", "--release"]
    subprocess.run(["cargo", "test", *args], cwd=ROOT, check=True)
    subprocess.run(
        ["cargo", "test", *args, "-p", "aiworld-core", "--test", "initiatives",
         "--test", "initiative_integration", "--test", "discovery", "--test", "intent_planner"],
        cwd=ROOT, check=True,
    )
    subprocess.run(["cargo", "build", *args], cwd=ROOT, check=True)
    metadata = subprocess.check_output(
        ["cargo", "metadata", "--locked", "--format-version", "1", "--no-deps"], cwd=ROOT
    )
    return Path(json.loads(metadata)["target_directory"]) / "release" / "transfer38"


def raw_checks(db, row):
    """Independent SQLite pass: no Rust deserialization, re-encoding or sampling."""
    def read(name, cut):
        uri = (db / (name + ".db")).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            require(conn.execute("PRAGMA quick_check").fetchone() == ("ok",), name)
            events = list(conn.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))
        require(len(events) == cut["last"] and all(n == e[0] for n, e in enumerate(events, 1)), name)
        require(max(e[1] for e in events) <= cut["week"] * 10080, name)
        return events

    prefix = read("prefix", row["prefix"])
    require(prefix == read("control", row["prefix"]), "raw observer mismatch")
    last = row["integrity_no_sharing"]["cuts"][-1]
    cont = read("integrity-a", last)
    require(prefix == cont[:len(prefix)], "fork changed prefix")
    require(cont == read("integrity-b", last), "raw restart mismatch")
    del cont
    stock = read("original", row["stock52"])
    require(prefix[:17] == stock[:17], "raw roster mismatch")
    for log, facts in ((prefix, row["facts"]), (stock, row["stock_facts"])):
        used = set()
        follow = paid = minutes = fees = 0
        for seq, _, kind, who, payload in log:
            if kind != "action_resolved":
                continue
            event = json.loads(payload)
            for a in event["actions"]:
                if not a["ok"]:
                    continue
                op = a["primitive"]
                if (op["kind"] == "follow"
                        and event["intent"].startswith("Хочу следить за новыми работами автора «")):
                    follow += 1
                if op["kind"] != "initiative" or op["action"]["op"] != "adopt":
                    continue
                key = (who, op["action"]["id"])
                require(key not in used, f"duplicate adoption at {seq}")
                used.add(key)
                cash = [(i, d["amount"]) for i, d in a["effects"] if d["type"] == "cash"]
                require(sum(n for _, n in cash) == 0, f"unbalanced adoption at {seq}")
                fee = -sum(n for i, n in cash if i == who)
                fees += fee
                paid += int(fee > 0)
                minutes += a["minutes"]
        native = facts["native"]
        raw = (len(used), paid, minutes, fees, follow)
        attributed = (native["adopted"], native["paid"], native["minutes"],
                      native["paid_minor"], native["confirmed_follows"])
        require(raw == attributed, f"seed {row['seed']}: SQLite {raw} vs attributed {attributed}")


def one(executable: Path, seed: int):
    with tempfile.TemporaryDirectory(prefix="transfer38-") as scratch:
        root = Path(scratch)
        db = root / "world"
        start = time.monotonic()
        with (root / "out").open("wb") as out, (root / "err").open("wb") as err:
            # No inherited AIWORLD switches, tokens or model variables.
            with subprocess.Popen([executable, str(seed), db], stdout=out, stderr=err,
                                  cwd=ROOT, env={"LANG": "C", "TZ": "UTC"}) as child:
                _, status, ru = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.monotonic() - start
        error = (root / "err").read_text()
        require(child.returncode == 0, f"seed {seed}: {error}")
        timings = re.fullmatch(r"open_us=(\d+) verify_us=(\d+)\s*", error)
        require(timings, f"unexpected diagnostics: {error}")
        row = json.loads((root / "out").read_bytes())
        row["choice_archive_sha256"] = hashlib.sha256((db / "local_search.json").read_bytes()).hexdigest()
        total = sum(p.stat().st_size for p in db.iterdir())
        cpu = ru.ru_utime + ru.ru_stime
        raw_checks(db, row)
        cost = dict(seed=seed, wall_s=round(elapsed, 4), cpu_s=round(cpu, 4),
                    cpu_ms_per_week=round(cpu * 1000 / WEEKS, 3), peak_kib=ru.ru_maxrss,
                    temporary_bytes=total, open_ms=int(timings[1])/1000, verify_ms=int(timings[2])/1000)
        require(cost["peak_kib"] < 2 * 1024**2, "2 GiB resident process budget")
        require(total < 8 * 1024**3, "8 GiB archive budget")
        print(seed, "goals", row["facts"]["goals"], "chains", len(row["facts"]["author_chains"]),
              "pair", bool(row["facts"]["pair"]), "cpu_s", cost["cpu_s"], flush=True)
        return row, cost


def gate(rows):
    require([w["seed"] for w in rows] == list(SEEDS), "missing, shuffled or changed debug seeds")
    require(len({w["roster_hash"] for w in rows}) == len(SEEDS), "duplicate world")
    eligible = [w["facts"] for w in rows if w["facts"]["pair"]]
    recovered = sum(p["equivalent_at"] is not None for p in eligible)
    if len(eligible) < 2:
        verdict = "stop: access"
    elif recovered == len(eligible):
        verdict = "stop: independent"
    else:
        verdict = "pass: freeze before evaluation"
    return dict(worlds=len(rows), eligible_worlds=len(eligible), recovered_worlds=recovered, verdict=verdict)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", type=Path, help="write fresh evidence into a new directory instead of comparing")
    args = p.parse_args()
    exe = build()
    rows, costs = [], []
    for seed in SEEDS:
        row, cost = one(exe, seed)
        rows.append(row)
        costs.append(cost)
        require(sum(v["cpu_s"] for v in costs) < 8*3600, "CPU budget")
    decision = gate(rows)
    print(decision)
    print("world-level uncertainty, not an independent random sample:")
    if decision["eligible_worlds"] == 0:
        print(f"0/8; 95% two-sided binomial reference upper {1 - 0.025**(1/len(rows)):.4f}")
    for key in ("cpu_ms_per_week", "peak_kib", "temporary_bytes", "open_ms", "verify_ms"):
        values = [c[key] for c in costs]
        print(f"{key}: median {statistics.median(values):.3f}, max {max(values):.3f}")
    print("World-process CPU (s):", round(sum(c["cpu_s"] for c in costs), 4))
    data = "".join(json.dumps(w, sort_keys=True, separators=(",", ":")) + "\n" for w in rows)
    if args.record:
        args.record.mkdir()
        (args.record / "worlds.ndjson").write_text(data)
        (args.record / "costs.json").write_text(json.dumps(costs, indent=2) + "\n")
    else:
        require(data == (ROOT / "worlds.ndjson").read_text(), "registered observations differ")
        print("8/8 worlds reproduced. Variable costs excluded from equality.")


if __name__ == "__main__":
    main()
