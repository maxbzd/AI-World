"""R6 matched controls; all test saves are new and temporary. Linux wait4 RSS."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess as sp
import sys
import tempfile
import time

from owner import Demo, NoFreeSlot, PLAY, ex, start, journal, require
from serve import BIN, ROOT, cli

STOCK = Path(sys.argv[1]).resolve()
CURRENT = BIN.with_name("aiworld")


def inspect(db, boundary, author, player):
    h, counts = hashlib.sha256(), Counter()
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        for seq, t, k, subj, body in conn.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
            if k == "game_v1":
                r = json.loads(body)
                r["record"]["request"]["world_id"] = "COPY"
                body = json.dumps(r, separators=(",", ":"))
            h.update(json.dumps([seq, t, k, subj, body]).encode() + b"\n")
            if seq <= boundary:
                continue
            counts["events"] += 1
            row = json.loads(body)
            if k == "game_v1":
                rec = row["record"]
                counts["commands"] += 1
                counts["charged_minor"] += rec["result"]["amount_minor"]
                counts["game_minutes"] += rec["result"]["cost_minutes"]
            elif k == "work_monthly" and row["id"] == author and row["work"] == 1:
                counts["estimated_minor"] += row["income_minor"]
            for action in [row, *row.get("actions", [])]:
                for actor, effect in action.get("effects", []):
                    if effect.get("type") != "life":
                        continue
                    rec = effect["record"]
                    if rec.get("change") == "calendar" and rec.get("attended"):
                        counts["attendance_records"] += 1
                    if rec.get("change") == "session" and actor == player:
                        counts["ordinary_records"] += 1
                        counts["ordinary_minutes"] += rec["entry"]["minutes"]
    return {"sha256": h.hexdigest(), **counts}


def run_days(binary, db, days):
    cmd = [binary, "run", "--db", db, "--days", str(days), "--parallel", "0"]
    start = time.perf_counter_ns()
    proc = sp.Popen(cmd, stdout=sp.DEVNULL, cwd=ROOT)
    _, status, ru = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    require(proc.returncode == 0, binary, status)
    return {"ms": round((time.perf_counter_ns() - start) / 1e6, 2), "rss_kib": ru.ru_maxrss}


def replay(d, trace):
    view = d.get(None)
    now = view["now_minute"]
    for _, t, record in trace:
        q = record["record"]["request"].copy()
        if t > now:
            ex(d.db, "advance", t - now)
            now = t
        q["world_id"] = view["world_id"]
        r = cli(d.db, d.owner, q["actor"], request=q)
        require(r["accepted"] and r["reason"] == "applied", r)
        for field in ("amount_minor", "cost_minutes", "verdict"):
            require(r[field] == record["record"]["result"][field])


def compare(directory, seed):
    db = directory / "month-nine.db"
    a, b, c = start(db, seed)
    d0 = Demo(db, a, b, c)
    t0 = d0.get(None)
    require(t0["page"] is None)
    boundary = t0["revision"]
    equal_at = t0["now_minute"] + 35 * 1440
    files = {v: directory / (v + ".db") for v in ("stock", "off", "off2", "B", "B2")}
    for f in files.values():
        shutil.copyfile(db, f)
    for mode in ("stock", "off", "off2"):
        run_days(STOCK if mode == "stock" else CURRENT, files[mode], 35)
    route_time = time.perf_counter_ns()
    # A non-completion is a measured outcome, not a reason to pick a different
    # actor or seed. Verify the real denial and continue both copies anyway.
    d = Demo(files["B"], a, b, c)
    blocked = None
    try:
        result = d.route()
    except NoFreeSlot as err:
        _, actor, phase = err.args
        require(actor == b and phase in ("trial", "play"))
        action = dict(kind="trial", moves=[0]) if phase == "trial" else PLAY
        initial = ex(files["B"], "stats")
        denial, _ = d.do(actor, action, False)
        require(denial["reason"] in ("busy", "unavailable") and not denial["event_refs"])
        require(denial["cost_minutes"] == denial["amount_minor"] == 0)
        require(initial == ex(files["B"], "stats"))
        current = d.get(None)["page"]
        blocked = dict(phase=phase, actor=actor, at=initial["now"], reason=denial["reason"],
                       version=current["version"], daily_checks=15)
        result = dict(public=current, commands=d.log)
    route_ms = round((time.perf_counter_ns() - route_time) / 1e6, 2)
    trace = journal(files["B"])
    replay(Demo(files["B2"], a, b, c), trace)
    for mode in ("B", "B2"):
        left = equal_at - ex(files[mode], "stats")["now"]
        require(left > 0, left)
        ex(files[mode], "advance", left)
    order = list(files)
    if seed % 2:
        order.reverse()
    samples = {m: run_days(STOCK if m == "stock" else CURRENT, files[m], 30) for m in order}
    rows = {m: inspect(f, boundary, a, b) for m, f in files.items()}
    require(rows["stock"] == rows["off"] == rows["off2"], rows)
    require(rows["B"] == rows["B2"], rows)
    require(rows["B"].get("estimated_minor", 0) == 0)
    if blocked is None:
        require(rows["B"]["game_minutes"] == 70 and rows["B"]["charged_minor"] == 24690)
    else:
        reached = (blocked["phase"], blocked["version"])
        cost, paid = {("trial", 1): (0, 0), ("play", 1): (10, 24690),
                      ("play", 2): (40, 24690)}[reached]
        require(rows["B"]["game_minutes"] == cost and rows["B"]["charged_minor"] == paid)
    for db2 in files.values():
        require(ex(db2, "stats")["now"] == equal_at + 30 * 1440)
    expired = Demo(files["B"], a, b, c).get(None)["page"]["store"]
    require(expired["active_7d"] == 0 and expired["buyers"] == result["public"]["store"]["buyers"])
    return dict(seed=seed, author=a, player=b, other=c, t0=t0["now_minute"], events_before=boundary,
                stock=rows["stock"], B=rows["B"], integrity=True, complete=blocked is None,
                blocked=blocked, timings30d=samples,
                owner_ms=route_ms, reaches=result["public"]["store"],
                denials=[x["reason"] for x in result["commands"] if not x["accepted"]],
                patch=result["public"]["repair_seq"])


if __name__ == "__main__":
    require(os.environ.get("AIWORLD_GAMES") == "1" and len(sys.argv) > 2)
    status = 0
    for arg in sys.argv[2:]:
        with tempfile.TemporaryDirectory() as tmp:
            row = compare(Path(tmp), int(arg))
            print(json.dumps(row), flush=True)
            if not row["complete"]:
                print(f"{arg}: route incomplete {row['blocked']}", file=sys.stderr)
                status = 2
    sys.exit(status)
