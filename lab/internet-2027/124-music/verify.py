"""Recalculate the published counts from saved traces, not from service cards.

This checks the evidence package. Run audit.py to repeat the experiment with
fresh SQLite journals instead of relying on the saved traces.
"""
import json
from pathlib import Path
from statistics import median


def rows(name, seeds):
    lines = Path(__file__).with_name(name + ".jsonl").read_text().splitlines()
    data = [json.loads(line) for line in lines]
    assert [r["seed"] for r in data] == seeds
    return data


def verify():
    pairs = rows("paired", [12401, 12402, 12401, 12431, 12432, 12433])
    for r in pairs:
        assert r["match"] and r["music_events"] == 0
        assert r["months"] == 5 and r["residents"] == 36
    assert pairs[0]["journal"] == pairs[2]["journal"]
    assert pairs[0]["digest"] == pairs[2]["digest"]
    worlds = {r["seed"]: r for r in pairs}
    ordinary = rows("cli", [12401, 12431])
    for sample in ordinary:
        base = worlds[sample["seed"]]
        assert sample["old_events"] == base["events"]
        assert sample["natural_songs"] == base["finished_songs"] > 0
        assert sample["base_unchanged"] and sample["fork_unchanged"]
        assert sample["assigned"] and sample["artist"] != sample["listener"]
        assert len(set(sample["sources"])) == 4 and min(sample["sources"]) > base["events"]
        assert (sample["minutes"], sample["paid_minor"]) == (3, 5)
    assigned = rows("audit", [12401, 12401, 12431, 12432, 12433])
    assert assigned[0] == assigned[1]
    for r in assigned:
        base = r["control_events"]
        people = [set(), set(), set()]
        starts, payments = set(), set()
        paid = [0] * 8
        for release, listener, start, end in r["closed"]:
            assert base < release <= base + 3 < start < end < r["withdrawal_seq"]
            assert start not in starts and end not in payments and end == start + 1
            assert 2 <= listener <= 6
            starts.add(start)
            payments.add(end)
            index = release - base - 1
            people[index].add(listener)
            # Only the first service uses the independent curator in this experiment.
            fee = int(index == 0)
            paid[listener - 1] -= 5
            paid[0] += 5 - fee
            paid[6] += fee
        a, b, c = people
        assert len(payments) == 10 and starts.isdisjoint(payments)
        assert (a, b, c) == ({2, 3, 4}, {3, 4, 5, 6}, {3, 4})
        assert r["audience_before_removal"] == {
            "unique": len(a | b | c), "spotify": len(a),
            "apple_music": len(b), "soundcloud": len(c),
            "spotify_apple": len(a & b), "spotify_soundcloud": len(a & c),
            "apple_soundcloud": len(b & c), "all_three": len(a & b & c),
            "completions": len(payments),
        }
        assert r["cash_delta"] == paid and sum(paid) == 0
        assert (r["paid_minor"], r["minutes"]) == (50, 30)
        assert r["elapsed"] == 30 + 3 * len(r["busy"])
        if r["seed"] == 12433:
            assert r["busy"] == [[6, t, 2270] for t in range(217878, 217950, 3)]
            assert r["elapsed"] == 102
        else:
            assert r["busy"] == []
        assert r["assigned"] and r["assigned_minor_each"] == 100
        assert set(r["rejected"]) == {
            "author_minor", "cost_minutes", "artist", "start",
            "payment_seq", "end", "duplicate"
        }
    print("Unique worlds:", len(worlds), "events:", sum(r["events"] for r in worlds.values()))
    for key in ("base", "off"):
        print(key, "medians over six runs:", {
            k: median(r[key][k] for r in pairs) for k in ("run_ms", "child_hwm_kib")
        })
    print("CLI journeys:", len(ordinary), "assigned:", len(assigned), "(including repeat)")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    verify()
