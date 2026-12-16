"""Run only on fresh synthetic worlds. Linux / Python >=3.10, no packages."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time

if not __debug__:
    raise RuntimeError("Run without -O: acceptance assertions are required")


def run(exe, *args, parse=True, fail=False):
    env = os.environ.copy()
    env.pop("AIWORLD_SOCIAL", None)
    start = time.perf_counter_ns()
    with tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as err:
        with subprocess.Popen([exe, *map(str, args)], env=env, stdout=log, stderr=err) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = (time.perf_counter_ns() - start) // 1000
        err.seek(0)
        problem = err.read().decode()
        if fail:
            assert child.returncode > 0 and "Журнал" in problem, (child.returncode, problem)
            return
        assert child.returncode == 0, (exe, child.returncode, problem)
        log.seek(0)
        result = json.load(log) if parse else {}
        return dict(result, wall_us=elapsed, peak_rss_kib=usage.ru_maxrss)


def events(db):
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    try:
        assert con.execute("pragma quick_check").fetchall() == [("ok",)]
        rows = con.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
        now = int(con.execute("select value from meta where key='now'").fetchone()[0])
        assert len(rows) > 0 and [r[0] for r in rows] == list(range(1, len(rows) + 1))
        return now, rows
    finally:
        con.close()


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def joint(args, folder, seed, stock):
    trials = []
    for mode in ("fresh", "old"):
        reps = []
        for trial in (1, 2):
            db = folder / f"{mode}{trial}.db"
            result = run(args.joint, db, seed, mode)
            now, rows = events(db)
            if mode == "old":
                assert rows[:len(stock)] == stock
            assert (now, len(rows)) == (result["now"], result["after_day"])
            assert now == result["start"] + 1440
            assert result["target_ref"]["world_id"] == result["world_id"]
            assert result["cache_after_hide"] == 2 and result["refreshed"] == 0
            assert (result["local_room_hits"], result["global_room_hits"]) == (1, 0)
            for key, kind in [("publish_seq", "social_v7"), ("hide_seq", "boundary_v7"),
                              ("edit_seq","social_v7"), ("editor_seq", "social_v7"), ("revoke_seq", "social_v7"),
                              ("forward_seq", "boundary_v7"), ("room_revoke_seq", "boundary_v7")]:
                row = rows[result[key]-1]
                assert row[2] == kind and row[1] == result["start"], (key, row[:3])
            result["journal"] = digest(rows)
            if reps:
                assert result["digest"] == reps[0]["digest"]
                assert result["journal"] == reps[0]["journal"]
            reps.append(result)
        trials.append(reps[0])
    return trials


def check(args, seed):
    folder = args.out / str(seed)
    folder.mkdir()
    stock = run(args.stock, folder / "stock.db", seed, 24, 14, parse=False)
    now, rows = events(folder / "stock.db")
    stock.update(journal=digest(rows), records=len(rows), now=now)
    assert now == 20160
    runs = {}
    for mode in ("off", "new", "copy", "repeat"):
        result = run(args.policy, folder / mode, seed, "new" if mode == "repeat" else mode)
        assert result["revision"] == len(rows)
        assert events(folder / mode / "world.db") == (now, rows)
        if mode == "off":
            assert result["opened"] == 0
        else:
            assert result["opened"] > 0 and result["reads"] == 1000
            first = result["first"]
            event = rows[first["source_seq"]-1]
            assert event[2] == "action_resolved" and first["at_minute"] == event[1]
            assert first["resolution_ok"]
            assert any(d["type"] == "post" and d["id"] == first["post_id"]
                       for a in json.loads(event[4])["actions"] for _, d in a["effects"])
        runs[mode] = result
    for key in ("digest", "wallet_sum", "residents", "now"):
        assert len({r[key] for r in runs.values()}) == 1
    assert runs["new"]["first"] == runs["copy"]["first"] == runs["repeat"]["first"]
    # Truncate only a synthetic copy to check R6's normal replay refusal.
    broken = folder / "broken"
    broken.mkdir()
    shutil.copyfile(folder / "stock.db", broken / "stock.db")
    con = sqlite3.connect(broken / "stock.db")
    try:
        with con:
            con.execute("delete from events where seq=?", (len(rows),))
    finally:
        con.close()
    run(args.policy, broken / "reopen", seed, "copy", fail=True)
    return dict(seed=seed, stock=stock, runs=runs, truncated_copy_rejected=True,
                joint=joint(args, folder, seed, rows) if args.joint else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("stock", "policy", "joint", "out"):
        parser.add_argument("--"+key, type=lambda v: Path(v).resolve(), required=key != "joint")
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    args.out.mkdir()
    for seed in ([96041, 96073] if args.holdout else [96001]):
        print(json.dumps(check(args, seed), ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
