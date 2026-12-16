"""Paired offline CLI runs on generated worlds only. Python 3.10+."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from audit import DAY, DAYS, PEOPLE, audit, label, read, require, signature, swaps, closing_db

ROOT = Path(__file__).resolve().parents[3]
SEEDS = range(680101,680113)
MODES = {"O": "", "A": "single", "B": "review"}


def game(exe, db, mode, *args):
    env = {"LANG": "C", "TZ": "UTC"}
    if "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    if mode != "O":
        env["AIWORLD_ORDERS"] = MODES[mode]
    return subprocess.run([str(exe), *map(str,args), "--db", str(db)], check=True,
                          env=env, cwd=ROOT, timeout=300, stdout=subprocess.PIPE,
                          encoding="utf8").stdout


def digest(exe, path):
    # Fresh process with the experimental policy off, even for typed deals.
    report = game(exe,path,"O","report","--sample",0)
    return re.search(r"Слепок состояния: ([0-9a-f]{16})", report)[1]


def play(exe, seed, mode, split=None, disable=False):
    with tempfile.TemporaryDirectory(prefix="orders68-") as directory:
        path = Path(directory) / "synthetic.db"
        game(exe,path,"O","new","--seed",seed,"--residents",PEOPLE)
        def run(n, arm):
            game(exe,path,arm,"run","--mind","mock","--parallel",0,"--days",n)
        if split:
            run(split, mode)
            digest(exe,path)
            with closing_db(path) as db:
                prefix = db.execute("select seq,t,payload from events order by seq").fetchall()
            run(DAYS-split,"O" if disable else mode)
            with closing_db(path) as db:
                require(prefix == db.execute("select seq,t,payload from events order by seq limit ?",
                                             (len(prefix),)).fetchall(), "history lost")
        else:
            run(DAYS,mode)
        summary, steps, intents = read(path, seed)
        count, jobs = audit(steps, intents)
        require(all(bool(d.req) == (mode != "O" and
                (not disable or d.offer.seq <= len(prefix))) for d in jobs), "switch")
        summary.update(mode=mode, digest=digest(exe,path), count=count)
    return summary, jobs


def summarize(rows, jobs, checker):
    totals = Counter()
    for row in rows:
        totals.update(row["count"])
    totals["events"] = sum(r["events"] for r in rows)
    totals["paydays"] = sum(r["paydays"] for r in rows)
    paid = [d for d in jobs if d.paid]
    totals["worlds_paid"] = sum(r["count"].get("pay",0)>0 for r in rows)
    totals["worlds_repaired"] = sum(r["count"].get("paid_after_revision",0)>0 for r in rows)
    def kinds(keys):
        return {"structures":len({k[:2] for k in keys}),"concrete":len(set(keys))}
    report = {"totals":dict(totals), "requirements":kinds([signature(d.req) for d in jobs]),
              "submitted":kinds([label(t) for d in jobs for t in d.texts]),
              "paid":kinds([label(d.texts[-1]) for d in paid])}
    if rows[0]["mode"] != "O" and paid:
        report["swaps"] = swaps(jobs, checker)
    return report


def detail(seed,d):
    return dict(seed=seed,order=d.key,buyer=d.buyer,worker=d.worker,
                strategy_seq=d.source,request=d.req,events=d.entries,outcome=d.phase)


def series(exe, checker, seeds):
    worlds, jobs, traces = defaultdict(list), defaultdict(list), {}
    for seed in seeds:
        rosters = set()
        for mode in MODES:
            summary, ledger = play(exe,seed,mode)
            worlds[mode].append(summary)
            jobs[mode].extend(ledger)
            rosters.add(summary["roster"])
            for d in ledger:
                if mode=="A" and d.texts and d.phase=="cancelled":
                    traces.setdefault("refusal",detail(seed,d))
                if mode=="B" and d.paid:
                    if d.revision:
                        traces.setdefault("revision",detail(seed,d))
                    traces.setdefault(d.family,detail(seed,d))
            print(seed,mode,"events",summary["events"],"deals",len(ledger),flush=True)
        require(len(rosters)==1,"not paired")
    require(len({r["roster"] for r in worlds["O"]})==len(seeds),"duplicate roster")
    totals = {m:summarize(worlds[m],jobs[m],checker) for m in MODES}
    return worlds, totals, traces


def owner(exe):
    seed = 681001
    once, jobs = play(exe,seed,"B")
    # Try stopping after a proposal but before agreement, not after all orders.
    split = next((d.offer.minute//DAY+1 for d in jobs if d.accepted and
                  d.offer.minute//DAY < d.accepted.minute//DAY and d.offer.minute//DAY < DAYS-1),90)
    again, _ = play(exe,seed,"B",split=split)
    require(once == again, "continuation differs")
    disabled, off_jobs = play(exe,seed,"B",split=split,disable=True)
    print("identical after restart, day",split, json.dumps(once,sort_keys=True))
    print("continued with policy off",json.dumps(disabled,sort_keys=True))
    for name, ledger in (("review",jobs),("off",off_jobs)):
        for d in ledger:
            print(name, json.dumps(detail(seed,d),ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path, help="path to aiworld")
    p.add_argument("--checker",type=Path,help="order_check (default: examples next to CLI)")
    task = p.add_mutually_exclusive_group()
    task.add_argument("--pilot",action="store_true")
    task.add_argument("--owner",action="store_true")
    output = p.add_mutually_exclusive_group()
    output.add_argument("--verify",type=Path)
    output.add_argument("--record",type=Path,help="new directory; never overwrites existing files")
    args = p.parse_args()
    exe = args.exe.resolve()
    if args.owner:
        if args.record or args.verify:
            p.error("owner check prints the trace; no input files")
        return owner(exe)
    checker = (args.checker or exe.parent/"examples"/("order_check"+exe.suffix)).resolve()
    worlds, totals, traces = series(exe,checker,range(680001,680004) if args.pilot else SEEDS)
    def pretty(data):
        return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2)+"\n"
    files = {
        "worlds.ndjson":"".join(json.dumps(r,sort_keys=True)+"\n" for m in MODES for r in worlds[m]),
        "results.json":pretty(totals),
        "trace.json":pretty(traces),
    }
    if args.record:
        args.record.mkdir()
        for name, data in files.items():
            with (args.record/name).open("x", encoding="utf8",newline="\n") as f:
                f.write(data)
    if args.verify:
        for name, data in files.items():
            require((args.verify/name).read_text(encoding="utf8")==data, "mismatch: "+name)
    print(files["results.json"])


if __name__ == "__main__":
    main()
