"""Targeted rollback control: branch after delivery of a correction, before payment."""
import json
from pathlib import Path
import sys

from audit import DAY, require
from run import detail, play


def check(exe):
    seed, split = 680105, 40
    summary, jobs = play(exe,seed,"B",split,disable=True)
    first = jobs[0]
    entries = first.entries
    require([e["op"] for e in entries] == [
        "routine","counter","accept","deliver","revise","deliver","pay"], "unexpected path")
    require(entries[-2]["minute"] < split*DAY < entries[-1]["minute"], "not an open review")
    require(not entries[3]["matches"] and entries[5]["matches"], "missing correction")
    require(first.fee == 300 and first.phase == "paid", "lost existing sale")
    require(len(jobs) > 1 and all(d.req is None for d in jobs[1:]), "unexpected new contract")
    print(json.dumps(dict(stop_day=split, old=detail(seed,first),
                          later_generic=len(jobs)-1, journal=summary["journal"]),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
