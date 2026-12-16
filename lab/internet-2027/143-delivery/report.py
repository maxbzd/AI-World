"""Audit the captured laboratory series and recompute the reported quantities."""
import json
from pathlib import Path
from statistics import median
import sys

import baseline
import verify

PILOT, HOLDOUT = baseline.PILOT, baseline.HOLDOUT
FRESH = (143901, 143902, 143903, 143904)
MODES = {"pickup", "door", "refuse", "address", "cancel"}


def read(root, name):
    return [json.loads(row) for row in (root / name).read_text().splitlines()]


def summaries(worlds):
    def pair(folder, key):
        return median(r[folder][key] for r in worlds)

    ratios = [r["on_us"] / r["off_us"] for r in worlds]
    return {
        "worlds": len(worlds),
        "events": sum(r["base"]["events"] for r in worlds),
        "cli_base_off_us": [pair(k, "wall_us") for k in ("base", "off")],
        "cli_base_off_kib": [pair(k, "peak_kib") for k in ("base", "off")],
        "studio_off_on_us": [median(r[k] for r in worlds) for k in ("off_us", "on_us")],
        "studio_pass_slower": sum(r > 1 for r in ratios),
        "studio_ratio_median": median(ratios),
        "studio_ratio_worst": max(ratios),
        "studio_group_kib": pair("three_studio_worlds", "peak_kib"),
        "studio_group_max_kib": max(r["three_studio_worlds"]["peak_kib"] for r in worlds),
    }


def controls(worlds, initial):
    assert tuple(r["seed"] for r in worlds) == PILOT + HOLDOUT + FRESH
    assert tuple(r["seed"] for r in initial) == PILOT + HOLDOUT
    for i, w in enumerate(worlds):
        assert w["legacy_reopen"] is True
        assert w["off_digest"] != w["on_digest"]
        assert w["base"]["events"] > 0 and w["base"]["delivery"] == 0
        for field in ("delivery", "sha256", "events"):
            assert w["base"][field] == w["off"][field]
            if i < len(initial):
                assert initial[i][field] == w["base"][field]
    for part in (worlds[:4], worlds[4:8], worlds[8:], worlds):
        print(json.dumps(summaries(part), sort_keys=True))


def negative_controls(rows):
    # Evaluate two deliberately weaker rules on the SAME scripted instructions.
    # They are not two observed runs with autonomous customers.
    paid_early, first_eta_wrong, trips = 0, 0, 0
    for row in rows:
        assert row["world_id"] == "sim.143" and row["category"]
        assert len(row["before"]) == len(row["after"]) == 3
        trace = row["trace"]
        paid = next(t for _, t, action in trace if action == "settled")
        departures = [t for _, t, action in trace if action == "depart"]
        signed = [t for _, t, action in trace if action == "receive"]
        assert len(signed) == row["received"]
        assert paid == 420 and departures in ([], [427], [427, 532])
        if len(departures) == 2:
            assert [trip[1] for trip in trace[4:]] == [427, 477, 532, 532, 582]
        if signed:
            assert departures[-1] + 50 == signed[0]
            assert row["late"] == (signed[0] > 507)
        paid_early += int(paid not in signed)
        if departures:
            trips += 1
            first_eta_wrong += int(departures[0] + 50 not in signed)
    delta = [sum(r["after"][k] - r["before"][k] for r in rows) for k in range(3)]
    assert sum(delta) == 0
    print(json.dumps({
        "net_minor": delta, "trip_minutes": sum(r["trip_minutes"] for r in rows),
        "categories": len(set(r["category"] for r in rows)),
        "paid_too_early": [paid_early, len(rows)], "first_eta_wrong": [first_eta_wrong, trips]
    }, sort_keys=True))


def report(root):
    controls(read(root, "series.jsonl") + read(root, "fresh.jsonl"), read(root, "baseline.jsonl"))
    rows = []
    for file, seeds in (("joint.jsonl", PILOT + HOLDOUT), ("joint-fresh.jsonl", FRESH)):
        verify.audit(root / file)
        part = read(root, file)
        assert {(r["seed"], r["mode"]) for r in part} == {(s, m) for s in seeds for m in MODES}
        rows.extend(part)
    negative_controls(rows)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions must be enabled")
    report(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent)
