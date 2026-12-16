"""Independent, test-only reconstruction of the two-show browser path for #131."""
import collections
import contextlib
import json
import sqlite3


def audit(path, program):
    trace = []
    with contextlib.closing(sqlite3.connect(path)) as db:
        end = int(db.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        for seq, t, payload in db.execute("SELECT seq,t,payload FROM events WHERE kind='live' ORDER BY seq"):
            intent = json.loads(payload)["record"]["intent"]
            cmd = intent["command"]
            assert t == intent["expected_minute"] and seq == intent["expected_revision"]+1
            trace.append(dict(seq=seq, t=t, actor=intent["actor"],
                              **{k: v for k, v in cmd.items() if k not in ("title", "text")}))
    assert program["now_minute"] == end
    shows = {row["seq"]: row for row in trace if row["kind"] == "schedule"}
    assert len(shows) == len(program["shows"]) == 2
    slots, seen = {}, {}
    buckets = collections.defaultdict(set)
    archive = collections.defaultdict(set)
    confirmed = []
    for m in range(trace[0]["t"], end):
        for row in (x for x in trace if x["t"] == m):
            who = row["actor"]
            kind = row["kind"]
            show = row.get("show")
            if kind == "start":
                assert who == shows[show]["actor"]
                seen[show] = who
            elif kind in {"replay", "watch"}:
                assert show in seen and who != seen[show] and slots.get(who, (0, 0))[1] <= m
                slots[who] = (show, m + row["minutes"], kind)
            elif kind == "transfer":
                source, until, old = slots[who]
                assert source == show and old == "watch" and until > m
                assert seen[show] != seen[row["to"]]
                slots[who] = (row["to"], until, old)
            elif kind == "clip":
                src = next(r for r in trace if r["seq"] == row["scene"])
                assert src["show"] == show and src["actor"] == seen[show]
                assert who in buckets[show, src["t"]]
                confirmed.append(row["seq"])
        for who, (show, until, kind) in slots.items():
            if until > m:
                target = archive if kind == "replay" else buckets
                s = shows[show]
                assert (m < s["start"]+s["minutes"]) == (kind == "watch")
                target[show, m].add(who)
    results = {}
    for card in program["shows"]:
        show = card["show"]
        assert seen[show] == card["host"]
        live = [people for (sid, _), people in buckets.items() if sid == show]
        vod = [people for (sid, _), people in archive.items() if sid == show]
        measured = dict(online=0, peak=max(map(len, live)), unique=len(set().union(*live)),
                        live_minutes=sum(map(len, live)), replay_minutes=sum(map(len, vod)),
                        replay_unique=len(set().union(*vod)))
        assert measured == card["audience"], (show, measured, card)
        results[str(show)] = measured
    assert len(confirmed) == 1 and len(trace) == 12
    return dict(trace=trace, clips=confirmed, independent=results)
