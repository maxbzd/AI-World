"""Why did the pre-registered second attempt get Busy in world 13435?

Check the actual R6 ActionResolved, not a reconstructed synthetic calendar.
Run on a closed branch created by the lab. No owner or SQL edits.
"""
import argparse
import json
from pathlib import Path
import sqlite3
from series import trace


def inspect(db, arm, saved):
    assert arm in ("B", "C")
    seed = 13435
    row, = (x for x in map(json.loads, saved.read_text().splitlines()) if x["seed"] == seed)
    result = row["arms"][arm]
    # JSON stores a tuple (seq, minute, kind) as an array. Compare the full
    # record including the unchanged digest, normalising only that container.
    actual = trace(db)
    actual["lessons"] = [list(mark) for mark in actual["lessons"]]
    assert result["trace"] == actual
    assert result["attempts"][1]["reason"] == "Busy"
    assert not result["attempts"][1]["accepted"]
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        minute, raw = conn.execute(
            "SELECT t, payload FROM events WHERE seq = 194 AND kind = 'action_resolved'"
        ).fetchone()
        event = json.loads(raw)
        actor = result["actor"]
        assert actor == event["id"]
        sessions = [
            d["record"]["entry"]
            for action in event["actions"]
            for who, d in action["effects"]
            if who == actor and d["type"] == "life" and d["record"]["change"] == "session"
        ]
        chores, = (s for s in sessions if s["activity"] == "chores")
        assert chores["subject"] == "cleaning" and chores["minutes"] == 75
        elapsed = result["studied"]["now"] - minute
        assert 75 < elapsed < 1440
        return dict(seed=seed, arm=arm, actor=actor, source_seq=194,
                    activity="chores", subject="cleaning", minutes=75, at=minute,
                    elapsed=elapsed, at_attempt=result["studied"]["now"],
                    remaining_24h=1440-elapsed, reason="Busy")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("db", type=Path)
    parser.add_argument("arm", choices=["B", "C"])
    parser.add_argument("holdout", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.db, args.arm, args.holdout)))
