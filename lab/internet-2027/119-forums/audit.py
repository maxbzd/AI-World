#!/usr/bin/env python3
"""Second pass on completed synthetic trials only, no mutations, no player saves."""
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from verify import rows


def pages(db):
    # Main-file st_size is not a DB size when a WAL is present.
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        assert con.execute("pragma quick_check").fetchall() == [("ok",)]
        return con.execute("pragma page_size").fetchone()[0] * con.execute("pragma page_count").fetchone()[0]


def ordinary(log, actors):
    counts = Counter(dict(actions=0, sessions=0, actors_sessions_24h=0, calendar_attended=0))
    for _, t, kind, _, raw in log[1]:
        if kind != "action_resolved":
            continue
        actions = json.loads(raw)["actions"]
        counts["actions"] += len(actions)
        for act in actions:
            for who, effect in act["effects"]:
                if effect["type"] != "life":
                    continue
                change = effect["record"]
                if change["change"] == "session":
                    counts["sessions"] += 1
                    if who in actors and 15 <= t < 1455:
                        counts["actors_sessions_24h"] += 1
                if change["change"] == "calendar" and change["attended"]:
                    counts["calendar_attended"] += 1
    return counts


def audit(root, row):
    directory = root / str(row["seed"])
    paths = {k: directory / (k + ".db") for k in ("stock", "off-0", "off-1", "control", "first", "again")}
    logs = {k: rows(path, True) for k, path in paths.items()}
    assert logs["stock"] == logs["off-0"] == logs["off-1"]
    a, b = logs["control"], logs["first"]
    assert b == logs["again"] and a[0] == b[0] and a[1][:41] == b[1][:41]
    assert hashlib.sha256(repr(b).encode()).hexdigest() == row["journal_sha256"]
    forum = {seq: json.loads(raw)["record"] for seq, _, kind, _, raw in b[1] if kind == "forum_v1"}
    question = forum[row["thread"]]["request"]["payload"]["batch"]
    expected = sum([question["unit_minor"]] * question["units"]) + question["delivery_minor"]
    assert expected == row["expected"]
    evidence = [(n, r) for n, r in forum.items() if r["proof"] is not None]
    actors = {r["request"]["actor"] for _, r in evidence}
    assert len(actors) == len(evidence) == 4
    replies = {n: r["request"]["payload"]["total_minor"] for n, r in forum.items()
               if r["request"]["payload"]["kind"] == "reply"}
    assert len(replies) == 2
    seen = set()
    correct = 0
    for seq, rec in evidence:
        req, proof = rec["request"], rec["proof"]
        post, method = req["payload"]["reply"], req["payload"]["method"]
        seen.add((post, method))
        assert proof["computed_minor"] == expected and proof["agrees"] == (expected == replies[post])
        correct += proof["agrees"]
        entry = proof["practice"]["entry"]
        assert rec["cost_minutes"] == entry["minutes"] == 30
        assert entry["subject"] == ("pricing" if proof["agrees"] else "evidence")
        note, = [q for q in row["proof"] if q["proof_seq"] == seq]
        assert note["actor"] == req["actor"] and note["method"] == method and note["reply"] == post
        assert note["note"] == entry["note"] and abs(note["change"] - entry["change"]) < 1e-6
    assert seen == {(p, m) for p in replies for m in ("line", "sum")}
    return dict(seed=row["seed"], logical_bytes={k: pages(v) for k, v in paths.items()},
                agreed=correct, rejected=4 - correct, control=ordinary(a, actors), checked=ordinary(b, actors))


def main():
    root = Path(sys.argv[1])
    expected = set(range(11951, 11959) if "--holdout" in sys.argv[2:] else range(11901, 11905))
    data = [json.loads(s) for s in Path(sys.argv[2]).read_text().splitlines()]
    assert len(data) == len(expected) and {r["seed"] for r in data} == expected
    for row in data:
        print(json.dumps(audit(root, row)))


if __name__ == "__main__":
    main()
