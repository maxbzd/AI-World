"""Audit already produced non-personal evidence. No simulator or service."""
import json
import statistics as stats
import sys
from collections import Counter
from pathlib import Path

if not __debug__:
    raise SystemExit("Enable assertions")


def audit(records):
    assert records and len({d["seed"] for d in records}) == len(records)
    outcomes = Counter()
    proposed = Counter()
    observed = Counter()
    meetings = {}
    direct_minutes = 0
    same_level = []
    local_blocks = 0
    for d in records:
        assert [row["case"] for row in d["cases"]] == list(range(1, 13))
        assert d["minute"] == 7095
        assert d["direct"]["no_quorum"] and d["direct"]["minutes"] == 30
        assert d["direct"]["amount_minor"] == 0
        primary = d["cases"][0]["steps"][0]
        assert primary["actor"] == d["direct"]["actor"]
        if primary["reason"] == "Applied":
            assert primary["before_after"] == d["direct"]["before_after"]
        if "cli" in d and "result" in d["cli"]:
            cli = d["cli"]
            assert cli["before"]["cash_minor"] == cli["after"]["cash_minor"]
            assert cli["result"]["event_refs"] == cli["replay"]["event_refs"]
            assert cli["result"]["cost_minutes"] == 30 and cli["replay"]["cost_minutes"] == 0
            assert cli["replay"]["reason"] == "Replayed" and len(cli["sources"]) == 3
            assert max(cli["sources"]) < cli["result"]["event_refs"][0]
            assert cli["action"]["actions"][0]["primitive"]["language"] == "pl"
            assert cli["after"]["languages"]["pl"] > cli["before"]["languages"].get("pl", 0.)
        assert len(d["generated"]) == 2
        for service in d["generated"]:
            proposed[service["reason"]] += 1
            observed[service["class"]["kind"]] += 1
            if service["reason"] == "Applied":
                assert len(service["events"]) == 2
            else:
                assert not service.get("events")
        for row in d["cases"]:
            if row["case"] in (11, 12):
                assert row["reason"] == "UnsupportedPrinciple" and "steps" not in row
                outcomes["unsupported"] += 1
                continue
            if row["case"] == 7 and row.get("outsider"):
                local_blocks += 1
            if "reason" in row:
                outcomes[row["reason"]] += 1
            assert len(row.get("steps", [])) == (2 if row["case"] == 6 else 1)
            for s in row.get("steps", []):
                before, after = s["before_after"]
                outcomes[s["reason"]] += 1
                if s["reason"] == "Applied":
                    x, y = s["events"]
                    assert x + 1 == y and row["workflow"] < x
                    assert s["minutes"] == [30, 15, 5, 5, 20, 30, 15, 5, 20, 30][row["case"] - 1]
                    if row["case"] in (3, 4, 8):
                        assert after[:-1] == before and after[-1] not in before
                    direct_minutes += s["minutes"]
                    if before == after:
                        same_level.append([d["seed"], row["case"], s["route"]])
                else:
                    assert before == after and s["minutes"] == 0 and not s["events"]
        week = d["week"]
        assert week["base"]["sha256"] == week["off"]["sha256"] == week["off_again"]["sha256"]
        assert week["on"]["sha256"] == week["on_again"]["sha256"]
    for key in ["base", "off", "on"]:
        rows = [d["week"][key] for d in records]
        metrics = {field: sum(row[field] for row in rows) for field in
                   ["events", "ok_minutes", "leisure_minutes", "calendar_met", "meet_with_peer_effect"]}
        metrics["median_ms"] = round(stats.median(row["timing"]["ms"] for row in rows), 2)
        metrics["peak_kib"] = max(row["timing"]["rss_kib"] for row in rows)
        meetings[key] = metrics
    return {
        "seeds": [r["seed"] for r in records], "matrix_routes": outcomes,
        "matrix_committed_minutes": direct_minutes, "no_change": same_level,
        "outsider_checks": local_blocks,
        "eligible": sum(d["eligible"] for d in records),
        "distinct_proposals_per_seed": [d["proposals"] for d in records],
        "first_two_proposals": proposed, "first_output": observed,
        "matrix_median_ms": round(stats.median(d["matrix"]["ms"] for d in records), 2),
        "matrix_peak_kib": max(d["matrix"]["rss_kib"] for d in records), "week": meetings,
    }


if __name__ == "__main__":
    for name in sys.argv[1:] or ["pilot.jsonl", "holdout.jsonl"]:
        p = Path(name)
        if not p.is_file():
            p = Path(__file__).with_name(name)
        items = [json.loads(row) for row in p.read_text().splitlines()]
        print(json.dumps(audit(items), ensure_ascii=False, indent=2))
