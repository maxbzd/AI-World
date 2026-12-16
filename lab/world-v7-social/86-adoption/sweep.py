"""Independent SQL-level audit for store86. Standard library, synthetic DBs only."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import statistics
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

DAY = 1440
OLD, NEW = 1_000_000, 1_000_001


def run(binary, seed, scenario, policy, direct):
    with tempfile.TemporaryDirectory(prefix="market86-") as root:
        cmd = [str(binary), root, str(seed), scenario, policy]
        start = time.monotonic()
        data = json.loads(subprocess.check_output(cmd + (["direct"] if direct else [])))
        duration = time.monotonic() - start
        db = sqlite3.connect(f"file:{root}/kyiv.db?mode=ro", uri=True)
        try:
            return audit(db, data), duration
        finally:
            db.close()


def audit(db, data):
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    digest = hashlib.sha256()
    born = hashlib.sha256()
    requests = set()
    active = defaultdict(lambda: defaultdict(list))
    minutes = Counter()
    removed = defaultdict(dict)
    visits = defaultdict(list)
    journey = defaultdict(list)
    initial = 0
    settled, infrastructure, total = 0, 0, 0
    ids = set()
    meetings = 0
    for seq, t, kind, subject, raw in db.execute("SELECT * FROM events ORDER BY seq"):
        row = json.dumps([seq, t, kind, subject, raw], separators=(",", ":")).encode()
        digest.update(row)
        if kind == "born" and t == 0:
            born.update(row)
            initial += 1
        if kind == "action_resolved":
            for action in json.loads(raw)["actions"]:
                if action["primitive"]["kind"] == "meet" and action["ok"]:
                    meetings += any(d.get("type") == "relation" and d.get("with") == action["primitive"]["who"]
                                    for _, d in action["effects"])
        if kind != "app_market":
            continue
        assert subject is None
        e = json.loads(raw)["entry"]
        req = e["request"]
        assert e["revision"] == len(requests)+1 == req["expected_revision"]+1
        assert req["request_id"] not in requests and t == e["at_minute"]
        requests.add(req["request_id"])
        assert sum(p["amount_minor"] for p in e["postings"]) == 0
        cmd, app = req["kind"], req["target_id"]
        amount = e["amount_minor"]
        if cmd == "support":
            count = sum(t - 30*DAY < dates[-1] <= t for dates in active[app].values())
            assert amount == 50+5*count
            assert sum(p["amount_minor"] for p in e["postings"] if p["account"]["owner_kind"] == "system") == amount
            infrastructure += amount
        if e["principal"] == "publisher":
            continue
        rid = e["principal"]["resident"]
        journey[rid].append([seq, t, app, cmd, amount, e["cost_minutes"]])
        minutes[rid, t//DAY] += e["cost_minutes"]
        if cmd in ("subscribe", "renew"):
            assert amount == 2103 and data["scenario"] == "paid" and app == NEW
            assert sorted((p["account"]["owner_id"], p["amount_minor"]) for p in e["postings"]) == sorted([(rid, -amount), (2, amount)])
            settled += amount
        else:
            assert not amount and not e["postings"]
        if cmd == "visit":
            active[app][rid].append(t)
            visits[rid].append(app)
            total += 1
        elif cmd == "uninstall":
            removed[app][rid] = t
        elif cmd == "decline":
            assert (app, rid) not in ids  # same version never nags
            ids.add((app, rid))
    end = int(db.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
    assert initial == 32 and end == 70*DAY and max(minutes.values()) <= 24
    assert len(requests) == data["checked"] and not data["legacy_minor"]
    m = Counter(data["metrics"])
    assert (settled, infrastructure, total, sum(minutes.values())) == (m["payments_minor"], m["support_minor"], m["visits"], m["minutes"])
    for c in data["cards"]:
        app = c["app_id"]
        days = active[app].values()
        for d in [7, 30]:
            assert c[f"active_{d}d"] == sum(ts[-1] > end-d*DAY for ts in days)
            assert c[f"returned_{d}d"] == sum(ts[-1]-ts[0] >= d*DAY for ts in days)
        assert c["previous_7d"] == sum(any(end-14*DAY < t <= end-7*DAY for t in ts) for ts in days)
        assert c["churn_30d"] == sum(end-60*DAY < ts[-1] <= end-30*DAY for ts in days)
        assert c["removed_30d"] == sum(t > end-30*DAY for t in removed[app].values())
    entrant = next((c for c in data["cards"] if c["app_id"] == NEW), {})
    old = data["cards"][0]
    base = {k:data[k] for k in ["seed", "scenario", "policy", "users", "no_use", "trial_pairs", "multi_same_window", "new_first", "new_total", "checked", "legacy_minor"]}
    row = dict(base, migrated=len(data["migrated"]), meet_relation=meetings, old_active=old["active_7d"],
               new_active=entrant.get("active_7d", 0), new_returned_30=entrant.get("returned_30d", 0),
               old_returned_30=old["returned_30d"], churn=sum(c["churn_30d"] for c in data["cards"]),
               resident_digest=data["digest"], journal_sha256=digest.hexdigest(), roster=born.hexdigest())
    for k in ("installs registrations declines visits horizon_matches uninstalls reviews subscriptions renewals cancellations "
              "payments_minor support_minor support_failed minutes ok_meet ok_relax posts").split():
        row[k] = m[k]
    return row, journey, sum(c["installed"] for c in data["cards"]), sum(c["active_30d"] for c in data["cards"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("binary", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--start", type=int, default=86101)
    p.add_argument("--worlds", type=int, default=16)
    p.add_argument("--direct", action="store_true")
    p.add_argument("--followup", action="store_true", help="Use Fit vs Steady instead of Economy vs Fit")
    args = p.parse_args()
    assert not args.out.exists(), "Choose a fresh destination"
    rows, times = [], defaultdict(list)
    chain = None
    for seed in range(args.start, args.start+args.worlds):
        rosters = set()
        for policy in (("fit", "steady") if args.followup else ("economy", "fit")):
            for scenario in ("incumbent", "free", "paid"):
                (r, people, installed, active30), elapsed = run(args.binary.resolve(), seed, scenario, policy, args.direct)
                times[policy, scenario].append(elapsed)
                if args.followup:
                    r.update(installed=installed, active_30d=active30)
                rows.append(r)
                rosters.add(r["roster"])
                if policy=="fit" and scenario=="paid" and chain is None:
                    for rid, history in people.items():
                        if {"uninstall","subscribe"}.issubset({x[3] for x in history}) and any(x[2:4] == [OLD,"uninstall"] for x in history):
                            chain = {"seed":seed,"policy":policy,"scenario":scenario,"resident":rid,
                                     "columns":["seq","at_minute","app_id","kind","amount_minor","cost_minutes"],
                                     "steps":history}
                            break
        assert len(rosters) == 1
        print(f"{seed}: 6 matched trials",flush=True)
    with args.out.open("x", encoding="utf-8",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    if chain:
        args.out.with_suffix(".json").write_text(json.dumps(chain,ensure_ascii=False,indent=2)+"\n")
    for k,t in times.items():
        agg = Counter()
        for row in rows:
            if (row["policy"],row["scenario"])==k:
                agg.update({key:value for key,value in row.items() if isinstance(value,int) and key!="seed"})
        print(k, "median seconds", round(statistics.median(t),3),dict(agg))


if __name__ == "__main__":
    main()
