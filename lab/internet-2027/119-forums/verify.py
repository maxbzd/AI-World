#!/usr/bin/env python3
"""Headless owner path, fictional residents only. No editing any DB."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import sqlite3
import statistics
import subprocess
from time import perf_counter

if not __debug__:
    raise RuntimeError("Run normally; assertions check acceptance.")


def run(binary, db, *args, payload=None, fail=False):
    proc = subprocess.run([binary, "--db", db, *args] if binary.name == "aiworld-forums"
                          else [binary, args[0], "--db", db, *args[1:]],
                          input=None if payload is None else json.dumps(payload),
                          text=True, capture_output=True, timeout=120,
                          env={**os.environ, "AIWORLD_FORUMS": "1"
                               if binary.name == "aiworld-forums" and payload is not False else "0"})
    assert (proc.returncode == 0) != fail, (args, proc.returncode, proc.stderr[:256])
    return proc.stdout


def rows(db, normalize=False):
    # Compare every row of R6, not SQLite's private WAL representation.
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        data = con.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()
        clock = con.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0]
    events = []
    for seq, t, kind, subject, raw in data:
        if normalize and kind == "forum_v1":
            obj = json.loads(raw)
            obj["record"]["request"]["world_id"] = "<host-save>"
            raw = json.dumps(obj, ensure_ascii=False, sort_keys=True)
        events.append((seq, t, kind, subject, raw))
    return clock, events


def elapsed(binary, db):
    t = perf_counter()
    run(binary, db, "run", "--days", "7", "--parallel", "0")
    return round((perf_counter() - t) * 1000, 3)


def trial(args, folder, seed, tag, check):
    db = folder / (tag + ".db")
    exe = args.bin_dir / "aiworld"
    forums = args.bin_dir / "aiworld-forums"
    run(exe, db, "new", "--seed", str(seed), "--residents", "32")
    clock, initial = rows(db)
    ids = [obj["id"] for _, _, kind, _, payload in initial if kind == "born"
           and (obj := json.loads(payload))["born"] <= int(clock) - 19 * 365 * 1440]
    assert len(ids) >= 11
    world = json.loads(run(forums, db))["world_id"]
    rev = initial[-1][0]
    minute = int(clock)
    index = 0
    minutes = 0
    minor = 0
    latency = []

    def apply(who, payload, replay=False):
        nonlocal rev, index, minutes, minor
        index += 1
        cmd = dict(world_id=world, request_id=f"q{index}", expected_revision=rev,
                   expected_minute=minute, actor=ids[who], payload=payload)
        flags = ("--stdin", "--resident", str(ids[who]), "--intervene")
        start = perf_counter()
        receipt = json.loads(run(forums, db, *flags, payload=cmd))
        latency.append((perf_counter() - start) * 1000)
        assert receipt["accepted"] and receipt["amount_minor"] == 0, (cmd, receipt)
        assert receipt["event_ids"] == [rev + 1] and not receipt["replayed"]
        minutes += receipt["cost_minutes"]
        minor += receipt["amount_minor"]
        rev = receipt["revision"]
        if replay:
            again = json.loads(run(forums, db, *flags, payload=cmd))
            assert again == dict(receipt, replayed=True)
        return rev

    def view(query, who=None, fail=False):
        viewer = [] if who is None else ["--resident", str(ids[who])]
        cmd = dict(world_id=world, query=query)
        data = run(forums, db, "--stdin", *viewer, payload=cmd, fail=fail)
        if fail:
            assert not data
        else:
            assert json.loads(data)["revision"] == rev
            return json.loads(data)["data"]

    section = apply(0, dict(kind="create", service="reddit", title="Клуб мастерской",
                            rules=dict(text="Указывайте доставку", voting=True, members_only=False)))
    units, unit, delivery = 2 + seed % 11, 3610 + seed % 201, 300 + seed % 97
    total = unit * units + delivery
    thread = apply(1, dict(kind="ask", section=section, text="Заказ: сколько с доставкой?",
                           batch=dict(units=units, unit_minor=unit, delivery_minor=delivery)))
    case = (seed - 1) % 4
    claims = [total - delivery, total if case != 3 else total + delivery]
    if case % 2:
        claims.reverse()
    posts = [apply(i + 2, dict(kind="reply", parent=thread, text=f"Заказ: {claim}", total_minor=claim))
             for i, claim in enumerate(claims)]
    top = (0, 1, 1, 0)[case]
    picked = (1, 1, 0, 1)[case]
    for actor in [4, 5, 6]:
        apply(actor, dict(kind="vote", target=posts[top], value=1))
    run(exe, db, "run", "--minutes", "15", "--parallel", "0")
    header = json.loads(run(forums, db))
    rev, minute = header["revision"], header["at_minute"]
    apply(1, dict(kind="accept", thread=thread, reply=posts[picked]))
    query = dict(kind="open", thread=thread, archive=False, order="top")
    public = view(query)
    assert public["replies"][0]["id"] == posts[top]
    assert public["question"]["accepted_reply"] == posts[picked]
    assert public["replies"][0]["score"] == 3 and public["replies"][1]["score"] == 0
    search = dict(kind="search", service="reddit", text="ЗАКАЗ", order="new")
    assert len(view(search)["hits"]) == 3
    evidence = []
    if check:
        for i, reply in enumerate(posts):
            for j, method in enumerate(["line", "sum"]):
                actor = 7 + i * 2 + j
                proof = apply(actor, dict(kind="verify", reply=reply, method=method), replay=(j == 0))
                note = view(dict(kind="mine", reply=reply), actor)
                assert note["proof_seq"] == proof and note["computed_minor"] == total
                assert note["agrees"] == (claims[i] == total)
                assert note["minutes"] == 30 and note["method"] == method
                evidence.append(dict(actor=ids[actor], **note))
        assert view(query) == public
    apply(0, dict(kind="moderate", thread=thread, status="closed"))
    assert view(search)["hits"] == []
    view(query, fail=True)
    if check:
        view(dict(kind="mine", reply=posts[0]), 7, fail=True)
    end = rows(db, True)
    assert end[1][-1][0] == rev
    records = [json.loads(raw)["record"] for _, _, kind, subject, raw in end[1] if kind == "forum_v1"]
    assert sum(rec["cost_minutes"] for rec in records) == minutes
    assert len(records) == index
    for row in evidence:
        rec = json.loads(end[1][row["proof_seq"] - 1][-1])["record"]
        assert rec["request"]["actor"] == row["actor"] and rec["at"] == row["at_minute"]
        assert rec["proof"]["practice"]["entry"]["subject"] == row["skill"]
    turn_ms = elapsed(exe, db)
    final = rows(db, True)
    return dict(scope=world, case=case, top_ok=claims[top] == total, accepted_ok=claims[picked] == total,
                correct_available=total in claims, amounts=claims, expected=total, thread=thread,
                proof=evidence, entries=index, minutes=minutes, minor=minor, ms=turn_ms, db_bytes=db.stat().st_size,
                journal_sha256=hashlib.sha256(repr(final).encode()).hexdigest(),
                operation_p50_ms=round(statistics.median(latency), 2)), final


def measure(args, seed):
    folder = args.out / str(seed)
    folder.mkdir()
    exe = args.bin_dir / "aiworld"
    forums = args.bin_dir / "aiworld-forums"
    stock = folder / "stock.db"
    run(args.stock, stock, "new", "--seed", str(seed), "--residents", "32")
    before = elapsed(args.stock, stock)
    baseline = rows(stock)
    assert not any(k == "forum_v1" for _, _, k, _, _ in baseline[1])
    off_ms = []
    for n in range(2):
        db = folder / f"off-{n}.db"
        run(exe, db, "new", "--seed", str(seed), "--residents", "32")
        off_ms.append(elapsed(exe, db))
        assert baseline == rows(db)
    run(forums, stock, payload=False, fail=True)
    assert json.loads(run(forums, stock))["revision"] == len(baseline[1])
    assert baseline == rows(stock)
    control, _ = trial(args, folder, seed, "control", False)
    first, log1 = trial(args, folder, seed, "first", True)
    second, log2 = trial(args, folder, seed, "again", True)
    assert len(set(x.pop("scope") for x in [first, control, second])) == 3
    assert log1 == log2 and first["proof"] == second["proof"]
    assert first["minutes"] - control["minutes"] == 120
    return dict(seed=seed, old_events=len(baseline[1]), stock_ms=before, off_ms=off_ms,
                control_ms=control["ms"], control_bytes=control["db_bytes"],
                repeat_ms=second["ms"], rss_children_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                **first)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stock", type=Path)
    p.add_argument("bin_dir", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--holdout", action="store_true")
    args = p.parse_args()
    args.out.mkdir()
    for seed in range(11951, 11959) if args.holdout else range(11901, 11905):
        print(json.dumps(measure(args, seed), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
