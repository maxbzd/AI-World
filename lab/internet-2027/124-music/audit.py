"""Independent reconstruction of the assigned #124 trace from R6 events.

Not a generic event validator: this script checks the exact ten-completion
experiment, rejecting even a perfectly legal eleventh play. It never edits a DB.
"""
import copy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict


def read(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        return [(seq, at, kind, json.loads(payload)) for seq, at, kind, payload in
                db.execute("SELECT seq,t,kind,payload FROM events ORDER BY seq")]


def audit(rows):
    works, published, live, lists, pending = {}, set(), {}, {}, {}
    requests = set()
    heard = defaultdict(set)
    spent = Counter()
    cash, minutes, paid = Counter(), 0, 0
    for expected, (seq, at, kind, item) in enumerate(rows, 1):
        assert seq == expected
        if kind == "action_resolved":
            for a in item["actions"]:
                for who, effect in a["effects"]:
                    if a["ok"] and effect["type"] == "start_work":
                        work = effect["work"]
                        works[(who, work["id"])] = work["kind"]
        elif kind == "work_monthly" and item.get("finished_quality") is not None:
            published.add((item["id"], item["work"]))
        elif kind == "music":
            record = item["record"]
            req, result = record["request"], record["effect"]
            a, actor = req["action"], req["actor"]
            key = req["request_id"]
            assert record["payload_version"] == 1 and req["world_id"] == "music-test"
            assert key not in requests and req["expected_revision"] == seq - 1 and req["expected_minute"] == at
            requests.add(key)
            if a["kind"] == "release":
                assert (actor, a["song"]) in published and works[(actor, a["song"])] == "song"
                if a.get("album") is not None:
                    assert (actor, a["album"]) in published and works[(actor, a["album"])] == "album"
                live[seq] = actor, a["song"], a["service"]
            elif a["kind"] == "playlist":
                assert a["public"] and set(a["releases"]) <= set(live)
                lists[seq] = actor, a["releases"]
            elif a["kind"] == "start":
                assert a["release"] in live and actor not in pending and a["limit_minutes"] == 3
                assert result == {"effect": "reserved", "until_minute": at + 3}
                pending[actor] = seq, at, a["release"], a.get("playlist")
            elif a["kind"] == "close":
                assert not a["cancel"]
                assert actor in pending, "already closed"
                start, begin, release, via = pending.pop(actor)
                author, work, service = live[release]
                assert a["start"] == start and at == begin + 3 and author != actor
                curator = None
                if via is not None:
                    owner, releases = lists[via]
                    assert release in releases
                    if owner not in (author, actor):
                        curator = owner
                fee = int(curator is not None)
                assert result["effect"] == "closed"
                assert result["result"] == {
                    "start": start, "playlist": via, "release": release,
                    "service": service, "artist": author, "song": work, "end": "complete",
                    "payment_seq": seq, "currency": "UAH", "fee_minor": 0,
                    "cost_minutes": 3, "amount_minor": 5, "author_minor": 5 - fee,
                    "curator": curator, "curator_minor": fee,
                }
                spent[(actor, begin // 1440)] += 3
                assert spent[(actor, begin // 1440)] <= 12
                heard[service].add(actor)
                minutes += 3
                paid += 5
                cash[actor] -= 5
                cash[author] += 5 - fee
                if curator is not None:
                    cash[curator] += fee
            elif a["kind"] == "remove":
                assert live.pop(a["target"])[0] == actor
            else:
                raise AssertionError(a)
    assert not pending and paid == 50 and minutes == 30 and len(requests) == 25
    assert len(live) == 2 and sum(cash.values()) == 0
    assert [len(heard[k]) for k in ["spotify", "apple_music", "soundcloud"]] == [3, 4, 2]
    sp, ap, sc = (heard[k] for k in ["spotify", "apple_music", "soundcloud"])
    assert (sp, ap, sc) == ({2, 3, 4}, {3, 4, 5, 6}, {3, 4})
    assert len(set.union(*heard.values())) == 5 and len(sp & ap & sc) == 2
    return [cash[i] for i in range(1, 9)]


def run(check, seed):
    with tempfile.TemporaryDirectory() as folder:
        output = subprocess.check_output([check, "--exact", "trace_and_independent_worlds", "--nocapture"],
                     text=True, env={**os.environ, "MUSIC_SEED": str(seed), "MUSIC_EXPORT": folder})
        trace, = [json.loads(line.split("TRACE124 ")[1]) for line in output.splitlines() if "TRACE124 " in line]
        rows = read(Path(folder)/f"assigned-{seed}.db")
        control = read(Path(folder)/f"control-{seed}.db")
        start = next(i for i, r in enumerate(rows) if r[2] == "music")
        assert control and rows[:start] == control and not any(r[2] == "music" for r in control)
        # Both arms must include precisely the same documented intervention.
        assert control[-1][2] == "god"
        assert control[-1][3]["targets"] == [2, 3, 4, 5, 6]
        assert control[-1][3]["ops"] == [{"op": "set_cash", "uah": 1.0}]
        assert trace["assigned_minor_each"] == 100
        assert trace["cash_delta"] == audit(rows)
        # Validate every gap against real event minutes, not only the receipt
        # count. A Busy rejection cannot have an event or consume a slot.
        music = [(seq, at, item["record"]["request"]) for seq, at, kind, item in rows if kind == "music"]
        minute = music[0][1]
        gaps = []
        for seq, at, req in music:
            action = req["action"]["kind"]
            if action == "start":
                while minute < at:
                    gaps.append([req["actor"], minute, seq - 1])
                    minute += 3
            elif action == "close":
                minute += 3
            assert at == minute
        assert gaps == trace["busy"]
        assert trace["elapsed"] == minute - music[0][1] == 30 + 3*len(gaps)
        if seed == 12433:
            assert gaps[0][2] == 2270
        position = next(i for i,r in enumerate(rows) if r[2]=="music" and r[3]["record"]["request"]["action"]["kind"] == "close")
        corruptions = []
        for field, bad in [("author_minor", 5), ("cost_minutes", 1), ("artist", 8), ("start", -1), ("payment_seq", 1), ("end", "skipped")]:
            mutant = list(rows)
            mutant[position] = copy.deepcopy(rows[position])
            mutant[position][3]["record"]["effect"]["result"][field] = bad
            try:
                audit(mutant)
            except AssertionError:
                corruptions.append(field)
            else:
                raise AssertionError(f"missed {field}")
        # A forged second payment with plausible *new* IDs. It must be the
        # spent reservation that rejects it, not a simple SQL sequence gap.
        seq, at, kind, clone = copy.deepcopy(rows[position])
        clone["record"]["request"].update(expected_revision=seq, request_id="duplicate-payment")
        clone["record"]["effect"]["result"]["payment_seq"] = seq + 1
        duplicate = rows[:position+1] + [(seq + 1, at, kind, clone)] + rows[position+1:]
        try:
            audit(duplicate)
        except AssertionError as err:
            assert str(err) == "already closed"
            corruptions.append("duplicate")
        assert len(corruptions) == 7
        trace.update(rejected=corruptions, control_events=len(control))
        return trace


if __name__=="__main__":
    if not __debug__ or len(sys.argv)<3:
        raise SystemExit("python3 audit.py PATH_TO_MUSIC124_TEST_BINARY 12401 ...")
    repeats = {}
    for seed in map(int, sys.argv[2:]):
        trace = run(sys.argv[1], seed)
        assert repeats.setdefault(seed, trace) == trace
        print(json.dumps(trace, sort_keys=True),flush=True)
