"""Optional seven-way pilot. Not an independent addition to either study panel."""
import argparse
import csv
import tempfile
from pathlib import Path

from run import build, parallel, plan

MODES = ("A", "B", "C", "B-rare", "C-rare", "B-off", "C-off")


def measure(exe, out, workers):
    jobs = [(s,n,d,mode) for s,n,d,a in plan(480001,8) if a=="A" for mode in MODES]
    rows = parallel(exe, jobs, workers)
    for i in range(0,len(rows),7):
        batch = rows[i:i+7]
        if len({r["initial"] for r in batch})!=1:
            raise ValueError("unmatched start")
        for off in batch[-2:]:
            if off["yes"] or off["asks"] or off["paired"]:
                raise ValueError("romance off violated")
        if batch[-1]["journal"]!=batch[-2]["journal"]:
            raise ValueError("different-only changed the game while romance was off")
    cols = "seed n days arm initial asks yes no blocked pairs same paired alive friends digest journal".split()
    with out.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, cols, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for mode in MODES:
        counts = {k: sum(r[k] for r in rows if r["arm"]==mode)
                  for k in ["asks","yes","no","pairs","paired","alive"]}
        print(mode,counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--workers", type=int, choices=range(1,5), default=1)
    parser.add_argument("--build-lock")
    parser.add_argument("--out", type=Path, default=Path("pilot-frequency.csv"))
    args = parser.parse_args()
    args.regression = False
    if args.out.exists():
        parser.error("choose a new file")
    with tempfile.TemporaryDirectory(prefix="lab48-") as tmp:
        measure(build(Path(tmp),args,True), args.out, args.workers)
