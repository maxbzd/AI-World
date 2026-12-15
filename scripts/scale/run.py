#!/usr/bin/env python3
"""From the repo root: python3 scripts/scale/run.py compare > run.jsonl"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
from statistics import median
import struct
import subprocess as sp
import tempfile

import api
from build import BASE, ROOT, build

MIB = 1 << 20
VARIANTS = ("before", "batch", "after")


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def emit(case, **data):
    print(json.dumps(dict(case=case, **data), separators=(",", ":")), flush=True)


def metadata():
    def version(*cmd):
        return sp.check_output(cmd, cwd=ROOT, text=True).strip()
    cpu = next(line.split(":")[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    emit("config", base=BASE, head=version("git", "rev-parse", "HEAD"),
         tree=version("git", "rev-parse", "HEAD^{tree}"),
         rustc=version("rustc", "-V"), cargo=version("cargo", "-V"), os=platform.platform(),
         cpu=cpu, cpus=os.cpu_count(), ram_mib=os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // MIB,
         python=platform.python_version(), profile="release lto=false codegen-units=16",
         sim_threads=1, tokio_workers=1, prefetch=0, budget_mib=512)


@contextlib.contextmanager
def fixture():
    with tempfile.TemporaryDirectory(prefix="scale-world-") as tmp:
        require(shutil.disk_usage(tmp).free >= 1024 * MIB, "reserve at least 1 GiB for a temporary world")
        yield Path(tmp) / "world.db"


def execute(binary, db, days=0, people=50, seed=22001, reopen=False, meter=False):
    flags = ["--reopen"] if reopen else ["--people", str(people), "--seed", str(seed)]
    env = os.environ.copy()
    env.pop("SCALE_METER", None)
    if meter:
        env["SCALE_METER"] = "1"
    proc = sp.run([binary, "--db", db, "--days", str(days), *flags], cwd=ROOT, timeout=600,
                  stdout=sp.PIPE, env=env, text=True)
    data = [json.loads(line) for line in proc.stdout.splitlines()]
    if proc.returncode:
        emit("failure", last=data[-1] if data else None, seed=seed, people=people, days=days)
        proc.check_returncode()
    require(data[-1].get("day", 0) == days, "partial simulation")
    return data


def audit(db):
    """Frame all 5 columns unambiguously, including NULL, raw payload bytes and seq."""
    events = hashlib.sha256()
    decisions = hashlib.sha256()
    counts = {}
    with contextlib.closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        sql = "SELECT seq,t,kind,subject,CAST(payload AS BLOB) FROM events ORDER BY seq"
        for seq, t, kind, subject, payload in conn.execute(sql):
            counts[kind] = counts.get(kind, 0) + 1
            label = kind.encode()
            header = struct.pack("<qq?qII", seq, t, subject is None, subject or 0, len(label), len(payload))
            for h in (events, decisions) if kind in {"reflected", "action_resolved"} else (events,):
                h.update(header)
                h.update(label)
                h.update(payload)
    return {"events_sha256": events.hexdigest(), "decisions_sha256": decisions.hexdigest(), "counts": counts}


def replay(bins, db, state, variants=VARIANTS):
    """One OS cold-cache *hint* per variant and two warm passes, all fresh processes."""
    samples = {name: [] for name in variants}
    for repeat in range(3):
        order = variants[repeat:] + variants[:repeat]
        for name in order:
            if repeat == 0:
                with db.open("rb") as f:
                    os.fsync(f.fileno())
                    os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            row, = execute(bins / name, db, reopen=True)
            require(row.pop("state") == state, f"{name} replay mismatch")
            samples[name].append([row["us"], row["peak_kib"]])
    return samples


def paired(bins, people, days, seed, case):
    """Two genuinely simulated histories; compare all readers on the same bytes."""
    ref = None
    samples = None
    for name in (("after", "before") if seed % 2 == 0 else ("before", "after")):
        with fixture() as db:
            rows = execute(bins / name, db, days, people, seed)
            state = rows[-1]["state"]
            proof = audit(db)
            require(state["events"] == sum(proof["counts"].values()), "incomplete history")
            fingerprint = ([r["state"] for r in rows], proof)
            if ref is None:
                ref = fingerprint
                samples = replay(bins, db, state)
            else:
                require(fingerprint == ref, "paired worlds diverged")
            http = api.measure(bins / (name + "-server"), db, state) if case == "year" else None
            emit(case, people=people, days=days, seed=seed, variant=name, rows=rows, proof=proof,
                 file_bytes=db.stat().st_size, http=http)
    emit("replay", suite=case, people=people, days=days, seed=seed, samples=samples)
    return samples


def viewer(bins):
    reference = None
    for name in ("before", "after"):
        for connected in (False, True):
            with fixture() as db:
                initial = execute(bins / name, db, days=31, people=50, seed=22104)[-1]["state"]
                trace = api.observe(bins / (name + "-server"), db, connected)
                restored = execute(bins / name, db, reopen=True)[0]["state"]
                proof = audit(db)
                require(restored["world"] == trace["digest"], "reopened state differs from API")
                if connected:
                    require(trace["streamed"] == restored["events"] - initial["events"], "WS lost the tail")
                result = (trace["stats"], restored, proof)
                if reference is None:
                    reference = result
                require(result == reference, "viewer or replay changed decisions")
                emit("viewer", variant=name, connected=connected, **trace, state=restored, proof=proof)


def profile(bins, people):
    with fixture() as db:
        rows = execute(bins / "profile", db, 31, people)
        opened, = execute(bins / "profile", db, reopen=True)
        require(rows[-1]["state"] == opened["state"], "profile replay mismatch")
        proof = audit(db)
    emit("profile", people=people, rows=rows, opened=opened, proof=proof)
    return proof


def meter(bins, people, unmetered):
    with fixture() as db, fixture() as warm:
        binary = bins / "profile"
        cold = execute(binary, db, days=31, people=people, meter=True)
        proof = audit(db)
        require(proof == unmetered, "model metering changed history")
        execute(binary, warm, days=0, people=people, meter=True)
        with contextlib.closing(sqlite3.connect(warm)) as cache:
            cache.execute("ATTACH DATABASE ? AS src", (str(db),))
            cache.execute("INSERT INTO main.llm_calls SELECT * FROM src.llm_calls")
            cache.commit()
            contexts = cache.execute("""
                SELECT kind,count(*),sum(length(CAST(request AS BLOB))),max(length(CAST(request AS BLOB))),
                       sum(length(CAST(response AS BLOB))) FROM main.llm_calls GROUP BY kind ORDER BY kind
            """).fetchall()
        hot = execute(binary, warm, days=31, reopen=True, meter=True)
        require(audit(warm) == proof and cold[-1]["state"] == hot[-1]["state"], "cache changed history")
        for label, data in (("cold", cold), ("warm", hot)):
            def total(metric, index):
                return sum(r["cost"][metric][index] for r in data)
            count, hits = total("requests", 0), total("hits", 0)
            require(count > 0 and (hits == count if label == "warm" else
                    count - hits == sum(c[1] for c in contexts)), "model accounting mismatch")
            emit("meter", people=people, cache=label, requests=count, hits=hits, context_bytes=total("requests", 1),
                 hit_bytes=total("hits", 1), unique=contexts, decisions=proof["decisions_sha256"])


def ratios(samples, variant):
    return [median(x[i] for x in samples[variant]) / median(x[i] for x in samples["before"])
            for i in (0, 1)]


def compare(bins):
    for n in [50, 300, 1000]:
        meter(bins, n, profile(bins, n))
    paired(bins, 1, 0, 22001, "short")
    for n in [50, 300, 1000]:
        paired(bins, n, 365, 22001, "year")
    viewer(bins)
    holdout = [paired(bins, 300, 180, seed, "holdout") for seed in range(22101, 22104)]
    metrics = {}
    for variant in ("batch", "after"):
        pairs = [ratios(row, variant) for row in holdout]
        t, rss = map(median, zip(*pairs))
        metrics[variant] = (t, rss)
        emit("ratios", variant=variant, worlds=len(pairs), median_time=t, median_rss=rss, pairs=pairs)
    t, rss = metrics["after"]
    require(t <= 0.90 and rss <= 0.70, "holdout did not confirm faster, leaner replay")
    # A fresh full year at the UI ceiling; never part of tuning or threshold selection.
    paired(bins, 1000, 365, 22106, "stress")


def smoke(bins):
    """Relative speed needs a paired job; this small Linux check also catches the original RSS spike."""
    with fixture() as db:
        binary = bins / "after"
        for arg, value in (("--people", "0"), ("--people", "1001"), ("--days", "366")):
            invalid = sp.run([binary, "--db", db, arg, value], cwd=ROOT, capture_output=True, timeout=30)
            require(invalid.returncode == 2 and not db.exists(), "invalid range started a world")
        limited = sp.run([binary, "--db", db.with_name("limited.db"), "--days", "365", "--budget-mib", "1"],
                         cwd=ROOT, capture_output=True, timeout=30)
        require(limited.returncode and b"disk budget exceeded" in limited.stderr, "ignored disk budget")
        rows = execute(binary, db, days=90, people=300)
        state = rows[-1]["state"]
        proof = audit(db)
        require(state["portraits"] >= 300 and state["events"] >= 20000, "incomplete histories")
        require(proof["counts"].get("action_resolved", 0) > 0, "no actions")
        samples = replay(bins, db, state, ("after",))["after"]
        require(audit(db) == proof, "read cursor rewrote the log")
        require(median(row[1] for row in samples) <= 64 * 1024, "replay RSS exceeded 64 MiB")
        # Negative control on the disposable copy: whitespace leaves JSON semantics unchanged
        # but must invalidate even the decision fingerprint. Then reject a malformed tail.
        with contextlib.closing(sqlite3.connect(db)) as conn:
            conn.execute("UPDATE events SET payload=payload||' ' WHERE seq="
                         "(SELECT min(seq) FROM events WHERE kind='reflected')")
            conn.commit()
            changed = audit(db)
            for key in ("events_sha256", "decisions_sha256"):
                require(proof[key] != changed[key], f"{key} missed a byte change")
            conn.execute("UPDATE events SET payload='{' WHERE seq=(SELECT max(seq) FROM events)")
            conn.commit()
            bad = sp.run([binary, "--db", db, "--reopen", "--days", "0"], cwd=ROOT, timeout=60,
                         text=True, capture_output=True)
            require(bad.returncode and "corrupt event payload" in bad.stderr, "accepted a corrupt tail")
        emit("smoke", state=state, proof=proof, samples=samples, negative_controls=6)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("compare", "smoke"))
    args = parser.parse_args()
    metadata()
    with tempfile.TemporaryDirectory(prefix="scale-bin-") as tmp:
        bins = Path(tmp)
        if args.suite == "smoke":
            build("after", bins)
            smoke(bins)
        else:
            # Check the optional protocol client and the original git object before building.
            from websockets.sync.client import connect
            require(callable(connect), "install websockets 16 for the local viewer")
            sp.run(["git", "cat-file", "-e", BASE + "^{commit}"], cwd=ROOT, check=True)
            for name in ("profile", *VARIANTS):
                build(name, bins)
            compare(bins)


if __name__ == "__main__":
    main()
