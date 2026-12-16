"""Run real offline R6 in newly created worlds, then read SQLite independently."""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
TARGET = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target"))
BIN = TARGET / "debug/examples" / ("promises.exe" if os.name == "nt" else "promises")
DAY = 1440


def audit(db):
    counts = collections.Counter()
    digest = hashlib.sha256()
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        end = int(conn.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        rows = conn.execute("SELECT seq,t,payload FROM events ORDER BY seq")
        for seq, at, payload in rows:
            counts["events"] += 1
            assert seq == counts["events"]
            digest.update(f"{seq}:{at}:{payload}\n".encode())
            event = json.loads(payload)
            actor = event.get("id")
            for action in event.get("actions", []):
                if not action["ok"]:
                    continue
                p = action["primitive"]
                effects = action["effects"]
                messages = [(sender, d["to"], d["text"]) for sender, d in effects if d["type"] == "message"]
                counts["messages"] += len(messages)
                counts["tagged_text"] += sum(t.startswith("Встреча ") and ": " in t for _, _, t in messages)
                if p["kind"] == "plan":
                    counts["plans"] += 1
                    counts["addressed"] += int(p["to"] is not None)
                    counts["study"] += int(p["goal"] == "Вернуться к занятиям")
                elif p["kind"] == "review":
                    counts["closed" if p["next"] is None else "changed"] += 1
                elif p["kind"] == "leisure" and p["activity"] == "invite":
                    guest = p["who"]
                    assert [(s, r) for s, r, _ in messages] == [(actor, guest), (guest, actor)]
                    counts["instant"] += 1
                    host = next(d["record"] for rid, d in effects if rid == actor and
                                d["type"] == "life" and d["record"]["change"] == "calendar")
                    b = host["booking"]
                    if b:
                        counts["instant_book"] += 1
                        counts["instant_later"] += int(b["when"] // DAY - at // DAY == 4)
                        counts["due"] += int(b["when"] <= end)
                    else:
                        counts["instant_no"] += 1
            if event["type"] == "effects" and event["cause"] == "Встреча":
                pair = [d["record"] for _, d in event["effects"]
                        if d["type"] == "life" and d["record"]["change"] == "calendar"]
                assert len(pair) == 2 and pair[0]["attended"] == pair[1]["attended"]
                counts["met" if pair[0]["attended"] else "missed"] += 1
    assert counts["met"] + counts["missed"] == counts["due"]
    return counts, digest.hexdigest()


def run(seed, mode, n, days, split):
    with tempfile.TemporaryDirectory(prefix="aw65-") as folder:
        db = Path(folder).resolve() / "world.db"
        cmd = [BIN, db, mode, str(seed), str(n), str(days), str(split)]
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
        state = subprocess.check_output(cmd, text=True, env=env).strip()
        counts, log = audit(db)
        return dict(seed=seed, mode=mode, state=state, log=log, counts=dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["baseline"])
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O; assertions are part of the audit.")
    total = collections.Counter()
    for seed in range(50501, 50509):
        row = run(seed, "off", 12, 30, 0)
        total.update(row["counts"])
        print(json.dumps(row, sort_keys=True))
    assert (total["events"], total["plans"], total["tagged_text"]) == (2369, 34, 0)
    print(json.dumps(dict(total=total), sort_keys=True))
