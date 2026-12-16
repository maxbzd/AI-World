"""Audit displaced actions independently; never equate a wallet delta with a meeting price."""
import argparse
import collections
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def read(binary, seed, mode, folder, evidence):
    db = folder / f"{mode}.db"
    run = json.loads(subprocess.check_output([binary, db, str(seed), mode]))
    if evidence is not None:
        rows = [v for v in evidence if v["seed"] == seed and v["mode"] == mode]
        assert rows and all(v["money"] == run["money"] and v["digest"] == run["digest"]
                            for v in rows)
    actual, blocked, cash = collections.Counter(), [], 0
    with sqlite3.connect(db) as conn:
        for seq, t, subject, s in conn.execute(
                "select seq,t,subject,payload from events where kind='action_resolved' order by seq"):
            for a in json.loads(s)["actions"]:
                key = a["primitive"]["kind"]
                if a["note"] == "Время уже занято":
                    assert not a["ok"] and a["minutes"] == 0 and not a["effects"]
                    blocked.append([seq, t, subject, key])
                if a["ok"]:
                    actual[key] += 1
                    cash += sum(d["amount"] for _, d in a["effects"] if d["type"] == "cash")
    return run, actual, blocked, cash


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("binary")
    p.add_argument("--first", type=int, default=118201)
    p.add_argument("--count", type=int, default=8)
    p.add_argument("--evidence", type=Path)
    args = p.parse_args()
    assert args.count > 0
    evidence = None
    if args.evidence:
        evidence = [json.loads(s) for s in args.evidence.read_text().splitlines()]
    for seed in range(args.first, args.first + args.count):
        with tempfile.TemporaryDirectory() as directory:
            rows = [read(args.binary, seed, mode, Path(directory), evidence) for mode in ("off", "auto")]
            (a, old, misses, old_cash), (b, new, conflicts, new_cash) = rows
            assert not misses
            print(json.dumps(dict(seed=seed, meeting_seq=b["source_seq"], minutes=b["minutes"],
                                  conflicts=conflicts, fewer=dict(old-new), more=dict(new-old),
                                  wallets_delta=b["money"]-a["money"],
                                  actions_cash_delta=new_cash-old_cash)))
