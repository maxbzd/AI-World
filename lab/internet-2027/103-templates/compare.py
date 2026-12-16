"""Compare generated evidence; never compare SQLite page layout instead of events."""
import json
from pathlib import Path
import sqlite3
import sys


def records(path):
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as db:
        return db.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()


if __name__=="__main__":
    if not __debug__ or len(sys.argv)<4:
        raise SystemExit("requires two output roots and one or more seed numbers")
    for seed in sys.argv[3:]:
        roots = [Path(folder)/seed for folder in sys.argv[1:3]]
        plans = [(folder/f"{seed}.plans.json").read_bytes() for folder in roots]
        assert plans[0]==plans[1] and len(json.loads(plans[0]))==60, seed
        for mode in ("base","preview","joint"):
            a,b = [records(folder/f"{seed}.{mode}.db") for folder in roots]
            assert a and a==b, (seed,mode)
        print(f"{seed}: all plans and 3 event streams identical")
